# Recommended AI Agent Skills

This repository does not redistribute copies of third-party skills, respecting their upstream licenses and allowing every user to install up-to-date versions directly from the original repositories.

Skills installed in `.agents/skills/` (with optional symlinks in `.claude/skills/`) are gitignored (`.gitignore`).

---

## Capability Matrix

| Category | Skill | Best Used For | Output / Engine | Upstream Source | Upstream License |
|---|---|---|---|---|---|
| **Video Engine** | `remotion-best-practices` | Frame-accurate React animations, audio sync, `@remotion/captions`, compositions | MP4 / PNG (`engines/remotion/`) | https://github.com/remotion-dev/skills | Check upstream repo |
| **Video Engine** | `bang-motion` | Cinematic HTML + GSAP motion graphics, kinetic typography, editorial promos | HTML / MP4 (`"engine": "bang-motion"`) | https://github.com/bangtutorial/bang-motion | MIT |
| **Video Engine** | `lemo-opuscar` | Stylized animated short films with defined art direction | MP4 (`"engine": "lemo-opuscar"`) | https://github.com/lemomo-ai/lemo-opuscar | MIT (code) · CC BY-NC 4.0 (Markdown guides) |
| **2D / 3D Motion** | `animation-vocabulary` | Precise motion & UI animation terminology glossary | Design & prompting | https://github.com/emilkowalski/skills | MIT |
| **2D / 3D Motion** | `gsap-scrolltrigger` | GSAP timelines, tweens, scroll/scrub choreography | Web / HTML + GSAP | *(install from your skill library)* | Check upstream |
| **2D / 3D Motion** | `threejs` | 3D scenes, WebGL, shaders, GLTF models, camera fly-throughs | WebGL / Remotion 3D | *(install from your skill library)* | Check upstream |
| **2D / 3D Motion** | `theatrejs` | Visually keyframed 3D/JS animation timelines (`@theatre/studio`) | WebGL / Three.js | *(install from your skill library)* | Check upstream |
| **Process & Quality** | `ponytail` | Minimal, YAGNI, standard-library-first engineering solutions | Code & architecture | https://github.com/DietrichGebert/ponytail | MIT |
| **Process & Quality** | `caveman` | High-density, ultra-compressed communication | Chat / token efficiency | https://github.com/DietrichGebert/ponytail | MIT |
| **Process & Quality** | `to-tickets` | Breaking plans and PRDs into actionable implementation issues | Planning & tracking | Matt Pocock | MIT |
| **Process & Quality** | `grill-with-docs` | Critical plan review with ADRs and domain glossary | Architecture review | *(install from your skill library)* | Check upstream |

---

## How to Install

Install skills from their upstream repositories into `.agents/skills/<name>/` (for example with `npx skills add <owner>/<repo>` or by cloning the skill directory). If you also use Claude Code, create a symlink in `.claude/skills/<name>`.

### Using a Private Overlay (`custom/skills/`)

If you maintain your skills in the private `custom/skills/` submodule, symlink all of them into `.agents/skills/` and `.claude/skills/` with a single command:

```bash
npm run link:skills
```

The script [scripts/link-custom-skills.sh](../scripts/link-custom-skills.sh) creates local relative symlinks (gitignored in the public repository).
