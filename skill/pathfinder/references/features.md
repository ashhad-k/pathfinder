# What the page shows and what each view needs

One section per menu entry. For each: what the reader gets, which snapshot fields feed it, when it counts as filled, and what to do when it is thin. Field names refer to `snapshot-schema.md`.

## Contents

1. At a glance (was Control room)
2. City
3. Flows
4. Code map (retired)
5. Routes
6. Events
7. Modules
8. Packages
9. Search, drawers and progress
10. The review score

---

## 0. Dashboard (was Start here)

The landing view, built as a tour: one slide at a time, moved through with the arrow buttons, the left and right keys, or its sections: Intro, The big picture, From the scan and Getting started. The sections are nested under Dashboard in the menu (`#navsub`), and show as tabs on the page only when the menu is folded to icons or the screen is narrow. A counter opens the list of all slides. The first slide carries the written overview, the headline numbers, up to four rules that are not fully met (from `reqs[].rules[].is`), and a card per section listing its steps. Each diagram is a slide with its heading and notes beside the picture on a wide screen and around it on a narrow one. The remaining slides are the first steps: the vocabulary, the walk-throughs to follow first, the run commands, the requirements, the files to open first, the team's conventions, environments and people, and where to go next. `#start/<slide id>` opens a slide directly; `#dashboard` opens the first one.

Reads `overview` (from `overview.json`) for the text, authored diagrams and first steps. Three diagrams are computed in the page: the largest folders (`modules.nodes[].p`), imports between kinds of code (`modules.edges`, layer rules for the dashed red arrows) and languages and most-imported packages (`scan.languages`, `nodes[].ext`). Terms come from `overview.terms` and every requirement's `terms`. A diagram with `layers` is drawn as a horizontal technology stack with bars for imported packages; the computed technology diagram uses the same form. Tabs, headline numbers and each first step carry line icons; run commands have a copy button. Diagram boxes with `go` navigate inside the page. Filled when the overview, at least two authored diagrams, run steps, first reads and some vocabulary are present; without `overview.json` the computed diagrams and a generic list still show. See `overview.md`.

## 1. At a glance ("Codebase at a glance", was Control room)

This replaced the Control room and the Code map. The address is still `#control`. One toolbar: **Group** (Feature, Folder, Kind, Flat), **View** (Layers, Mind map, Branch tree, Load map, Table), a file search, a **Filter** menu holding the signal filters with counts (routes with no check, import cycles, layer breaks, most depended on, largest, no Called by note), and a **More** menu (charts, copy top 20, open the city). The path of the current level is a plain breadcrumb.

**The mind map, grouped by feature, is the default view.** A view the reader picked earlier in the same browser still wins. Layers is one click away:

- At a large level (the top, or more than 150 files with sub-groups) it shows one tile per feature, folder or kind: files, lines, a bar of its layers, screens, API routes, tables and review load, highest load first.
- At a readable level every file is a chip, stacked in request order. The lanes are Screens, Screen data, Web helpers, Entry points, API routes, Views, Rules and shapes, Logic, Background work, Outside services, Data. A kind the profile invented gets a lane of its own, placed by its position in `cfg.kinds`. To set the lanes yourself, put `{"cfg": {"lanes": [["Name", "hint", ["kind", ...]], ...]}}` in `extra.json`; do this when the default order does not match how a request moves through this codebase.
- Selecting a chip draws lines to what it imports and what imports it, and opens a bar with the one-sentence description, counts, review reasons and actions.
- Empty files and `boilerplate` files are left out of the lanes; the Table view lists every file.
- At a single file, Layers hands over to the Mind map.

Names and descriptions used across the page:

- **One name per file.** A bare name such as `models.py` is rarely unique, so a file is shown by the shortest tail of its path that no other file shares. A SvelteKit route file is shown by URL and role (`/tickets/[id] · page data`).
- **One sentence per file.** Computed from the snapshot: routes declared, models defined, counts and names of functions and classes. A written note `s` is shown beside it only when it is a complete sentence (capital, full stop, five words or more, no backticks). Write notes as complete sentences or they are not shown here.
- **Nothing opens on hover.** The function sidebar opens on click.

