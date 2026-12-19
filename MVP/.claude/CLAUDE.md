# Sort Bot Evaluation API (MVP)

Take-home for a backend interview. The plan is `../Assignment/.claude/plans/MVP-PLAN.md`; the README is the reviewer-facing document. This code is the basis of a live-coding session, so keep it small and easy to change.

## Commands

- Set up: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
- Run: `.venv/bin/uvicorn app.main:app` (one worker only)
- Test: `.venv/bin/pytest -q` (34 tests, about 6 seconds)

## Conventions

- Handlers in `app/main.py` are plain `def` and only call the store or the evaluator.
- All shared state lives in `Store` behind its lock. Never hold that lock across a subprocess call.
- `app/harness.py` uses the standard library only; it runs with `python -I`.
- Never log bot source or edit tokens.
- Tests go through `TestClient` with real subprocesses and no mocks. Use the `make_client` fixture to override settings.
- When behavior changes, update the README tables and examples from a real run.
