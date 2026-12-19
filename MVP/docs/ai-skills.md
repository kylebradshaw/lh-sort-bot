# AI Tools & Agent Skills Used

Per the assignment guidelines encouraging transparent use of AI development tools, this document records the AI tooling used to build the **Sort Bot Evaluation API** and the rationale behind each skill added to the repository.

## Primary Tool
* **Claude Code (CLI)** — Used interactively from the project root for design review, scaffolding, test authoring, and documentation.

## Project-Scoped Agent Skills (`skills.sh`)

Rather than loading a large, general-purpose bundle of prompts—which adds context noise and encourages over-engineering on a 2–3 hour assignment—this project intentionally uses a **lean set of 4–5 targeted skills** installed at project scope (`.claude/skills/` + `skills-lock.json`). Each skill maps directly to a core evaluation criterion in the specification.

| Skill | Source | Purpose in This Project | Assignment Alignment |
| :--- | :--- | :--- | :--- |
| `api-and-interface-design` | `addyosmani/agent-skills` | Guides REST resource modeling, HTTP status codes, consistent error schemas, and clean separation between API contracts and internal storage models. | **Clear API design & data modeling** (CRUD API + evaluation endpoints) |
| `fastapi-templates` | `wshobson/agents` | Enforces a clean, modular backend layout (routers/controllers, services, models, validation) that is straightforward to read and modify live. | **Code organization, input validation & extensibility** for maintenance purposes |
| `documentation-and-adrs` | `addyosmani/agent-skills` | Structures the README and lightweight Architecture Decision Records (ADRs) so trade-offs and rejected alternatives are captured clearly alongside the code. | **Documenting design choices & trade-offs** |
| `excalidraw-diagram-generator` | `github/awesome-copilot` | Generates an editable `.excalidraw` architecture and evaluation-flow diagram stored in `docs/` for visual documentation and follow-up discussion. | **System diagramming & Excalidraw follow-up prep** |
| `security-and-hardening` | `addyosmani/agent-skills` | Provides a lightweight threat-model checklist for executing user-submitted sorting code (timeouts, input bounds, subprocess isolation, and documenting production sandboxing trade-offs). | **Error handling, edge cases & safe execution of user-submitted bots** |

## Design Philosophy Behind This Setup

1. **Right-sized for a 2–3 hour scope:** Keeping the skill set to 4–5 focused capabilities prevents unnecessary enterprise boilerplate while keeping API quality, edge-case handling, and documentation sharp.
2. **Reproducible & isolated:** All skills are installed at project scope (`skills-lock.json`) rather than relying on undocumented global machine configuration.
3. **Human ownership of architecture and code:** Skills were used as design checklists and accelerators, not autopilot. Every design decision, data model, and module boundary was reviewed and kept simple so the codebase can be confidently extended during the live-coding follow-up.

## Reproducing the Skill Setup

To reinstall the exact project-scoped skills for Claude Code:

```bash
# Restore from lockfile
npx skills install
```

Or install individually:

```bash
npx skills add addyosmani/agent-skills --skill api-and-interface-design -a claude-code -y
npx skills add wshobson/agents --skill fastapi-templates -a claude-code -y
npx skills add addyosmani/agent-skills --skill documentation-and-adrs -a claude-code -y
npx skills add github/awesome-copilot --skill excalidraw-diagram-generator -a claude-code -y
npx skills add addyosmani/agent-skills --skill security-and-hardening -a claude-code -y
```

## SKILLS APPLIED

### 1. `api-and-interface-design`

I reviewed the API against the skill's checklist. It holds up well: every route has typed Pydantic input and output, the committed docs/openapi.json has a drift test, 401, 403, 404 and 422 are used correctly, and the sync-versus-async trade-off is documented. I found four gaps worth a small edit and two worth a README line, and confirmed each one against the running app.

Suggested edits, most important first

