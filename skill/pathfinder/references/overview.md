# The Dashboard view (overview.json)

The Dashboard is the page's front door. A person who has never seen the codebase lands on it and should leave knowing what the system is, how its big pieces fit, what it is built with, how to run it, and what to read next. It holds block diagrams, a short written overview and a numbered list of first steps.

Three diagrams are computed from the scan and are always there: where the code lives, how the kinds of code depend on each other, and the technology the code imports. They are accurate but shallow: the scan cannot know which box is a user, which service is outside the system, or why it is built this way. `overview.json` adds what only an author can.

## Contents

- What a newcomer needs
- What to read before writing
- Format
- Diagrams: which to draw
- Diagrams: how to draw them
- First steps
- Common mistakes

## What a newcomer needs

In roughly this order. Each maps to a part of `overview.json`.

| They need | Where it goes |
|---|---|
| What is this, who uses it, what does it produce | `what` |
| The team's words | `terms` (terms from `requirements.json` are merged in) |
| The big pieces and who talks to whom | diagram: system context |
| How the core idea works | diagram: the main pipeline, with boxes linked to walk-throughs |
| What is inside the main application | diagram: components |
| Who is allowed to call what | diagram: trust boundaries |
| What it is built with and where it runs | diagram: technology and hosting |
| Traps that cost a week | a diagram or `conventions` entry for each (for example "three paths compute this number differently") |
| How to run it and its tests | `run` |
| Which walk-throughs and files to open first | `first` |
| What the team expects of a change | `conventions` |
| Addresses of the environments | `envs` |
| Who to ask | `people`, only if the repository says |

## What to read before writing

READMEs, architecture documents (they often hold a diagram you can redraw), onboarding or glossary pages, contributor and agent guides (`CONTRIBUTING`, `AGENTS.md`: these state conventions and test commands), dependency files (`package.json`, `requirements.txt`, `go.mod`) for the stack, and deploy files (`Dockerfile`, `Procfile`, CI and cloud configuration) for hosting. `worklist.md` lists the documents it found.

Then check each claim against the code or the scan. A document that says "PostgreSQL" while the code imports a MySQL driver is a finding, and the diagram shows what the code does. Name your sources in `sources`.

## Format

```json
{
  "what": "Two to four sentences. What the system does for whom, in the product's own words, and what this page covers.",
  "sources": ["README.md", "docs/ARCHITECTURE.md"],
  "diagrams": [
    {
      "id": "context", "tab": "System context", "kick": "System context",
      "title": "Two apps, one API",
      "sub": "One or two sentences that say what the picture shows.",
      "body": [["ul", ["**Web app.** What it does.", "**API.** What it does."]], ["why", "The reason it is split this way."]],
      "cap": "How to read the picture: what dashed boxes mean, what a click does.",
      "n": [
        {"id": "user", "c": 0, "r": 0, "t": "Researcher", "s": "asks questions", "hue": "v", "kind": "actor"},
        {"id": "g", "c": 0, "r": 1, "w": 2, "h": 1, "t": "Our system", "hue": "b", "kind": "group"},
        {"id": "web", "c": 0, "r": 1, "t": "Web app", "s": "React", "hue": "b", "go": "#control"},
        {"id": "api", "c": 1, "r": 1, "t": "API", "s": "Flask", "hue": "b", "go": "services/api/app.py"},
        {"id": "db", "c": 1, "r": 2.2, "t": "Postgres", "hue": "a", "kind": "cyl"},
        {"id": "llm", "c": 2, "r": 1, "t": "Model provider", "hue": "o", "kind": "ext"}
      ],
      "e": [["user", "web", "", "v"], ["web", "api", "HTTPS", "b"], ["api", "db", "", "a"], ["api", "llm", "predict", "o", {"dash": 1}]]
    }
  ],
  "run": [{"t": "API", "note": "needs a database tunnel", "steps": ["cd services/api", "pip install -r requirements.txt", "pytest"]}],
  "first": {"flows": ["signin", "checkout"], "files": [{"p": "services/api/app.py", "why": "entry point and blueprint list"}]},
  "terms": [["Tenant", "A customer organisation; every query is scoped to one."]],
  "conventions": ["Write a failing test first.", "Coverage gate is 95%."],
  "envs": [["Staging", "staging.example.com", "Deployed from main."]],
  "people": [["Billing", "See CODEOWNERS: payments team"]]
}
```

### Nodes (`n`)

Nodes sit on a grid, so you never write pixel positions and boxes cannot overlap unless two share a cell.

| Field | Meaning |
|---|---|
| `id` | Unique within the diagram. Edges refer to it. |
| `c`, `r` | Column and row, from 0. Fractions are allowed (`1.5`, `2.2`) to centre a box between columns or add air between rows. Keep within five columns. |
| `w`, `h` | Optional span in columns and rows. A wide box under two narrow ones reads as "serves both". |
| `t`, `s` | Label and second line. Use `\n` to break a label. Two short lines each at most. |
| `hue` | `v` violet, `t` teal, `b` blue, `o` orange, `p` pink, `a` amber, `g` green, `s` slate. One hue per subsystem or per kind of thing, the same across diagrams. |
| `kind` | `box` (default), `pill`, `actor` (a person or outside caller), `cyl` (a data store), `ext` (an outside service, dashed), `group` (a labelled frame behind the nodes that share its cells). |
| `go` | Optional. Where a click leads: a page address (`#flow-signin`, `#reqs/billing`, `#control`, `#routes`, `#packages/flask`) or a scanned file path, which opens that file. Link every box you can: it turns the picture into a way in. |

