# AI Tools & Agent Skills Used

Per the assignment guidelines encouraging transparent use of AI development tools, this document records the AI tooling used to build the **Sort Bot Evaluation API** and the rationale behind each skill added to the repository.

## Primary Tool
* **Claude Code (CLI)** — Used interactively from the project root for design review, scaffolding, test authoring, and documentation.

## Project-Scoped Agent Skills (`skills.sh`)

Rather than loading a large, general-purpose bundle of prompts—which adds context noise and encourages over-engineering on a 2–3 hour assignment—this project intentionally uses a **lean set of 4–5 targeted skills** installed at project scope (`.claude/skills/` + `skills-lock.json`). Each skill maps directly to a core evaluation criterion in the specification.

| Skill | Source | Purpose in This Project | Assignment Alignment |
| :--- | :--- | :--- | :--- |
| `api-and-interface-design` | `addyosmani/agent-skills` | Guides REST resource modeling, HTTP status codes, consistent error schemas, and clean separation between API contracts and internal storage models. | **Clear API design & data modeling** (CRUD API + evaluation endpoints) |
| `fastapi-templates` | `wshobson/agents` | Enforces a clean, modular backend layout (routers/controllers, services, models, validation) that is straightforward to read and modify live. | **Code organization, input validation & extensibility** for the follow-up live-coding session |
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
npx skills add addyosmani/agent-skills --skill documentation-and-adrs -a claude-code -y
npx skills add github/awesome-copilot --skill excalidraw-diagram-generator -a claude-code -y
npx skills add wshobson/agents --skill fastapi-templates -a claude-code -y
npx skills add addyosmani/agent-skills --skill security-and-hardening -a claude-code -y
```