The parts below are the fold-out panels that remain.

The landing view. A row of signal tiles, the review queue, and four fold-out panels (charts, snapshot health, how the score is worked out, this snapshot).

| Part | Reads | Notes |
|---|---|---|
| Signal tiles | routes (`cedar`), import cycles and layer breaks from `modules.edges` and `nodes[].g`, dependents (`nodes[].d` or computed), `nodes[].loc`, `code[].cb` | Selecting a tile filters the queue. |
| Review queue | everything above, per file | Four renderings of the same drill-down: mind map, branch tree, load map, table. |
| Group by feature | `nodes[].sl` | The default grouping. Poor slices make the first screen poor. |
| Group by folder / kind | `nodes[].p`, `nodes[].g`, `nodes[].a` | |
| "Start with" column | `code` | First exported function with no Called by note, else the first export. |
| File level of the queue | `code[].s`, `.cb`, `.bc` | The table of exports with their notes. |
| Charts | `loc`, dependents, `a` | Scatter of size against dependents; bars by area. |
| Snapshot health | `routes.list[].how`, flow evidence `st` | "Are the walk-throughs still true to the code?" counts verified, relocated, located, unverified. |
| Compare | a second snapshot loaded by the reader | Needs nothing at build time. Shows files added, removed, changed, new routes, new exports, new layer breaks; adds a "changed" signal worth up to 20 points. |

Filled when: slices are meaningful (under half the files unsliced), kinds are meaningful (under 30% `other`), exports have Called by notes on at least half of the functions, and the highest-ranked files have summaries and business cases.

Thin? Fix kinds and slices in the profile first (they regroup everything), then write notes for the files at the top of `worklist.md`.

## 2. City

Every file is a block; districts are folders. Ground area is lines. Height and colour are chosen by the reader: dependents, lines, exports, routes, review score; colour by kind of code (the default), score, missing Called by notes, reviewed, change since baseline.

| Part | Reads |
|---|---|
| Layout | `nodes[].p`, `.loc` |
| Height and colour | dependents, `code` counts, `routes.list[].file`, score, `nodes[].g` |
| "Trace a flow through the city" | `flows[].steps[].ev[].p` — only evidence whose file is a node lights a block |
| Inside a building (double-click) | `code` of that file: floors are exports in line order, a floor is as thick as the gap to the next export; blue floors are functions with a Called by note, orange ones without; doors are routes; neighbours are importers and imports |
| Building card (select a block) | Sections that open and close: functions and classes (`code`, with `s`), routes declared here, events it names, packages it imports (`nodes[].ext`), then tables, settings and tests from `facts.files`. Hovering a function opens its sidebar. |
| Colour "has a test or not", "database tables it touches" | `facts.files[].tests`, `facts.files[].t`; offered only when `facts.has.tests` / `.tables` is true. Red in the tables colour means the file touches a table outside its own schema (`facts.ownSchema`). |
| "Callers its note names" | `code[].cb` is searched for the base names of files that import this file. Derived Called by notes are written as `path/file.ext fn()` precisely so this lights up. |

Filled when the import graph and exports are. Walk-through evidence should cite files inside the scanned scope where possible, otherwise the trace says "outside the city".

## 3. Flows

A list of walk-throughs grouped into parts, a sequence diagram per flow, a step card with the code behind each arrow, play/pause, and a quiz ("who receives this message?").

Under each step card the page types out the code behind the first citation (`src`), with the cited line marked; names in the evidence list open the function sidebar when clicked. **Trace to the end** plays every remaining step, moving on when the typing has finished, and stops when the reader does anything else. Typing is skipped for readers who ask for reduced motion.

Reads `flows`, and `src` for the code. Each step needs lane indexes `f` and `t`, a short label `l`, a note `n`, and evidence `ev` with file, line, symbol and status. `r: 1` marks a response (dashed arrow). The quiz is generated from the same steps: it asks for the receiving lane, so lanes must be distinct actors and labels must not give the answer away by naming the receiver.

