// One question to the user through the Inbox relay, with the answer kept in
// `store` at `pa/ask/<topic>` for other workflows and `pa` to read.
// The question goes to the Inbox thread as a `PA-CHECKPOINT v1` record (or to a
// file in tests); the Inbox agent or the confirmation card answers it through
// `pa relay`. Install by copying into the T3 server's workflows folder
// (~/.t3/workflows/ by default) with Settings → Labs → Workflows turned on.
import { execFile } from "node:child_process";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { env } from "node:process";

const { workflow, step, ask, title, store } = T3;

const WAIT = "ask";
const VERSION = 1;

const Choice = Schema.Struct({ value: Schema.String, description: Schema.String });
const Payload = Schema.Struct({
  topic: Schema.String,
  title: Schema.String,
  body: Schema.String,
  choices: Schema.Array(Choice),
  recommendation: Schema.String,
  default: Schema.String,
  // Recorded when nobody answers in time; omit it when silence must decide nothing.
  defaultChoice: Schema.optional(Schema.String),
  timeoutMinutes: Schema.Number,
  sink: Schema.Literals(["inbox", "file"]),
  inboxThreadId: Schema.optional(Schema.String),
  outbox: Schema.optional(Schema.String),
  t3Bin: Schema.optional(Schema.String),
  baseDir: Schema.optional(Schema.String),
});
const Source = Schema.Literals(["answer", "default", "late"]);
const Answer = Schema.Struct({
  topic: Schema.String,
  choice: Schema.NullOr(Schema.String),
  source: Source,
  reason: Schema.optional(Schema.String),
  runId: Schema.String,
  at: Schema.String,
});
const Claim = Schema.Struct({ state: Schema.Literals(["sending", "sent"]), at: Schema.String });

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
  "pa-ask",
  { version: 1, payload: Payload, returns: Answer },
  Effect.fn(function* (payload, run) {
    yield* title(`Question: ${payload.title}`);
    if (payload.choices.length === 0) return yield* Effect.die(new Error("pa-ask needs choices"));

    const deadline = yield* step(
      "deadline",
      { returns: Schema.String },
      Effect.sync(() => new Date(Date.now() + payload.timeoutMinutes * 60_000).toISOString()),
    );
    const record = {
      runId: run.id,
      wait: WAIT,
      reportVersion: VERSION,
      workflow: `pa-ask:${payload.topic}`,
      title: payload.title,
      body: payload.body,
      choices: payload.choices,
      recommendation: payload.recommendation,
      default: payload.default,
      deadline,
    };

    // As in relay-toy: "sent" means the record reached the sink; after "sending"
    // it may or may not have, and the relay ledger drops a second copy.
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
      title: payload.title,
      choices: payload.choices,
      data: { body: payload.body, deadline, reportVersion: VERSION, topic: payload.topic },
      timeout: Duration.minutes(payload.timeoutMinutes),
    });
    // The server stamps answeredAt when the answer arrives; the timeout check runs
    // only every 15 seconds, so an answer can land just after the deadline.
    let outcome;
    if (Option.isNone(answer)) {
      outcome = { choice: payload.defaultChoice ?? null, source: "default", reason: undefined };
    } else {
      const answeredAt = answer.value.answeredAt;
      const late = answeredAt === undefined || Date.parse(answeredAt) > Date.parse(deadline);
      outcome = late
        ? { choice: payload.defaultChoice ?? null, source: "late", reason: undefined }
        : { choice: answer.value.choice, source: "answer", reason: answer.value.reason };
    }

    // One record per run: a re-run of this step keeps the first one.
    return yield* step(
      "record",
      { returns: Answer },
      Effect.gen(function* () {
        const entry = store.entry(`pa/ask/${payload.topic}`, Answer);
        const fresh = {
          topic: payload.topic,
          choice: outcome.choice,
          source: outcome.source,
          ...(outcome.reason ? { reason: outcome.reason } : {}),
          runId: run.id,
          at: new Date().toISOString(),
        };
        const kept = yield* entry.update((current) =>
          Option.isSome(current) && current.value.runId === run.id ? current.value : fresh,
        );
        return Option.getOrElse(kept, () => fresh);
      }),
    );
  }),
);
