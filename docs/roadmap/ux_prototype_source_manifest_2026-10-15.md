# Issue 172 approved prototype source manifest

Reference worktree: `C:\Users\gusta\.codex\worktrees\6ec8\inteligencia_licitacoes_ia\.scratch\ux-prototype`

Presence checks compare that directory with the integration worktree’s `.scratch/ux-prototype`. All approved entrypoints and listed assets exist in both. No broken local asset references were found in the approved source. Substantive asset comparisons below ignore CRLF differences; previously verified comparisons are intentionally omitted.

| Approved screen group | Actual local CSS/JS dependencies | Source of truth and production destination |
| --- | --- | --- |
| Home — `home-prototype.html` | `home-prototype.css`, `home-prototype.js`, `ux-hovers.js` (loads `ux-hovers.css` dynamically) | Approved reference: original worktree’s `home-prototype.html` and these adjacent assets. Production surface: `frontend/src/pages/HomePage.jsx`. |
| Configuration — `config-prototype.html` | `config-prototype.css`, `config-prototype.js`, `ux-hovers.js` (loads `ux-hovers.css` dynamically) | Approved reference: original worktree’s `config-prototype.html` and these adjacent assets. Production surface: `frontend/src/pages/ConfigPage.jsx` and `ConfigPage.css`. |
| Workspace Prices — `index.html`; Atas — `atas-prototype.html`; Benchmarking — `benchmark-workspace-final-prototype.html` | Shared `styles.css`, `app.js`, `atas-view.js`, `ux-hovers.js` (loads `ux-hovers.css` dynamically) | Approved reference: the three original-worktree entrypoints and shared adjacent assets. Production surface: `frontend/src/pages/WorkspacePage.jsx` and its imported component/style modules. |

## Provenance notes

- Remaining shared assets `config-prototype.js`, `app.js`, `atas-view.js`, `ux-hovers.js`, and dynamically loaded `ux-hovers.css` match between worktrees after CRLF normalization.
- `home-prototype.js` provides sample/mock home content and simulated screen transitions. `config-prototype.js` keeps setting changes in local in-memory state and includes prototype navigation. `atas-view.js` injects fictional ata/parent data, simulated loading states, and prototype route switching. Treat these as demo scaffolding, not production data or service dependencies.
- `app.js` contains useful interaction references (candidate expansion, selection, responsive drawer/rails) alongside prototype-only view switches and controls. Preserve the relevant interaction behavior as a reference; its prototype controls are not application dependencies. `ux-hovers.js`/`ux-hovers.css` add prototype explanatory tooltips, including focus handling; they are optional prototype chrome rather than required screen assets.
- The integration copy of `home-prototype.html` still links to `home-baseline.html`; that file exists there but is an obsolete comparison variant. The approved reference removes the link. Excluded baseline variants and screenshots are not source inputs.
- Entry points also link among approved screens; those local navigation targets exist in both worktrees. No other missing reference assets or broken approved-screen links were found.