Filled when there are at least five flows, grouped into two to four parts, with no evidence unverified and most verified. This section is entirely authored: see `flows.md`.

## 3b. Requirements

A list of business requirements grouped by area, each with a bar of its rules by verdict (met, partly met, code differs, not found in code). Opening one shows the need, how it works, the product vocabulary, buttons to the linked walk-throughs, and every rule with its verdict, note and the cited code typed out. A side panel lists the files that carry the requirement, the tables those files touch and the tests that import them.

Reads `reqs` (from `requirements.json`), `src` for the code, `facts.files` for tables and tests, and `flows` for the links. Entirely authored: see `requirements.md`. Filled with at least three requirements of two or more rules each and no reference unverified. With none, the view explains what a requirement is.

## 4. Code map (retired)

There is no Code map view. `#map`, `#map/<folder>`, `#map/<file>` and `#map/~<feature>` still work as addresses: they open At a glance at that folder, file or feature, so `go` links in older overviews keep working. Use `#control` in new ones.

## 5. Routes ("Routes and permissions")

One square per route, grouped by owner, API area or route file, coloured by permission check, method or the second check. A group opens into a tree of path segments. A table view with filters. A drawer per route showing "the way in": client, second check, mount point, permission check, handler.

| Part | Reads |
|---|---|
| Squares, table | `routes.list[]`: `m`, `path`, `file`, `line` |
| Permission check | `cedar` (the value shown), `how` (`route`, `expression`, `file`, `unresolved`), `expr`, `enf`, `res`. The column and tile wording comes from `cfg.guard.name`. |
| Owner | `owner`; wording from `cfg.owner` |
| Second check | `px` (1 or 0); wording from `cfg.proxy`. If `cfg.proxy` is null the column, tile and colour mode are hidden. |
| Mounted at | `routes.mounts[]` |
| "Router files never mounted" | `routes.unmounted[]` |
| API area | derived from `path` (first segment after `api` and version prefixes) |

