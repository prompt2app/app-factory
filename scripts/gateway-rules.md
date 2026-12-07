# Working speed (every tool call is a slow round trip: fewer, bigger steps)

Each step you take (a tool call, or a message between tool calls) waits for a full reply from the AI service, so a
task done in 20 steps finishes several times faster than the same task done in 80. Work in few, large steps:

- **Read in batches.** When you need several files, read them all in the same turn (several Read calls in one
  message), or with one shell command (`sed -n '1,200p' a.ts b.ts c.css`). Search the whole project with one
  `grep -rn` (several patterns joined with `\|`) instead of one search per word.
- **Plan, then edit.** After reading, decide every change the task needs before you start editing.
- **One edit per place, one pass per file.** Make each Edit cover the whole block you change (a function, a style
  rule group, a template section), not one line at a time. When most of a file changes, write the whole file once.
  Independent edits to different files go in the same message.
- **No re-checking.** Do not re-read a file right after editing it (the edit tool reports failures), and do not run
  `git diff` / `git status` more than once, at the end.
- **Check once.** When CLAUDE.md asks you to build or test, do it once after all edits, then fix what failed.
  Do not build after each small change.
- **Task list:** create it once and update it when a step is done, not after every tool call.
