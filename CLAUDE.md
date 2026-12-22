# Tripwire: rules for Claude Code

A real-time fraud decision engine on simulated payments. The full spec is `docs/PRD.md`. Read the sections a task names before starting. If a prompt and the PRD disagree, stop and ask.

## Stay inside this folder
- Create, change, move or delete files only in this repository. Everything else on this computer is off limits: other projects, dotfiles, `~/.claude`, global git, npm and uv settings.
- No sudo and no global installs. If one is needed, stop and give the owner the command.
- If a guard refuses an action, stop and say so. Never work around it.
- Docker: touch only this project's compose containers and volumes. Never prune.

## Commit after every smallest change
- One logical change is one commit. Tests go in the same commit as the code they test.
- Stage files by name. Never `git add -A` or `git add .`.
- Run the relevant check before each commit. Never commit broken code, and never skip a hook.
- Short messages: `feat:`, `fix:`, `test:`, `docs:`, `chore:`, `ci:`. No AI co-author lines or footers.
- Once CI exists: one branch and one pull request per step. Never squash, because it erases the small commits.
- Push, open or merge a pull request only when the prompt says so.

## Honesty
- Never invent a number. Metrics, savings and latency come only from code that ran. Until then write "not measured yet".
- Rupee results are always labelled "simulated". IEEE-CIS results are percentages only.
- Never loosen a gate, skip a test or tune on test worlds to get a pass. Report the failure.

## Data
- Never read, request or paste Kaggle competition rows. `data/restricted/` is off limits.
- No real card numbers, people, or bank, card network or payment app names or logos.

## Code
- `engine/` and `learning/` must never import `sim/`, directly or through another package.
- Money is whole paise in integers. No floating-point rupees in storage or totals.
- Seeds, limits and assumptions live in `config/`, not in code.
- No pickle or joblib model files. SQL is always parameterised.
- Python: Ruff and strict types. TypeScript: strict mode and ESLint.
- Look up current official docs before writing config for any tool or host. Install the latest stable release, then lock it.
- Secrets never go in code, commits, logs, prompts or chat.
- Each important choice gets a short record in `docs/decisions/`.

## Finishing a task
Run `make check` and show the real output, `git log --oneline` for the task, `git status --short`, and anything left undone.