The field is called `cedar` for historical reasons; it holds whatever identifies the check: an action name, a permission, a guard function, a policy expression. `enf` marks the stricter variant (the check names a specific permission, role, scope or policy, or the repository's own "enforced" flag via `guard.enforced` in the profile).

What the second check means depends on what the scanner found, in this order: a dev-server proxy table (is the route forwarded?), an OpenAPI/Swagger file (is it documented?), the test suite (does any test file contain the path?). Its wording is in `cfg.proxy`.

Filled when routes exist, a meaningful share has a recognised check, and owners are present. "No check found" is a legitimate result for genuinely open routes, but if nearly every route lacks one, the house pattern has not been recognised: add `guard.patterns`.

## 6. Events

An animated bus: emitters (event types grouped into families by the text before the first `.`, `:` or `/`, or by `fam`) on the left, the bus in the middle, listeners on the right. A list view with a detail pane. Two tables: subscriptions and consumers.

| Part | Reads |
|---|---|
| Event types | `events.types[]`: `type`, `label`, `desc`, `src` (colours the emitter), `p`/`line` (definition site), `expr`, `refs[]` |
| Publish calls | `refs[]` whose `tags` include `cfg.events.publishTag` (default `publishes`) |
| Subscriptions | `events.subscriptions[]`: one per function that registers listeners. `enabled` is `"true"`, `"false"` or an expression; `onboarding` (1/0) means wired automatically (at start-up, or for every new tenant, as the codebase defines it) |
| Consumers | `events.consumers[]`: one per module that handles events |
| Tiles | types with no listener, types whose only subscription starts off, types with no publish call found |
| Link to a walk-through | a flow whose id is `cfg.events.flow` (the build sets it to a flow called `eventflow`, or the first whose id contains `event`) |

Filled when the types are real domain events, each has a description, and publishers and listeners are connected. "No publish call found" is honest when events are published through a helper with a computed name; say so in the event's description.

## 7. Modules

Explore one module (importers left, imports right), a matrix of imports between kinds with layer breaks outlined, shortest import path between two files, most imported, imports the most.

Reads `modules.nodes`, `modules.edges`, `cfg.kinds` (row and column order), `cfg.layerRules`.

Filled when most files are connected. If under about 60% are, imports are not resolving: look for path aliases the scanner could not read, generated code, or a language with weak resolution (`scanner.md`).

## 8. Packages

A graph: each package is a circle, each importing file a dot around it; files importing several packages sit between them. A table, filters for third-party and standard library, "used by one file", "across kinds of code", and "new" when comparing.

Reads `nodes[].ext`, `cfg.pkg` (which names are standard library, registry names and links), `modules.eco` when the repository mixes ecosystems.

Filled when the scanner recognised external imports. Names that are not packages (false hits) go in `cfg.pkg.notPkg`; they are then listed separately.

## 9. Search, drawers and progress

- Search (Ctrl/Cmd K) covers flows, flow steps, views, routes, events, files, packages and exports. No extra data.
- The file drawer gathers everything known about one file: why it ranks, flow steps citing it, mounts, routes, exports with notes, event types it names, and "Data, settings and tests" from `facts`.
- In the mind map under At a glance, a file's bubbles are its functions; clicking one opens the function sidebar.
- The city draws nothing inside its frame. Selecting a building, a floor or a trace step opens the page sidebar with the same details; a function opens on click there, with a button back to the building. Package names in that panel are text, so a click never leaves the city. "City summary" opens the whole-city or district figures.
- Themes. SourcePermit flat is the default. The new themes, SourcePermit flat, Blueprint (`blueprintlab`) and Leadora, each come in light and dark; with one of them on, the sidebar footer shows three theme dots and a light/dark switch. The Theme button in the top bar (shown with the older themes) also offers Mint Studio, Graphite, Blueprint, Signal, Classic and System. Each sets colours, fonts, corner radius, the diagram stage background, how diagram boxes are drawn (fill, outline, shadow) and the code block colours. The choice is kept in the reader's browser. `?theme=<name>` in the address opens a page in that theme, and `{"cfg": {"theme": "graphite"}}` in `extra.json` sets the theme a page starts in for readers who have not chosen.
- Type scale. Every theme uses the same font sizes, set once as `--fs-*` tokens in `:root`: label 10px, small 11px, body 13px, brand 15px, title 16px, number 18px, page 22px. A theme sets its font family, never a size. Sizes by component are in the `pf-type` block at the end of the template.
- The City summary button opens the sidebar with headline tiles, a bar of the kinds of code with their share, what stands out (highest score, most depended on, largest, routes with no check, cycles, missing notes) and districts by review load. A district shows the same for its folder.
- The function sidebar shows what it does, the business reason, who calls it as a small graph (caller files on the left, each opening that file; needs `code[].cl`), and the code with line numbers, Copy, Replay and Show more.
- The function sidebar opens when a function name is clicked, anywhere on the page: what it does, business case, Called by, its code typed out from `src`, and the walk-through steps that cite it. Opened from a step, it also shows that step's note and the enclosing function.
- The table sidebar (click a table name) lists every file that reads or writes it. The route drawer shows the route's own lines.
- Opening the page with `?debug` exposes `window.__rp` (the data and a few open/select functions) for `scripts/check_page.py`.
- "Mark reviewed" and walk-through progress are stored in the reader's browser, keyed by `cfg.storageKey` (default: derived from the repository URL) and the commit.
- Links to the code host come from `meta.web`, `meta.sha` and `cfg.host`. Without a remote they are hidden, unless `cfg.host.blob` is set. When there is no commit the footer says the id is a hash of the files.

## 10. The review score

Worked out in the page, per file, as a plain sum. `scripts/rp_common.py` repeats the calculation so the worklist uses the same order.

| Signal | Points | Counted from |
|---|---|---|
| Routes with no check found | 6 each, up to 30 | routes in the file with `cedar` empty |
| Static import cycle | 10 | strongly connected components of static edges (dynamic imports are left out) |
| Imports that break layering | 6 each, up to 18 | edges whose kinds match a rule in `cfg.layerRules` |
| Files that depend on it | up to 20 | transitive importers, in proportion to the largest |
| Size | up to 15 | lines, reaching 15 at the 99th percentile |
| Exported functions with no Called by note | 1 each, up to 12 | `code` entries with `k: "f"` and empty `cb` |
| Change since the baseline | up to 20 | only while comparing |

Consequences worth knowing while enriching:

- Writing a Called by note lowers a file's score. Only write one when it is true.
- Kinds decide layering breaks. A wrong kind rule can flag hundreds of imports; check the "Layering signal" line of the report after every profile change.
- Nothing in the score says whether code is correct or tested. The page says this; do not let the hand-off imply otherwise.

## Services: what the code talks to

The Services view lists the storage, databases, queues, email, sign-in, secrets, AI, payment, search and monitoring services the code reaches. It is computed by `scripts/rp_services.py` during the build and needs `--repo`; nothing has to be authored.

- Tiles count services by kind. The map puts the parts of the code on the left and the services on the right. An orange line means at least one file there writes or sends; a teal line means the files only read. Line width follows the number of files.
- A service with a dashed border is declared in infrastructure files (CDK, Terraform, CloudFormation or SAM) and is not called from scanned code.
- Selecting a service opens the operations seen (for example `PutObject`, presigned links), each file that calls it, how many other files reach it through that file, the resources declared for it with file and line, the names of settings that point at it, and the walk-throughs that pass through those files. Setting values are never read or shown.
- `#services/<id>` opens a service directly. The Dashboard gains a computed slide, "What the code talks to", whose boxes link there.
- The detection is pattern-based. It reports where the code names a service, not what is deployed. Say so if the user asks whether the list is complete.

## Source documents

When `requirements.json` or `overview.json` list `sources` that are `.md`, `.mdx`, `.rst` or `.txt` files in the repository, the build embeds their text as `docs` (needs `--repo`; skipped with `--no-source`; 200 KB a document, 900 KB in all). Each requirement shows a "Written from" row of document chips, or "Written from the code alone". A shelf under the requirements has one tile per document. A chip or tile opens a reader with the document as written and as line-numbered raw text. Always fill `sources` with the real paths you read: that is what makes this view appear.

## City layout and file panel

- A screen's page file and its server data file share one lot and link to each other. Empty files take no ground. A folder is split into sub-folders while it has more than 70 files and at least 60% of them sit in sub-folders, so a large front end is not one district.
- District and region labels are hidden where they would overlap. Search lists matches by unique name and path.
- The toolbar's Height, Colour, Show and Trace choices are menu buttons.
- The file panel, from any view: unique name and kind, the one-sentence description, a strip of numbers, one row of actions, then foldable sections (Inside, Wired to, Routes, Walk-through steps, Events, Data settings and tests, Business rules, Review).

## Kinds: app logic and boilerplate

After the scanner's kind rules (`kinds.rules` in `profile.json`) have run, the build renames Python files still of kind `other`: `__init__.py`, `apps.py`, `admin.py`, `conftest.py`, `setup.py`, `manage.py`, `wsgi.py`, `asgi.py`, `swagger_params.py` and empty files become `boilerplate`, the rest `app logic`. Rules in the profile always win because they run first. Set `"kinds": {"splitOther": false}` in `profile.json` to keep `other`.

## Full screen and box sizes

- Every Dashboard diagram, the mind map, branch tree and load map, and the walk-through diagram carry a **Full screen** button. It uses the browser's full screen and falls back to an overlay inside a frame. Escape or the button closes it.
- The zoom and full-screen bar floats inside the diagram, 10px from the top right and clear of any scrollbar. If something is drawn there, the diagram starts lower. The handle moves the bar (drag, arrow keys; double-click or Home resets) and each diagram keeps its own place in local storage. New stages get all of it from `<div class="zwrap">` holding the stage and then `fsBtn()`.
- Anything that scrolls gets the inset pill scrollbar. Panels and diagram stages use the large one; add a new panel to the selector list beside "Scrollbars:" in the template.
- Diagram boxes size themselves: a box is as wide as its longest word needs (188 to 264 px) and as tall as its wrapped text. Long names break after `/`, `_`, `-` and `.`. Keep box titles short anyway; three lines is the limit.
