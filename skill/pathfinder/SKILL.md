---
name: pathfinder
description: Build a Pathfinder for any codebase, a single self-contained interactive HTML page that helps someone understand and review code they did not write. It has a Dashboard view with architecture block diagrams and first steps for newcomers, an at-a-glance view that lays the code out by layer and ranks files for review, a 3D code city, step-by-step flow walk-throughs that type out the code behind each step, business requirements traced rule by rule to the code, a route and permission map, events, and the import and package graphs. Use it whenever the user asks for a Pathfinder, a review plane or ReviewPlane (its earlier name), a codebase map, tour, explorer or code city, an architecture overview or onboarding guide for a repository, a code review control room, "where should I look first" triage, a request-flow walk-through, a check of whether business requirements are implemented, or wants to refresh an existing one after new commits, even when they only say "scan this repo and show me how it fits together".
---

# Pathfinder

A Pathfinder page is one HTML file that lets a reviewer answer three questions about a codebase they do not know: where to look first, how the main paths work, and what a given file, route or event is wired to. The page is a fixed template (`assets/pathfinder.template.html`); everything it shows comes from one JSON snapshot embedded in it. Your job is to produce a snapshot good enough that no view is empty or misleading.

Two kinds of knowledge go into the snapshot:

- **Scanned.** `scripts/scan_repo.py` reads the repository and works out the import graph, packages, kinds of code, feature slices, exports with their doc comments and callers, HTTP routes with their permission checks, and events with publishers and subscribers. At build time `scripts/rp_facts.py` adds the source lines behind every function, route and walk-through citation, and per file the database tables it touches, the settings it reads and the tests that import it.
- **Authored by you.** Things no scanner can know: what the product is supposed to do and whether the code does it (the business requirements), how a request actually travels (the walk-throughs), why an export exists (its business case), which heuristics were wrong for this repository (the profile), and what each event means.

`scripts/build_page.py` merges both, checks them, writes the page and prints a coverage report. With `--repo` it also works out the Services view (storage, databases, queues, email, sign-in and other outside services, from imports, client calls and infrastructure files; see `references/features.md`) and prints what it found. Read that line: when it names a service the walk-throughs never mention, such as file storage, consider a walk-through or an overview diagram that covers it. The report is the contract: keep working until each line reads `[ok]`, or you can say why it cannot (a library has no routes; a repository has no event bus).

## The knowledge folder

