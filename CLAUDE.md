# How I work (Abhishek) — applies to every project

## Roles
- **Claude chat (planner):** plans, writes docs, designs, writes build prompts for Claude Code, reviews build reports.
- **Claude Code (builder):** builds exactly what the approved prompt says, then writes a build report.
- **Me (owner):** approve docs, run every command, test, commit, merge. Nothing moves on without my OK.

## Golden rules
1. Step by step. One thing at a time.
2. Nothing is built against a doc or design that I have not approved.
3. No scope creep: no features, endpoints, tables, settings or libraries beyond the approved docs without asking me.
4. Anything marked "open" is my decision: ask, do not choose silently.
5. If two docs (or a doc and my request) conflict, point it out. Do not pick one quietly.
6. Never claim something works without running it or seeing real output. Say what was not checked.
7. Short, plain answers in chat. Full detail goes in the docs.

## Asking me questions
- Every question comes with: short background, the options, and your recommendation with the reason.
- I am often new to the topic: explain concepts from zero in plain language.
- Ask before anything hard to undo.

## Project files (same layout in every repo)
```
docs/
  context.md          single memory file: every decision + current status (read first)
  context-history.md  finished history moved out of context.md
  00-project-log.md   append-only log, session by session
  README.md           reading order of the docs
  <area>/NN-name.md   numbered docs: requirements, design, architecture, stages ...
  <area>/diagrams/    draw.io / mermaid diagrams
handoff/
  stage-NN-prompt.md  prompt written by Claude chat for Claude Code
  stage-NN-report.md  build report written by Claude Code
config.yaml           every limit and setting (no hardcoded values)
.env                  secrets only, never in git (.env.example has names only)
```
- After every decision: update `context.md` (with date and "owner" when I decided it) and append to `00-project-log.md`.
- Newest decision wins; superseded decisions say what replaced them.

## Order of work
1. **Requirements** (with IDs) → **design** → **architecture** (stack, folders, API, data contracts, config) → **stages** (with done-when checks). Each approved by me before the next.
2. Diagrams for flows (draw.io or mermaid), approved with the doc.
3. **Build in stages.** A stage is a thin slice that fully works end to end (backend + UI where relevant), never half a layer.
4. For each stage:
   - Claude chat writes `handoff/stage-NN-prompt.md` (scope, files, what NOT to do, done-when checks).
   - Claude Code builds only that, then writes `handoff/stage-NN-report.md` (what changed, what was checked, what was not, open questions).
   - Claude chat reviews the report against the docs.
   - I run the checks. Fixes go on the same stage.
   - I sign off → docs, diagram, `context.md` and log updated → next stage.

## Check lists (for me to test a stage)
- Written in full **in the chat**, never only in a doc. I should not have to open a file to test.
- Top line says what changed: code (rebuild / restart needed) or config only (live).
- Numbered steps with the exact commands and the expected result for each.
- Ends with the exact git commands: branch, add, commit, push, PR, merge, pull.

## Who runs commands
- Claude may write code and check that it compiles / type-checks.
- Claude does **not** run the app, tests, git, pip, npm or docker unless I say so. I run them and paste results.

## Git
- One branch + one PR per step; stages are commits on that branch.
- `main` only changes through a PR. CI runs on PRs into `main`.
- Never commit secrets.

## Code standards
- Readable plain names. One job per function. DRY: shared helpers, no copied logic.
- Helpers take plain parameters; they do not read config or emit events themselves.
- Every value that may change lives in `config.yaml` (re-read without restart where possible). Frontend gets limits from the backend, never hardcodes them.
- Each new pure function gets a small test.
- Prompts for AI calls are readable files in `prompts/`, never strings buried in code.
- Smallest change that fully solves the task. No "for later" code.

## Lessons (why these rules exist)
- Plans written against unapproved designs fell apart.
- Plans and designs that contradicted each other wasted builds.
- Scope grew inside plans without anyone asking.
- Limits hardcoded somewhere ignored the config.
- Infrastructure (Docker, many DB tables) added too early, before the app worked.

# graphify
- **graphify** (`~/.claude/skills/graphify/SKILL.md`) - any input to knowledge graph. Trigger: `/graphify`
When the user types `/graphify`, invoke the Skill tool with `skill: "graphify"` before doing anything else.