A `group` uses `c`, `r`, `w`, `h` for the cells it frames; give its nodes the same cells.

### Edges (`e`)

`[from, to, label, hue, options]`. Label and hue may be empty. Options: `{"dash": 1}` for optional, asynchronous or checked-only paths, `{"bi": 1}` for both directions, `{"sides": "br"}` to force the leaving and arriving side (`l r t b`) when the automatic choice crosses a box, `{"still": 1}` for no moving dot. A dot travels along each edge unless the reader prefers reduced motion.

### A technology stack (`layers`)

Give a diagram `layers` in place of `n` and `e` and it is drawn as horizontal bands, top of the stack first, which is how people expect to read a stack:

```json
{"id": "stack", "tab": "Technology and hosting", "kick": "Technology", "title": "The stack, top to bottom",
 "sub": "What each layer is built with.", "cap": "Where the names and counts come from.",
 "layers": [
   {"t": "In the browser", "s": "one React app", "hue": "v", "items": [{"t": "react", "v": 400, "s": "400 files", "go": "#packages/react"}, {"t": "Vite", "s": "build"}]},
   {"t": "Data", "hue": "a", "items": [{"t": "Postgres", "s": "primary store"}]},
   {"t": "Hosting", "hue": "s", "items": [{"t": "ECS Fargate", "s": "API and workers"}]}
 ]}
```

An item with a number `v` is drawn as a bar scaled within its layer; use the number of files that import the package (`query.py file` and the Packages view give it, or read `modules.ext` in the snapshot) and link it with `go: "#packages/<name>"`. An item without `v` is a chip: use it for what is configured but never imported, such as a database server, a build tool or a host. A layer with `"share": 1` draws its items as one bar split by share. Layers get an icon from their name (browser, API, data, models, testing, hosting); set `"icon"` to choose one.

Each diagram is one slide of the Dashboard tour, and `tab` is its short name in the tour's list. Every diagram also carries a line icon chosen from its id and title; set `"icon"` on a diagram to pick it: `context`, `pipeline`, `components`, `paths`, `access`, `stack`, `db`, `folder`, `graph`, `chip`, `server`, `cloud`, `screen`, `test`, `spark`, `users`, `map`.

## Diagrams: which to draw

Draw at least two; four to six covers most systems. In order of value:

1. **System context.** People and outside systems at the edge, your deployables in the middle, data stores and outside services below. If the page covers several codebases, frame each with a group.
2. **The core idea.** The one pipeline that makes this product what it is, left to right, each box linked to the walk-through step or requirement that explains it.
3. **Inside the main application.** Entry, feature modules, workers, stores. Names are the folder names so a reader can find them.
4. **Trust boundaries.** Who may call what and which check stands between them. Use the guards the Routes view found.
5. **Technology and hosting.** A stack (`layers`): browser, API, workers, data, outside services, testing, hosting. Bars for imported packages, chips for the rest. Say in `cap` which files you read this from.
6. **A trap.** Anything a newcomer will get wrong: two paths that compute the same thing differently, a legacy module still live, an environment that is not what its name says. One picture now saves a week.

One idea per diagram. Past about fourteen boxes, split it.

## Diagrams: how to draw them

- Put time or dependency in one direction: callers above or left, the things they call below or right. Stores at the bottom.
- Use the words the team uses, and folder names for code. A box called "Service layer" that matches no folder helps nobody find anything.
- `sub` says what the picture shows; `body` says what to notice; `why` gives the reason for the design, taken from a document or a comment, not invented; `cap` says how to read it.
- Dashed outline for what is outside the system; cylinder for what stores data.
- After building, look at each diagram in a browser (`check_page.py --shots` saves them). Fix crossings by moving a node half a column or forcing `sides`.

## First steps

- `run`: the commands a new person types, per runnable part, copied from the repository's own guides. Add a `note` for what they need first (a tunnel, credentials, a port). Do not invent a start command; if the guides only give test commands, give those.
- `first.flows`: three walk-throughs, the ones that explain the product's core. `first.files`: four to six files with a reason each: the entry point, the central engine file, the access check, the data model.
- `conventions`: what a reviewer here will insist on, from the contributor guides: test discipline, coverage gates, what must be mocked, naming and layout rules.
- `envs`: names and addresses from the repository's documents. Never include credentials.

## Common mistakes

- A context diagram that is a folder listing. Folders are the computed "Where the code lives" diagram; context is about who talks to whom.
- Drawing the architecture a document describes when the code has moved on. Check stores, frameworks and hosts against dependency files and imports.
- Boxes with no `go`. Unlinked diagrams are posters; linked ones are navigation.
- Run steps that were never in the repository. If you could not find how to start it, say so in `note`.
- Too many hues. A reader should learn "blue is the demo tower" once.