Everything lives in one folder, by default `<repo>/.pathfinder/` (a `.reviewplane/` folder from the skill's earlier name is picked up and used as it is). Use `--out` / `--dir` to put it elsewhere when the checkout is read-only or the user does not want files added to the repository.

| File | Written by | What it is |
|---|---|---|
| `profile.json` | you | Rules for the scanner: scope, kinds, slices, layer rules, guard patterns, owners, event patterns, wording. `references/profile.md` |
| `scan.json` | `scan_repo.py` | The scanned sections. Regenerated on every scan; never edit it. |
| `notes.json` | you | Summary, Called by and Business case for exports. |
| `flows.json` | you | The walk-throughs. `references/flows.md` |
| `overview.json` | you | The Dashboard view: what the system is, block diagrams, how to run it, what to read first, conventions. `references/overview.md` |
| `requirements.json` | you | Business requirements, the rules each implies, and the code behind every rule with a verdict. `references/requirements.md` |
| `extra.json` | you | Hand corrections: event descriptions, routes or events the scanner missed, per-file fixes. |
| `notes.d/*.json` | you (optional) | Note batches, one file per sitting or per helper; `merge_notes.py` joins them into `notes.json`. |
| `tools/` | you (optional) | Small project scripts that derive `extra.json` from this repository's own conventions. See step 3. |
| `worklist.md`, `notes.todo.json` | `build_page.py` | What to read and write next, most valuable first. |
| `snapshot.json`, `pathfinder.html` | `build_page.py` | The complete snapshot and the page. |

The authored files are small and worth committing; the generated ones can be ignored by git.

## Workflow

### 1. Scope the scan

Find the repository root and decide what belongs on the page. Tests, generated code, migrations, docs, examples and build tooling are left out automatically. Check what that removed: a mock adapter the app really runs on, or an infrastructure entry file under `bin/`, is product code. Name such files in the profile's `keep` globs and rescan.

The input does not have to be a git checkout. An unpacked archive works: the snapshot id is then a hash of the files, the page says so, and file links need `cfg.host.blob` in the profile (see `references/profile.md`) to point at the code host. A page stays responsive up to roughly 8,000 files; the scanner stops above `--max-files` (default 6,000) and prints the largest folders so you can choose.

For a monorepo, prefer one page per deployable (for example the API server) over one page for everything: the walk-throughs and layer rules only make sense within one system. If the user has not said which part they care about and the repository is over the limit, ask; otherwise pick the main application and say so.

### 2. Scan

```bash
python3 scripts/scan_repo.py --repo <repo> [--out <dir>] [--include <folder-or-glob> ...] [--name "Display name"]
```

It prints the coverage report in brief. `scan.json` is large: do not read it into context. Ask it questions instead:

```bash
python3 scripts/query.py --dir <dir> summary          # the full coverage report
python3 scripts/query.py --dir <dir> top 30           # highest review scores, with reasons
python3 scripts/query.py --dir <dir> file <path>      # imports, importers, routes, events, exports of one file
python3 scripts/query.py --dir <dir> kind | slice | area     # how the files were grouped
python3 scripts/query.py --dir <dir> routes --no-guard
python3 scripts/query.py --dir <dir> events
python3 scripts/query.py --dir <dir> reqs             # after a build: every business rule with its verdict and citation status
python3 scripts/query.py --dir <dir> layers           # each import that breaks a layer rule, with both kinds
python3 scripts/query.py --dir <dir> todo             # notes still missing in the highest-ranked files
python3 scripts/query.py --dir <dir> tables [text]    # after a build: tables and the files that read or write them
```

### 3. Correct the scan with a profile

The scanner guesses from names. Before writing any notes, check the guesses that everything else builds on, and fix them in `profile.json`, then rescan. Rescanning is cheap; notes written against a wrong structure are not.

Check, in this order:

1. **Kinds of code** (`query.py kind`). These drive the colours, the import matrix and the layering signal. If more than about 30% is `other`, or the names do not match how the team talks about its layers, add `kinds.rules`. Read the repository's architecture notes, lint rules for imports (eslint `no-restricted-paths`, dependency-cruiser, ArchUnit, import-linter) and folder READMEs first: they tell you the real layers and the real `layerRules`.
2. **Feature slices** (`query.py slice`). The default view of the review queue groups by slice. Slices should be product areas a reviewer would recognise. Add `slices` rules where the inference produced technical names or left most files unsliced.
3. **Routes and their checks** (`query.py routes --no-guard`). Open two or three routes reported without a check and see how this codebase really guards them. If there is a house pattern (a middleware, a decorator, a policy call), add it to `guard.patterns` and give the check its local name with `guard.name`. If no routes were found in a codebase that serves HTTP, add `routes.patterns` or list them in `extra.json`.
4. **Events** (`query.py events`). Strike names that are not domain events (`events.ignore`); add `events.publish` / `events.subscribe` patterns for the bus this codebase uses if types or publishers are missing.
5. **Owners.** If routes have real owners (CODEOWNERS, a service catalogue, an OpenAPI grouping file), encode them in `owners.rules`.
6. **Layer breaks** (`query.py layers`). Read each one. A break caused by a file with the wrong kind (an app's container counted as application code, say) is a profile fix, not a finding.
7. **Data** (`facts` in the profile). If the schema is not in a usual migrations folder, set `facts.tablesFrom`. If each module is meant to stay inside its own schema or table prefix, set `facts.ownSchema`; the city then colours files that reach into another module's tables.

Some codebases declare routes as rows in a table (`{method, path, roles, handler}`) or through a local helper, with one function enforcing the rule. Patterns in the profile find the routes but cannot read the rule from each row, and cannot tell a stub handler, a route shadowed by a later one with the same method and path, or a dev-only table from a live route. Do not hand-write hundreds of patches: write a short script in `<dir>/tools/` that reads the tables and emits `routePatches` (and events, if there is a catalogue file) into `extra.json`, and rerun it before each build. `references/profile.md` has the recipe.

`references/profile.md` has every key with examples and a recipe for each of these. `references/scanner.md` says what is recognised per language and framework and where the scanner is weak.

### 4. Build once, then follow the worklist

```bash
python3 scripts/build_page.py --dir <dir> --repo <repo>
```

This writes the page even when things are missing, prints the full coverage report with a numbered to-do list, and writes `worklist.md`. Work through the worklist and rebuild as often as you like.

**Notes** (`notes.json`). For each export listed in `worklist.md`, read the cited lines and write:

```json
{
  "src/services/token.service.js#generateAuthTokens": {
    "s": "Signs an access token and a refresh token for a user and stores the refresh token.",
    "bc": "Sign-in and refresh must hand out a short-lived access token and a revocable refresh token together."
  }
}
```

- `s` is what it does, one sentence, present tense.
- `bc` is why the product needs it: the rule, risk, promise or user need it serves. If you can only restate the code, you have not found the business case yet; read the callers or leave it empty. An empty note is honest; an invented one misleads a reviewer.
- `cb` only where the scanner found no caller and you can see the real one (a framework hook, a job runner, a route table, reflection).
- Keys are `path#exportName`; add `@line` when a file exports the same name twice. `notes.todo.json` is a ready skeleton. Unmatched keys are reported by the build.
- Target: in the highest-ranked files, summaries on 80% of exported functions and classes and a business case on 60%. Beyond those files, the scanned doc comments are enough. `query.py todo` shows the gap per file.
- Notes now sit next to the code: selecting a function on the page shows `s`, `bc`, `cb` and the function's first lines together. A note that the code beside it contradicts is worse than none, so check any claim you did not read ("audited", "idempotent", "in one transaction") before writing it.
- For a long session or parallel helpers, write batches to `<dir>/notes.d/NN-topic.json` and run `python3 scripts/merge_notes.py --dir <dir>`; it reports invalid JSON, duplicate keys and over-long notes.

**Wording.** Before writing any title, step, rule or note, read `references/writing.md`. Titles are plain labels in the team's own words: no counted slogans ("Three clients, one API"), no "not X but Y", no inflated adjectives, no em dashes. The build prints a wording check after the coverage report; read each line it flags and rewrite the ones that are doing no work.

**Walk-throughs** (`flows.json`). Write at least five; eight to twelve cover a large system well. `worklist.md` proposes candidates with starting files. Each flow follows one real request, job or event through the code as a sequence diagram, and every arrow cites the code behind it. The page types out the lines around the first citation of each step (four before, nine after) and **Trace to the end** plays the whole flow, so cite the line where the thing happens, not the top of the file. Read `references/flows.md` before writing the first one: the format is strict, and the build checks every citation against the working tree and marks it verified, relocated, located by search, or not found.

**Overview and diagrams** (`overview.json`). The Dashboard is the first thing anyone sees, so write it for a person on their first day: what the system is in the product's own words, then four to six block diagrams (system context, the core idea, inside the main application, who may call what, technology and hosting, and any trap that would cost a newcomer a week), then how to run it, which three walk-throughs and which files to open first, the team's conventions and the environments. Diagrams are nodes on a grid with typed shapes and labelled arrows, so no pixel positions are needed, and every box can link into the page. Three more diagrams are computed from the scan and need nothing from you. Read `references/overview.md` before writing; write this last, when the walk-throughs and requirements it links to exist.

**Business requirements** (`requirements.json`). Write three to eight. This is how the page shows that you understood what the system is for, not only how it is wired, and it is what a product owner or auditor opens first. Start from what the business said, not from the code: `worklist.md` lists the product documents, decision records and glossaries found in the repository, and anything the user named ("twin predictions", "billing") is the first requirement. State each one as an outcome, list the checkable rules it implies in the documents' own terms, find the line that enforces each rule, and give a verdict: `met`, `partial`, `differs` or `open`. Look for an older or alternative path before writing `met`; "the new path does this, the old path still does that" is the most useful thing this view finds. A rule the documents state and the code lacks stays in, marked `open`. Read `references/requirements.md` before writing the first one.

Write the requirements and the walk-throughs together: a requirement links the flows that show it, and the reading you do for one feeds the other.

**Event descriptions and other corrections** (`extra.json`). Give every event type a one-line description under `eventNotes`. Use the other sections of `extra.json` only for what the profile cannot express.

### 5. Finish

Rebuild and read the report. Before handing off:

- No walk-through or requirement reference is `unverified`, and most are `verified` (cited line holds the symbol). `python3 scripts/relocate.py --dir <dir>` writes back line numbers that only moved by a few lines; read anything it lists as `located` yourself.
- The wording check has nothing left that you have not read and either rewritten or decided to keep.
- The Dashboard reads well to someone new: open it and check each diagram is legible, each box you could link is linked, and the run steps are the repository's own.
- Every `partial`, `differs` and `open` rule has a note a reader can act on, and you have named them in your hand-off: they are the page's findings.
- No line is `[EMPTY]` unless the codebase truly has nothing there. The page shows an explanation in place of an empty view, but say so in your hand-off too.
- Run `python3 scripts/check_page.py <dir>/pathfinder.html --shots <folder>` when Playwright and a Chrome are available. It visits every view, opens a file, route and table drawer, selects a function, runs a walk-through step and the trace, selects a building in the city, and fails on any script error. Then look at a few of the screenshots: the template is tested; you are checking the data reads sensibly, for example that slice names and lane names look right. Without Playwright, open the page with a browser tool and do the same by hand.

### 6. Deliver

Give the user `pathfinder.html`. It is self-contained (the 3D library is inlined; only the two web fonts are fetched, with fallbacks), so it can be opened from disk, attached, or published as a page where the environment offers that. The page embeds the text of the documents the requirements and overview cite as sources, and source excerpts (about 14 lines per exported function, plus the lines around each citation and route), stored compressed so that every function on the page can show its code. For a private repository, send it as a file and say that it contains source; publish it only if the user asks. `build_page.py --no-source` (or `"facts": {"source": false}` in the profile) builds the page without any source lines: functions then show their notes and a link only. Mention `snapshot.json` too: loading an older snapshot with **Compare with an earlier snapshot** in the control room shows what was added, removed and changed.

Report in a few lines: what was scanned (scope, files, commit), the requirement rules that are not `met` and why, anything left thin or empty and why, and where the knowledge folder is.

## Refreshing after new commits

Keep the knowledge folder. Save the previous `snapshot.json` (the page's own "Download this snapshot" button gives the same file), rescan, rebuild. Notes re-attach by `path#name`; walk-through and requirement references are re-checked, so statuses that slipped from verified to relocated or located show exactly which walk-throughs and rules are going stale. Run `relocate.py`, then re-read every rule whose citation is now `located` or `unverified`: a rule that was `met` may no longer be. Fix those, add notes for newly high-ranked files from the fresh worklist, and tell the user to load the old snapshot with Compare.

## Working on a large repository without drowning

- Never print `scan.json` or `snapshot.json`. Use `query.py` and `worklist.md`; read source files in the cited line ranges only.
- Do the structural pass (step 3) completely before notes: every rescan re-ranks files.
- Write notes in batches of ten to fifteen files, saving `notes.json` after each batch, and rebuild every few batches to refresh the worklist. If parallel helpers are available and the user wants speed, each can take a slice of the worklist and write its own notes file to merge; walk-throughs are better written by one author who has read the main paths.
- For walk-throughs, start from `query.py file <entry point>` and `query.py path <a> <b>` to find the real chain, then read just those functions.

## What not to do

- Do not edit the template or the embedded data by hand; change the inputs and rebuild. If the user wants a different look or a new view, that is a change to `assets/pathfinder.template.html` and should be tested in a browser.
- Do not cite a line you have not read. The build will catch a wrong line, but not a wrong explanation.
- Do not present the review score as a quality measure. It is a triage order: a sum of visible signals (routes with no check found, import cycles, layering breaks, dependents, size, exported functions with no caller noted). The page says so; keep your hand-off consistent with it.

## Reference files

- `references/features.md` — every view of the page, the snapshot fields it reads, what "filled" means and how to fill it. Read when a view looks wrong or empty.
- `references/profile.md` — `profile.json`, `notes.json` and `extra.json` in full, with recipes. Read at step 3.
- `references/flows.md` — how to choose, write and verify walk-throughs. Read before writing `flows.json`.
- `references/writing.md` — how to word titles, steps, rules and notes so they read like a colleague wrote them. Read before authoring anything.
- `references/overview.md` — what a newcomer needs, which block diagrams to draw and how, and the rest of `overview.json`. Read before writing it.
- `references/requirements.md` — how to find business requirements, state their rules, cite the enforcing code and give a verdict. Read before writing `requirements.json`.
- `references/snapshot-schema.md` — the snapshot format field by field, including the `cfg` vocabulary block. Read when hand-writing routes or events, or when generating a snapshot some other way.
- `references/scanner.md` — languages and frameworks the scanner understands, its limits, and how to extend it.
- `examples/flask-sample/` — a small finished knowledge folder for a public repository (profile, flows, notes, extra) with the commands to build it. Read it when you want to see the authored files side by side, or need a sample page to show someone.
- `scripts/` — `scan_repo.py`, `build_page.py` (calls `rp_facts.py` and `rp_services.py`), `query.py`, `merge_notes.py`, `relocate.py`, `check_page.py`; `rp_common.py` holds the shared signals and coverage rules.
- `references/example-profile-express-cedar.json` — a complete profile for a Node/Express service with Cedar authorisation, a Vite front end and an event registry: the kind of codebase the page was first designed for.
