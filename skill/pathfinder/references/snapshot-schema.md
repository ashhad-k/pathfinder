# The snapshot format

The page reads one JSON object from `<script id="data" type="application/json">`. `build_page.py` writes it (also to `snapshot.json`). You need this reference when hand-writing routes or events in `extra.json`, when overriding wording through `cfg`, or when producing a snapshot by some other means.

Short field names are historical: the page was first built for one codebase and its snapshots must stay loadable as baselines for Compare. Some names (`cedar`, `px`, `onboarding`) describe that codebase; their general meaning is given below.

## Contents

- Top level
- meta
- modules
- code
- routes
- events
- flows
- cfg (vocabulary and settings)
- Limits and gotchas

---

## Top level

```jsonc
{
  "meta":    { ... },        // required
  "cfg":     { ... },        // optional; every key has a default
  "modules": { "nodes": [...], "edges": [...], "ext": [...], "eco": {...} },   // required, at least one node
  "code":    [ ... ],        // exports with notes
  "routes":  { "list": [...], "mounts": [...], "unmounted": [...], "viteKeys": [...] },
  "events":  { "types": [...], "subscriptions": [...], "consumers": [...] },
  "flows":   [ ... ],
  "overview": { "what", "diagrams": [ { "id", "tab", "kick", "title", "sub", "body", "cap", "n": [ {id, c, r, w, h, t, s, hue, kind, go} ], "e": [ [from, to, label, hue, {dash, bi, sides, still}] ] } ],
                "run": [ {t, note, steps} ], "first": { "flows": [ids], "files": [ {p, why} ] }, "terms": [[word, meaning]], "conventions": [..], "envs": [[name, where, what]], "people": [[area, who]], "sources": [..] },
  "reqs":    [ { "id", "title", "area", "need", "how", "flows": [ids], "terms": [[word, meaning]], "sources": [..],
                 "rules": [ { "r", "why", "is": "met|partial|differs|open", "note", "ev": [{p, l, s, st}], "tests": [..] } ] } ],
  "src":     { "<path>": { "<line>": "text", ... } },   // optional, written by rp_facts.py: sparse source lines, cut at 170 characters
  "facts":   { "files": { "<path>": { "t": [["schema.table", "r" | "w" | "wr", line, crossFlag]], "env": ["NAME"], "tests": ["path"] } },
               "tables": { "schema.table": ["path", ...] }, "ntables": 0, "ntests": 0,
               "has": { "tables": true, "tests": true, "own": true, "src": true }, "srcFn": [withCode, total] }   // files[].tests holds at most 12 paths; files[].nt is the full count when there are more
}
```

In `snapshot.json` and in the page, `src` is stored as `srcz`: the same object as JSON, gzip-compressed and base64-encoded. The page unpacks it before its first render (browsers without `DecompressionStream` show notes and links only). `src` holds lines l-4 to l+9 around each walk-through citation, l to l+13 for each exported function or class, and line to line+2 for each route. `crossFlag` is 1 when `facts.ownSchema` says the file is outside the table's schema. Both sections are optional: without `src` the page shows notes and links only; without `facts` the data sections and the two extra city colours are hidden.

A baseline for Compare needs only `meta`, `modules.nodes`, `modules.edges`, and optionally `code` and `routes.list`.

## meta

| Field | Meaning |
|---|---|
| `sha` | Full commit id. Used in links and to key "reviewed" marks. |
| `short` | Eight characters of it, shown in the page. |
| `date` | Commit date, `YYYY-MM-DD`. Compare refuses a baseline newer than the page. |
| `web` | Repository URL without `.git` (`https://host/org/repo`), or empty. |

## modules

`nodes[i]` — one per file; the index is the file's id everywhere else.

| Field | Meaning |
|---|---|
| `p` | Path from the repository root, `/` separated. Unique. |
| `g` | Kind of code (layer). Any string without `|`. |
| `a` | Area: a folder path used for coarse grouping. |
| `loc` | Lines. |
| `ext` | Names of external packages the file imports. |
| `sl` | Feature slice. Optional; if no node has one the page infers slices from names. |
| `d` | Number of files that import this one directly or indirectly. Optional; if every node has it the page skips computing it, which matters above a few thousand files. Must equal the transitive importer count over all edges. |

`edges` — `[from, to, dynamic]`: file `from` imports file `to`; `dynamic` is 1 for a lazy or dynamic import (left out of cycle detection), else 0.

