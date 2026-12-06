// A checkpoint that waits for one decision from the user and acts on it once.
// The question goes to the Inbox thread as a `PA-CHECKPOINT v1` record (or to a
// file in tests); the Inbox agent answers it through `pa relay answer`.
// Install by copying into the T3 server's workflows folder (~/.t3/workflows/ by
// default) with Settings → Labs → Workflows turned on. This is a minimal example of
// the relay protocol; it changes nothing outside its own run.
import { execFile } from "node:child_process";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { env } from "node:process";

const { workflow, step, ask, stop, title, store } = T3;

const WAIT = "decide";
const VERSION = 1;
const CHOICES = [
  { value: "Continue", description: "Go on with the toy run." },
  { value: "Revise", description: "Record that the run should change." },
  { value: "Stop", description: "End the run now." },
];

const Payload = Schema.Struct({
  question: Schema.String,
  timeoutMinutes: Schema.Number,
  sink: Schema.Literals(["inbox", "file"]),
  inboxThreadId: Schema.optional(Schema.String),
  outbox: Schema.optional(Schema.String),
  t3Bin: Schema.optional(Schema.String),
  baseDir: Schema.optional(Schema.String),
});
const Claim = Schema.Struct({ state: Schema.Literals(["sending", "sent"]), at: Schema.String });
const Acted = Schema.Struct({ choice: Schema.String, at: Schema.String });

const failure = (error) => (error instanceof Error ? error : new Error(String(error)));

// The `t3` CLI: the `t3Bin` input, else T3_BIN in the server's environment, else `t3` on
// the server's PATH.
const t3Bin = (payload) => payload.t3Bin ?? env.T3_BIN ?? "t3";

// Async only: a synchronous child process would block the server's event loop (#46408).
const sendToThread = (bin, args, input) =>
  Effect.tryPromise({
    try: () =>
      new Promise((resolve, reject) => {
        const child = execFile(bin, args, { timeout: 60_000 }, (error, stdout, stderr) =>
          error ? reject(new Error(`${error.message} ${String(stderr).slice(-300)}`)) : resolve(stdout),
        );
        child.stdin.end(input);
      }),
    catch: failure,
  });

const writeOutbox = (dir, name, text) =>
  Effect.tryPromise({
    try: async () => {
      await mkdir(dir, { recursive: true });
      await writeFile(join(dir, name), text);
    },
    catch: failure,
  });

export default workflow(
  "relay-toy",
  { version: 1, payload: Payload, returns: Schema.Struct({ choice: Schema.String }) },
  Effect.fn(function* (payload, run) {
    yield* title(`Checkpoint: ${payload.question}`);

    const deadline = yield* step(
      "deadline",
      { returns: Schema.String },
      Effect.sync(() => new Date(Date.now() + payload.timeoutMinutes * 60_000).toISOString()),
    );
    const body = `Toy checkpoint for run ${run.id}. Nothing outside this run changes.`;
    const record = {
      runId: run.id,
      wait: WAIT,
      reportVersion: VERSION,
      workflow: "relay-toy",
      title: payload.question,
      body,
      choices: CHOICES,
      recommendation: "Continue",
      default: "Nothing happens; the run stops at the deadline.",
      deadline,
    };

    // A step re-runs only if the server stopped inside it. "sent" means the record
    // reached the sink; "sending" may or may not have, and the relay ledger drops
    // a second copy, so send again only then.
    yield* step(
      `post-${WAIT}-v${VERSION}`,
      { returns: Schema.Struct({ via: Schema.String, state: Schema.String }) },
      Effect.gen(function* () {
        const claim = store.entry(`pa/relay/${run.id}/${WAIT}/v${VERSION}`, Claim);
        let alreadySent = false;
        yield* claim.update((current) => {
          alreadySent = Option.isSome(current) && current.value.state === "sent";
          return alreadySent ? current.value : { state: "sending", at: new Date().toISOString() };
        });
        if (alreadySent) return { via: payload.sink, state: "already-sent" };
        const text = `PA-CHECKPOINT v1\n\`\`\`json\n${JSON.stringify(record, null, 2)}\n\`\`\`\n`;
        if (payload.sink === "file") {
          if (payload.outbox === undefined) return yield* Effect.fail(new Error("sink file needs outbox"));
          yield* writeOutbox(payload.outbox, `${run.id}-${WAIT}-v${VERSION}.md`, text);
        } else {
          if (payload.inboxThreadId === undefined) {
            return yield* Effect.fail(new Error("sink inbox needs inboxThreadId"));
          }
          const args = ["thread", "send", payload.inboxThreadId, "-", "--json"];
          if (payload.baseDir !== undefined) args.push("--base-dir", payload.baseDir);
          yield* sendToThread(t3Bin(payload), args, text);
        }
        yield* claim.set({ state: "sent", at: new Date().toISOString() });
        return { via: payload.sink, state: "sent" };
      }),
    );

    const answer = yield* ask(WAIT, {
      title: payload.question,
      choices: CHOICES,
      data: { body, deadline, reportVersion: VERSION },
      timeout: Duration.minutes(payload.timeoutMinutes),
    });
    if (Option.isNone(answer)) return yield* stop("expired: nothing authorized");
    // The server stamps answeredAt when the answer arrives; the timeout check runs
    // only every 15 seconds, so an answer can land just after the deadline.
    const answeredAt = answer.value.answeredAt;
    if (answeredAt === undefined || Date.parse(answeredAt) > Date.parse(deadline)) {
      return yield* stop("late: nothing authorized");
    }

    const choice = answer.value.choice;
    yield* step(
      "act",
      { returns: Acted },
      Effect.gen(function* () {
        const acted = store.entry(`pa/relay-toy/${run.id}/acted`, Acted);
        const kept = yield* acted.update((current) =>
          Option.isSome(current) ? current.value : { choice, at: new Date().toISOString() },
        );
        return Option.getOrElse(kept, () => ({ choice, at: "" }));
      }),
    );
    return { choice };
  }),
);
