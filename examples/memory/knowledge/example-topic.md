# Home printer (example)

A fictional topic file. Its index line in MEMORY.md would read:
`- knowledge/example-topic.md: printing or scanning at home`.

- Printing works from this Mac through the system queue `Office_Printer`:
  `lp -d Office_Printer <file.pdf>`. Source: verified by a task, 2026-01-15.
- Double-sided printing: add `-o sides=two-sided-long-edge`. Source: verified
  by a task, 2026-01-15.
- Scanning to this Mac fails: the scanner's app needs a signed-in desktop
  session. The owner scans from their phone instead. Source: the owner,
  2026-01-16.
