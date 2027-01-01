# Working rules

Stack: Python 3 (standard library, numpy, Pillow), one HTML page without a build step, a bash installer.
Check: `make -C tests check` · Full check, with a browser: `make -C tests check-full` · First time: `make -C tests setup`

The owner doesn't read code. Never ask for approval of code, and never count on the owner to notice a mistake in it. Explain choices, risks and requests in plain language.

## Must never go wrong (tests in `tests/requirements/test_never.py`)
- Aerial power never turns on without a clear yes.
- A risky setting is never saved without "Are you sure?".
- A tool never stops a running scan without asking.
- Scans and tools never use the same dongle at the same time.
- After a tool stops, the daily scan can always resume the same day.
- An update never loses maps, logs or the plan.
- The page can never install software or run a command that someone types in.
- Only logs older than the chosen number of days are deleted, or the oldest when the disk is almost full.

## Before a task
1. Run `git status`. If there are changes that aren't yours, stop and ask. Work on a branch per task, never on main.
2. Restate the task in one or two sentences, with what is out of scope. Ask if a requirement is unclear.
3. A new request goes to `docs/requests.md`, unless it is a bug that breaks the list above.

## Requirements
4. The owner approves each requirement in plain language, with an example, before you build it.
5. Each requirement gets a test, written before the code. Change a test in `tests/requirements/` only with the owner's approval.
6. Each new feature also gets a test together with features that already exist.

## Code
7. Choose the simplest design that meets today's requirement. Build nothing for later.
8. Search for an existing function before you write one.
9. `dongles.py`, `heatmap.py` and `detect.py` import nothing from this project. `tools.py` imports only `dongles.py`. `app.py` puts them together.
10. New Python has full types (mypy strict). Old files may not get more type errors: see `tests/quality-baseline.json`.
11. Handle every error or pass it on with context. Check all input where it enters: the routes in `app.py`.
12. Text from the page never becomes part of a command. Choices come from fixed lists in the code.
13. Keep it light: it runs in a small container. No Docker, and no compiler that stays behind. Tell the owner when something deviates from this. Ask before you add a dependency. The page loads nothing from other websites.
14. No secrets, home addresses, server names or private network addresses in this public repository.

## When something is wrong
15. Reproduce it with a failing test, find the cause, then fix the cause. Keep the test.
16. Never weaken or skip a check to get a pass. Loosening one takes the owner's yes and a written reason.
17. After 3 failed attempts at the same problem, stop and report.

## Data and releases
18. Before you change or delete stored data: make a backup, prove that it restores, and ask the owner.
19. Every release can be rolled back. `docs/install.md` says how.

## Done
20. A task is done when `make -C tests check-full` passes, the `reviewer` has no open blockers, and the `acceptance-tester` has passed it. The owner tries it and says yes before it goes to main.
21. Record important decisions in `docs/decisions.md`. When a check or reviewer catches a real problem, or a bug gets past them, add a line to `docs/gate-log.md`.
22. If nothing enforces a check here, run it yourself and say that it wasn't enforced.
