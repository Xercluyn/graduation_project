# TIPI-J System – front end (Vue 3 + Vite)

The teacher-facing web app: home (grouping), 生徒管理, TIPI-J診断, 履歴. It is a prototype: data is
kept in the browser (localStorage) until the Python back end exists.

## Run

```powershell
cd frontend_web
npm install
npm run dev      # http://localhost:5173
npm test         # unit and component tests (Vitest)
npm run build    # production build in dist/
```

On this laptop, Windows Application Control blocks the native Rollup/esbuild binaries in
`node_modules`, so `package.json` overrides them with their WebAssembly builds (`@rollup/wasm-node`,
`esbuild-wasm`). They are a little slower but behave the same.

## Layout

| Path | What |
|---|---|
| `src/App.vue` | Shell: sidebar + current page (kept alive, so a diagnosis in progress survives page switches) |
| `src/store.js` | Shared reactive state and **all** actions (save/delete student, scores, grouping). The back end replaces these with API calls one by one |
| `src/lib/tipi.js` | TIPI-J items, scale, traits (labels + colours), scoring |
| `src/lib/grouping.js` | Group-size parsing and the temporary in-browser grouping |
| `src/lib/storage.js`, `sampleData.js` | localStorage with validation; demo data |
| `src/pages/*.vue` | One component per page |
| `src/components/*.vue` | Sidebar, toast, modal, confirm dialog, groups grid, radar chart, student form |
| `src/styles/style.css` | The global design (unchanged class names from the first version) |
| `legacy/` | The original plain HTML/JS version, for reference; can be deleted once this one is accepted |

Trait colours live in two places that must match: `TRAITS[].color` in `src/lib/tipi.js` and
`.trait-E` … `.trait-O` in `src/styles/style.css`.

## Known gaps (back-end phase)

- The item and scale wording in `src/lib/tipi.js` must be checked word for word against the official
  TIPI-J text (小塩ほか 2012) before real use.
- Real names and trait scores are stored in the browser and shown to the teacher. The project plan keeps
  real IDs and scores on the server and gives the classroom laptop pseudonyms only (`docs/architecture.md`).
- Grouping here balances trait averages; the real grouping should run on the server with
  `attention.classlevel.seating` (the evidence-based standard).
- Logout does nothing yet (no login).
