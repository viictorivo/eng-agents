# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...
```

## Running the Agents

```bash
# Stage 1 — Worker: reads, plans, applies, and tests modernization
python worker.py /path/to/legacy/project [--model claude-opus-4-6]

# Stage 2 — Reviewer: independent validation after engineer inspects the diff
python reviewer.py /path/to/legacy/project [--model claude-opus-4-6] [--diff-base origin/main]
```

## Architecture

eng-agents is a two-agent Java/Kotlin modernization system. The **Worker** and **Reviewer** are intentionally independent — the Reviewer sees only the final diff and a handoff summary, never the Worker's reasoning.

**Workflow:**
```
[Worker] → modernization_plan.md + worker_summary.md
         → engineer inspects git diff
[Reviewer] → reports/<project>_<YYYY-MM-DD>.md  (APPROVED / APPROVED WITH WARNINGS / REJECTED)
```

**Worker** (`worker.py`) runs 4 sequential stages: map the legacy stack → apply modernization (Java 8→17+, Spring Boot, Maven/Gradle) → run and fix tests → write handoff documents. Tools available: Read, Glob, Grep, Edit, Write, Bash.

**Reviewer** (`reviewer.py`) runs 6 sequential stages: behavior equivalence (most critical) → tests → security → compatibility → code quality → emit verdict report. Tools: Read, Glob, Grep, Bash, Write (restricted to `reports/` only).

**Prompts** (`prompts/worker_system.md`, `prompts/reviewer_system.md`) contain all agent instructions and are versioned as Markdown. Edit them directly to change agent behavior — no code changes needed.

**Reports** (`reports/`) are git-tracked Markdown files. The naming convention is `<project-name>_<YYYY-MM-DD>.md`.

## Key Design Rules

- The Reviewer must never modify source files — only write to `reports/`.
- Both agents load their system prompt from disk at startup (`load_system_prompt()`), so prompt changes take effect immediately without restarting.
- `worker_summary.md` is the only handoff artifact from Worker to Reviewer. Keep it accurate.
- Target modernizations: Java 8 → Java 17+, Spring Boot upgrades, Maven/Gradle config updates, Jakarta EE migration.