`ext` — `[[package, filesImportingIt], ...]`, most used first. Informational.

`eco` — `{package: ecosystemKey}`. Only for repositories that mix ecosystems; keys refer to `cfg.pkg.ecos`.

## code

One entry per exported declaration.

| Field | Meaning |
|---|---|
| `n` | Name. `Class.method` for methods. |
| `k` | `f` function, `c` class, `v` value, `t` type. |
| `p`, `l` | File and line. |
| `s` | What it does. May be empty. |
| `cb` | Called by. May be empty; an empty `cb` on a function is the "no Called by note" signal. Naming the caller's file (`lib/router.js run()`) lets the city link to it. |
| `cl`, `cn` | Optional, written by the scanner when it derives the callers: `cl` is up to eight `[file index, function name]` pairs (the index is into `modules.nodes`; the name may be empty) and `cn` the number of calling files found (capped at 40). The function sidebar draws them as a graph; without them it shows `cb` as text. |
| `bc` | Business case. May be empty. |

All three notes must be strings (empty, not null).

## routes

`list[]`

| Field | Meaning |
|---|---|
| `m` | Method: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`; anything else (`ANY`, `HEAD`) is shown uncoloured. |
| `path` | Full path with mount prefixes; parameters as `:name`. |
| `file`, `line` | Where the route is defined. |
| `cedar` | The permission check found: an action, permission, role, policy or guard name. `null` when none was found. |
| `how` | How the check is named: `route` (on the route), `expression` (a constant; `expr` holds it and `cedar` its value), `file` (set once for the router, controller or file), `unresolved` (a constant that could not be resolved), or `null`. |
| `expr` | The constant expression, for `expression` and `unresolved`. |
| `res` | Resource type the check applies to, if the code states one. |
| `enf` | 1 if the check is the strict variant (names a specific permission, or the codebase's own enforcement flag). |
| `owner` | Owning team, service or feature, or `null`. |
| `px` | Second check passed (1) or not (0). Meaning is described by `cfg.proxy`; set 1 everywhere when there is none. |

`mounts[]` — `{path, file, from, line}`: router file `file` is mounted at `path` by `from` at `line`.

`unmounted[]` — route files nothing mounts.

`viteKeys[]` — the proxy prefixes found, informational.

## events

`types[]`

| Field | Meaning |
|---|---|
| `type` | The event name. |
| `label` | Human label. |
| `desc` | One-line description. |
| `src` | Who emits or registers it; colours the emitter (first three distinct values get colours). |
| `p`, `line` | Definition site (registry entry, or first publish call). `p` falls back to `cfg.events.registry`. |
| `expr` | Constant the code uses for it, if any. `resolved` is 1. |
| `fam` | Family for grouping on the bus. Optional; default is the text before the first `.`, `:` or `/`. |
| `refs[]` | `{p, l, tags}`: files that name the type. A tag equal to `cfg.events.publishTag` marks a publish call. Other tags are shown as written (`subscribes`, `registry`, `consumer`). |

`subscriptions[]` — `{fn, name, types[], enabled, actions[], onboarding, p, l}`. One per function that registers listeners. `enabled` is the text `"true"`, `"false"` or an expression. `onboarding` is 1 when the registration happens automatically (wording in `cfg.events.auto*`).

`consumers[]` — `{p, keys[], actions[], events[], required[]}`. One per module that handles events: the keys it registers under, its handler functions, the types it names, and any pairs that must be registered for the process to start.

## flows

See `flows.md`. In the snapshot each reference also carries `st` (`verified`, `relocated`, `located`, `unverified`) and a flow may carry `search: 1`.

## cfg

Everything the page says that is specific to one codebase. All keys optional. The scanner fills them; override through `"cfg"` in `profile.json` or `extra.json`.

| Key | Default | Used for |
|---|---|---|
| `name` | "This codebase" | Brand in the menu and the page title. |
| `branch` | "main" | "main at 1a2b3c4d". |
| `root` | "" | Folder stripped from displayed paths. |
| `host.name`, `host.blob`, `host.line` | "GitHub", `{web}/blob/{sha}/{path}`, `#L{line}` | Links to the code. Placeholders `{web} {sha} {path} {line}`. Only http(s), vscode, cursor, idea and file links are allowed; otherwise links are hidden. |
| `kinds` | order of appearance | Row order of the import matrix. |
| `layerRules` | routes only from routes/entry; data-access not into middleware or routes | The layering signal. `{to, notFrom}` or `{from, to}`; values may be lists. |
| `layerText`, `layerShort`, `layerNote` | generic | How the page explains the layering signal. |
| `sliceText` | generic | Footnote under the feature grouping. |
| `modulesLede` | generic | Lede of the Modules view. |
| `defaultModule` | the top-ranked file | File first shown in Modules. |
| `storageKey` | from the repository URL | Browser storage key for progress and "reviewed" marks. |
| `guard.name` | "permission check" | The noun used everywhere ("Routes with no … found"). |
| `guard.enforced` | generic | Tooltip explaining "enforced". |
| `guard.fileHow` | generic | Text for a router-wide check. Backticks become code. |
| `owner.name`, `owner.source` | "Owner", "" | Column title; "none listed in …". |
| `proxy` | null (hidden) | The second route check: `{name, short, colorBy, yes, no, noLong, noLabel, noSub, stepYes, stepNo}`. |
| `notes.cb`, `notes.bc` | "Called by", "Business case" | Labels of the two notes. |
| `notes.cbHow`, `notes.none` | generic | Explanations of a missing note. |
| `routes.lede`, `routes.how`, `routes.client` | generic | Lede, "How to read this table", first station of a route's journey. |
| `events.registry` | "" | File that defines event types. |
| `events.publishTag`, `events.publishCall` | "publishes", "publish call" | Which ref tag is a publish; how to name it in prose. |
| `events.autoCol`, `autoYes`, `autoNo`, `autoYesLong`, `autoTile` | "Wired at startup", … | Wording for `subscriptions[].onboarding`. |
| `events.noSub`, `events.noneWhy` | generic | Wording when nothing subscribes. |
| `events.lede`, `subHow`, `conHow`, `srcText` | generic | Help texts of the Events view. |
| `events.flow`, `events.defaultType`, `events.consumerDir` | "eventflow", most referenced, "" | Linked walk-through, first selected type, folder stripped from consumer paths. |
| `pkg.stdNames` | [] | Package names that are standard library. |
| `pkg.notPkg` | [] | Names wrongly read as packages; listed apart. |
| `pkg.default`, `pkg.ecos` | first ecosystem | Per ecosystem: `{name, pkg, url, std, stdShort, stdUrl, stdDoc}`; `{name}` in URLs. |
| `pkg.labels` | generic | `{third, std, thirdPhrase, stdPhrase}` for the package filter and lede. |