1. Reject unknown body fields (app/models.py:18, app/models.py:52). Today a typo is silently ignored. POST /bots/1/evaluations {"suite": ["small"]} returned 201 and ran all three suites. On the real data that turns a 1-second request into a 60-second one, which is the "easy to misuse" problem the skill warns about. Add one line to BotIn and EvaluationIn:
model_config = ConfigDict(extra="forbid")
After that the typo gets a 422 with extra_forbidden, in the same shape as your other validation errors (I checked that your handler still leaves out the input). It also means a client sending the planned language field today gets an error instead of a success it might come to rely on.

2. Add paging to both list endpoints and state their order (app/main.py:45, app/main.py:114, app/store.py:52, app/store.py:107). GET /bots/{id}/evaluations returns every evaluation with all 57 results each, and ?limit=1 is ignored. Add limit: int = Query(50, ge=1, le=200) and offset: int = Query(0, ge=0), do the slicing in Store, and keep the plain array so nothing breaks. Lists come back oldest first only because Python dicts keep insertion order. A test that pins this order makes the SQLite swap remember ORDER BY id.

3. Add a Location header to both 201 responses (app/main.py:36, app/main.py:87). Use /bots/{id} and /evaluations/{id}. It is two lines, and it makes the planned move to 202 plus Location an addition rather than a breaking change.

4. Add a test that the suite and status names match the API types (app/models.py:9-11 against app/config.py:7). SuiteName/SUITE_NAMES and Status/STATUSES are each defined twice. If an interviewer asks you to "add an xlarge suite" and you update only SUITE_NAMES, requests for the new suite get a 422. A test with typing.get_args(SuiteName) == SUITE_NAMES catches this without changing the app code.

5. README only: say which POSTs are not safe to retry. The checklist asks for this. Retrying POST /bots creates a second bot, and the first edit token is lost. A client that times out on a 60-second evaluation and retries gets 503, and then a second evaluation once the first finishes. One sentence in section 3 covers it. I would not add an Idempotency-Key: the skill itself says a key the server accepts but handles carelessly is worse than none.

6. README only: one error isn't JSON. A bad Host gets 400 text/plain "Invalid host header" from Starlette's middleware (README line 158). Every other error is JSON with detail. I'd document this rather than rewrite the host check yourself, because that is security code with port and IPv6 parsing to get right.

Lower priority (talking points, not edits now)

- Bot deleted during a run (main.py:110): after up to 60 seconds of waiting, the client gets the same 404 "Bot not found" as for a bot that never existed. A different message, or 409, would tell the two apart.
- Two ways to say "empty": CaseResult.detail uses "" while the time fields use null (models.py:69). Pick one before anyone depends on it.
- Duplicate field: Summary.suites repeats Evaluation.suites (models.py:80).
- Loose type: Health.status is typed str but is always "ok" (models.py:102).
- PUT acts partly like PATCH: it keeps the old name when name is left out. That is decision 12 in your plan, so be ready to defend it.

I left out some of the skill's defaults on purpose. camelCase fields and UPPER_SNAKE enum values come from TypeScript conventions; your API is consistently snake_case, and consistency is the real rule. I also left out a custom error envelope (you chose FastAPI's default shapes in decision 14), a /v1 prefix, and async 202 (already in your next steps).

How I checked

- I ran a throwaway script against the running app, which confirmed each behavior above.
- I applied edits 1–4 to a scratch copy, not your checkout. That came to about 24 lines added in app/ and 19 in the tests.
- With the edits, python -m app.export_openapi regenerated cleanly and 39 passed (your 37 tests plus 2 new ones).
- Nothing in your repo changed. The scratch copy is in this job's temp folder and is deleted with the job.

If you apply them, you still need to:
- re-run the OpenAPI export;
- update the README API table (the limit/offset parameters and the Location headers) and the status table from a real run;
- change the "37 tests" count in the README and .claude/CLAUDE.md.

result: The API review found four small fixes (reject unknown fields, add paging to lists, add Location headers, a name-drift test) and two README additions; the four fixes pass all tests in a scratch copy and your checkout is unchanged.

### 2. `fastapi-templates`

NOOP

### 3. `security-and-hardening`

