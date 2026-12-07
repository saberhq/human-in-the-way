---
name: handoff
description: Hand a task on when this session stops in the middle of it, as one short file the next session reads first. Use when the person says /handoff, asks for a hand-off, or this session must stop before its task is done.
---

# Hand-off

For a session that stops mid-thread on a task it holds. The hand-off points at things; it does not
copy them.

1. Pick a slug: two to five lower-case words joined by hyphens that name the thread, such as
   `the-gaps`. Make the file with the tool, naming your task, as a command of its own (never after
   `cd`, and never joined to another command with `&&` or `;`):

       hitw handoff new T12 the-gaps

   It prints the path it wrote, in the hand-offs folder, dated today.
2. Fill its six parts from the task's file and from this session's own work:
   - **The thread in plain words**: what the work is and where it stands, in a few sentences.
   - **Start here**: the one file or command the next session opens first.
   - **Current state**: what is done, what is half-done, what is untested; file paths, not copies.
   - **Decisions**: each choice made in this session, with its reason in one line.
   - **Next steps**: one line each, in order.
   - **Pointers**: the files, commits and questions (`A<n>`) that matter, one line each.
3. Add one dated line to the task file's `## Log`: `- YYYY-MM-DD · handed off · <your short id>`.
4. End the reply with the STATUS line, state `returned`, and the pointer naming the hand-off, and
   no `ASK` line: the hand-off says it all, and a note would wait on the desk for nobody. Write the
   two lines flush left, as the reply's last lines, outside any code block; here they are indented
   only to set them off:

       STATUS · <your short id> · T12 · returned
       → <the hand-off's path>

Once another session takes it, the hand-off is frozen: a later stop writes a new one.

When the tool refuses (no file for the task, or the kit not on here), write the file by hand in the
hand-offs folder, named `YYYY-MM-DD-t12-the-gaps.md`, from the folder's `TEMPLATE.md`.
