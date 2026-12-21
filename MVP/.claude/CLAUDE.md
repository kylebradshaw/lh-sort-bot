# Sort Bot Evaluation API (MVP)

Take-home for a backend interview. The plan is `../Assignment/.claude/plans/MVP-PLAN.md`; the README is the reviewer-facing document. This code is the basis of a live-coding session, so keep it small and easy to change.

## Commands

- Set up: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
- Run: `./start.sh` (sets up `.venv`, reloads on change, `x` or Ctrl+C stops it) or `.venv/bin/uvicorn app.main:create_app --factory` (one worker only; there is no module-level `app`)
- Test: `.venv/bin/pytest -q` (64 tests, about 10 seconds)
- Seed: `./seed.sh` while the server is up loads every bot in `examples/` and evaluates each on the small suite; it skips bots (by name) and evaluations that exist, so it is safe to run again. A new example file must be added to `SEED_BOTS` in `app/seed.py` or a test fails
- Fill up: `./fillup.sh [rounds]` after the seed runs every seeded bot on all three suites (about 3.5 minutes a round); every run adds evaluations
- Add a suite: `./add_suite.sh [name] [file]` in the `MVP` folder while the server is up reads a client's data file from `client_data/` (default `client_data/inputs_uniq.txt`, suite `uniq`) and sends its lines to `POST /suites`. It needs `curl` and `jq`, skips a suite that exists, and prints the edit token. `docs/client-data.md` is the client guide
- OpenAPI export: `.venv/bin/python -m app.export_openapi` after any change to a route or model; a test fails when `docs/openapi.json` is out of date

## Conventions

- The owner must be able to change any file live in an interview. Favor simple, readable modules over abstractions: plain functions and small classes, no metaprogramming, no clever one-liners, no new layers or base classes. If a change needs a new idea to read it, pick the plainer version.
- Handlers in `app/main.py` are plain `def` and only call the store or the evaluator.
- All shared state lives in `Store` behind its lock. Never hold that lock across a subprocess call.
- `app/harness.py` uses the standard library only; it runs with `python -I`.
- `GET /evaluations` gives JSON to API clients and a page from `app/pages.py` to a browser (`Accept: text/html`); `v` picks the page. Pages are plain server-built HTML with no script, and every bot name goes through `html.escape`.
- Never log bot source or edit tokens.
- Built-in suite names live in `SUITE_NAMES` (`app/config.py`) and `SUITES` (`app/fillup.py`); a test keeps them equal. Every suite, built-in or made with `POST /suites`, is in the `Store`. `POST /suites` takes `lines` or a `filename` in the data folder, exactly one; both become cases in the store. Routes and pages take the names from `store.suite_names()` and never spell them out; `SUITE_NAMES` is only for the loader, the default of an evaluation and the delete guard. `docs/data-model.md` has the steps to add a data set.
- Tests go through `TestClient` with real subprocesses and no mocks. Pure functions may be tested directly, and `monkeypatch` is used only to force a `500`. Use the `make_client` fixture to override settings.
- When behavior changes, update the README tables and examples from a real run.