Label values are plain text; the characters `< > & " '` and backticks are stripped from them. These help texts may use backticks for code: `routes.lede`, `routes.how`, `events.lede`, `events.subHow`, `events.conHow`, `events.srcText`, `modulesLede`, `layerNote`, `guard.fileHow`, `notes.none`. Everything else is shown as written.

## Limits and gotchas

- `flows[].id` must match `^[a-z0-9_]+$`; a flow needs at least two lanes and every `f`/`t` must be a valid lane index, or the diagram breaks.
- Kind and slice names must not contain `|`.
- `code[].k` outside `f c v t` is shown as "value".
- Strings are escaped by the page; do not put HTML in them.
- Page weight is roughly the snapshot size plus 1.1 MB. Ten thousand exports with notes is about 4 MB, which is fine; beyond 8,000 files the first paint of the city and the queue slows down.
- `</` inside the JSON is written as `<\/` when embedded; `build_page.py` does this.

## `services`

Written by `rp_services.detect(snap, repo)`; `{"kinds": [], "list": []}` when the build has no `--repo`.

- `kinds`: `[[id, title], …]` in display order, only kinds that have a service.
- `list[]`: `id`, `kind`, `name`, `files[]` (`p` path, `n` operation count, `ops` as `[name, "r"|"w", line]`, `test` when the file is a test), `env[]` (setting names only), `decl[]` (`[what, name, file, line]` from infrastructure files), `tables` (database only).

## `docs`

Written by the build: a map of repository path to document text for every `.md`, `.mdx`, `.rst` or `.txt` path in `reqs[].sources` and `overview.sources`. Absent without `--repo` or with `--no-source`.

## `cfg.lanes`

Optional, through `extra.json`: `[[name, hint, [kinds]], …]`, the lanes of the Layers view from the top of a request to the bottom. Without it the page uses its defaults and gives each kind it does not know a lane of its own.

