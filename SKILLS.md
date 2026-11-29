# Skill consigliate per agenti AI

Questo repository non ridistribuisce copie di skill di terze parti, così da rispettare
integralmente le rispettive licenze e lasciare che ciascun utente installi sempre le
versioni aggiornate dalle fonti originali.

Le skill installate in `.agents/skills/` (con symlink opzionali in `.claude/skills/`)
sono ignorate da Git (`.gitignore`).

## Elenco skill consigliate

| Skill | Ambito | Repository / Fonte | Licenza upstream |
|---|---|---|---|
| `remotion-best-practices` | Animazioni, audio, sottotitoli e best practice Remotion | https://github.com/remotion-dev/skills | Verificare nel repository upstream |
| `bang-motion` | Motion graphics cinematiche HTML + GSAP esportabili in MP4 | https://github.com/bangtutorial/bang-motion | MIT |
| `lemo-opuscar` | Cortometraggi animati in stili visivi definiti | https://github.com/lemomo-ai/lemo-opuscar | MIT (codice) · CC BY-NC 4.0 (guide Markdown) |
| `animation-vocabulary` | Glossario e lessico del movimento UI/web | https://github.com/emilkowalski/skills | MIT |
| `ponytail` | Soluzioni minimali e pragmatiche (YAGNI) | https://github.com/DietrichGebert/ponytail | MIT |
| `caveman` | Comunicazione compatta ad alta densità | https://github.com/DietrichGebert/ponytail | MIT |
| `to-tickets` | Scomposizione di piani e PRD in task operativi | Matt Pocock (MIT) | MIT |
| `gsap-scrolltrigger` | Animazioni GSAP e ScrollTrigger | *(installabile dalla propria libreria skill)* | Verificare alla fonte |
| `threejs` | Scene 3D e WebGL con three.js | *(installabile dalla propria libreria skill)* | Verificare alla fonte |
| `theatrejs` | Animazione 3D/JS con keyframe visuali (Theatre.js) | *(installabile dalla propria libreria skill)* | Verificare alla fonte |
| `grill-with-docs` | Revisione critica di piani con ADR e glossario | *(installabile dalla propria libreria skill)* | Verificare alla fonte |

## Come installarle

Puoi installare le skill dai rispettivi repository nella cartella `.agents/skills/<nome>/`
(ad esempio tramite `npx skills add <owner>/<repo>` oppure clonando la singola skill) e,
se usi anche Claude Code, creare un symlink in `.claude/skills/<nome>`.

### Se usi un overlay privato (`custom/skills/`)

Se conservi le tue skill nel sub-repository privato `custom/skills/`, puoi collegarle
automaticamente in `.agents/skills/` e `.claude/skills/` con:

```bash
npm run link:skills
```

Lo script [scripts/link-custom-skills.sh](scripts/link-custom-skills.sh) crea i symlink
relativi locali (ignorati da Git nel repository pubblico).
