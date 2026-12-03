# Implementation, PR & Merge Policy

This document defines the Git workflow, pull request rules, and merge standards for **`animated-video-kit`** (public framework) and its optional private submodule **`custom/`** (`scienza-apprendere-custom`).

---

## 1. Repository Boundaries

- **Never mix public and private changes**:
  - Framework, engines (`engines/`), shared Python tools (`tools/`), wrappers (`scripts/`), tests (`tests/`), and English documentation (`docs/`, `README.md`, `AGENTS.md`) belong strictly to **`animated-video-kit`**.
  - Editorial series (`custom/progetti/`), thumbnails (`custom/copertine/`), publishing registry/dashboard (`custom/editorial/`), references, and personal skills belong strictly to **`custom/`**.
- `custom/` is configured with `ignore = all` in `.gitmodules` so daily editorial work never pollutes the public repository history.

---

## 2. Branching & Merge Policy

### Public Repository (`animated-video-kit`) — PR + Merge Only
- **`main` is protected**: **never commit directly to `main`**. Every change—regardless of size—must go through a short-lived branch and a Pull Request.
- **Branch naming**:
  - `feat/<scope>` — new feature or capability
  - `fix/<scope>` — bug fix
  - `refactor/<scope>` — structural reorganization without behavior change
  - `docs/<scope>` — documentation or agent instruction updates
  - `chore/<scope>` — tooling, CI, dependencies
- **Merge strategy**: **Squash and merge** into `main` (keeps a linear, readable history where 1 PR = 1 Conventional Commit), followed by automatic branch deletion.
- **CI gate**: GitHub Actions (`.github/workflows/ci.yml`) must pass (`pytest` + standalone `npm run compositions`) before merging.

### Private Submodule (`custom/`) — Hybrid Policy
- **Small / routine updates (micro-commits on `main` allowed)**:
  - Single-episode text/timing fixes, thumbnail renders/metadata updates, calendar/registry updates, and `custom/editorial/dashboard-pubblicazioni.html` regeneration.
- **Large changes (Branch + PR + Merge required)**:
  - Creating a **new series** (`serie/<name>`)
  - Structural refactors across multiple series or `custom/scripts/` (`refactor/<scope>`)
  - Major changes to thumbnail themes or editorial pipelines (`feat/<scope>`)
- **Merge strategy**: **Squash and merge** into `main` for PRs, deleting the feature branch after merge.

---

## 3. Commit Conventions

Use **Conventional Commits** (`<type>(<optional-scope>): <imperative summary>`):
- Types: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `ci`.
- On the public repository, commit messages, PR titles, PR descriptions, READMEs, and instruction files **must be in English**.
- Keep each PR focused on a single logical objective.

---

## 4. AI Agent Guardrails

- AI agents may create branches and prepare local changes, but **must never run `git push`, open a PR, or merge into `main` without explicit user approval**.
- Before proposing a PR or commit, the agent must run the applicable pre-PR checklist below and report exact verification results.

---

## 5. Pre-PR Quality Checklists

### Public Repository (`animated-video-kit`)
- [ ] `.venv/bin/pytest -q` passes (100% green; new tests added for new features/fixes).
- [ ] `npm run compositions` passes (standalone Remotion bundle works cleanly even without `custom/`).
- [ ] Zero secrets, credentials, media binaries, or private series references in `git diff`.
- [ ] All READMEs, guides, and agent instructions are updated and written in **English**.

### Private Submodule (`custom/`)
- [ ] `npm run compositions` passes for all series compositions.
- [ ] `python3 custom/scripts/genera_dashboard_pubblicazioni.py` has been run if episodes, schedule, or thumbnails changed.
- [ ] New series declare `"licenza"` in `serie.json`; new episodes verify **Mayer's CTML principles** in `src/<ep>/storyboard.md` and include a verified `1280×720` thumbnail.
