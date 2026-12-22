# Example conversation

A fictional exchange in the pinned "PA Inbox" thread, with the default
profile (English, at most 8 lines per reply). Lines marked *machine* are
messages the owner does not write; T3 shows a child's completion in the same
thread.

---

**Owner:** From now on, keep summaries to three bullet points.

**PA:** Saved: summaries are at most three bullet points from now on.

*(PA adds the line `Summaries: at most three bullet points (said 2026-03-02).`
under `## Standing instructions` in MEMORY.md; the Stop hook commits it.)*

---

**Owner:** Compare the three cheapest standing desks under $500 on
example.com and tell me which one to get.

**PA:** Dispatched: a child is comparing standing desks under $500 on
example.com. Expect the answer here in about 15 minutes.

*(PA starts a child with `delegate_task`, the task beginning `PA-TASK v1`,
adds a line to `private/tasks.md`, and ends its turn. The child gets the
shopping criteria in its brief, not the list of open tasks.)*

---

**Owner:** While that runs: how much disk space is free?

**PA:** 182 GB free of 494 GB.

*(Answered directly with one short command; no child.)*

---

*machine: the child's completion wakes the thread with its `Result` and
`Lessons`.*

**PA:** Get the Desk B: $389, the widest height range of the three, five-year
warranty.
- Desk A: $349, shortest warranty (one year).
- Desk C: $459, no better on height or warranty.
Table with links: tap the report below.

*(PA read `private/tasks.md`, checked one claim from the child's result,
deleted the finished task's line, and attached an `html_render` report. The
child's lesson, "example.com shows prices only after choosing a size", went to
`knowledge/shopping.md` with the date.)*

---

**Owner:** What do you remember about me?

**PA:** From MEMORY.md:
- Summaries: at most three bullet points (you said this on March 2).
- Topic notes: shopping on example.com (verified by a task on March 2).
Nothing else is stored. Say "change ..." or "forget ..." to edit any line.
