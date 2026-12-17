# The files you write: profile.json, notes.json, extra.json

All three live in the knowledge folder. `profile.json` changes how the scanner reads the repository (rescan after editing it). `notes.json` and `extra.json` are merged at build time (rebuild only).

## Contents

- profile.json: every key
- Recipes: kinds, slices, layer rules, guards, routes, owners, events, second route check, wording
- notes.json
- extra.json

---

## profile.json

Every key is optional. Patterns called "glob" are shell-style, matched against the repository-relative path; `*` also crosses `/`, and a bare folder path matches everything under it. The first matching rule wins, so put specific rules first.

```jsonc
{
  "name": "Billing API",                      // display name (default: the repository name)
  "include": ["services/billing"],            // scope: folders or globs. Default: every source file
  "exclude": ["services/billing/legacy/**"],
  "keep": ["apps/*/src/infrastructure/mock/**", "infra/bin/**"],   // files the automatic exclusions (tests, mocks, docs, tooling, bin) would drop but that are product code
  "root": "services/billing",                 // folder stripped from displayed paths (default: the folder that holds 90% of the files)

  "kinds": {
    "order": ["entry", "routes", "middleware", "domain", "events", "jobs", "integrations", "data-access", "db", "other"],
    "rules": [["services/billing/src/ledger/**", "ledger engine"], ["**/*.repo.ts", "data-access"]]
  },
  "slices": [["services/billing/src/invoicing/**", "invoicing"], ["**/dunning*", "dunning"]],

  "layerRules": [
    {"to": "routes", "notFrom": ["routes", "entry"]},          // only these kinds may import a routes file
    {"from": "data-access", "to": ["routes", "middleware"]}    // these imports are breaks
  ],
  "layerText": "A file that is neither a route nor an entry point importing a route file, or a data-access file importing middleware.",
  "layerShort": "into routes or middleware",
  "layerNote": "A red outline marks imports that point back into `routes`, or from `data-access` into `middleware`.",

  "guard": {
    "name": "Cedar action",                                    // what this codebase calls its permission check
    "patterns": ["cedarAuth\\(\\s*([^,)]+)"],                  // regexes; group 1 is the action, permission or policy
    "body": false,                                             // true: also look inside the handler body
    "only": false,                                             // true: nothing but these patterns counts as a check
    "ignore": ["authLimiter"],                                 // identifiers that look like guards but are not
    "enforced": "requireEnforcedAllow\\s*:\\s*true",           // regex on the route call: marks the stricter variant
    "resource": "resourceType\\s*:\\s*['\"]([^'\"]+)",        // regex, group 1 = resource type shown in the drawer
    "enforcedText": "requireEnforcedAllow is on",
    "fileHow": "Set router-wide by `router.use(cedarAuth(...))`."
  },

  "routes": {
    "patterns": [{"regex": "defineRoute\\(\\s*'(GET|POST)'\\s*,\\s*'([^']+)'", "method": 1, "path": 2, "prefix": "/api", "files": "src/http/**"}]
  },

  "owners": {
    "name": "Owner service", "source": "openapi-route-groups.yaml",
    "rules": [["/api/invoices*", "Invoicing Service"], ["src/routes/admin/**", "Platform Operations"]]   // starts with "/": route path; otherwise: route file
  },

  "events": {
    "publish": ["publishEvent\\(\\s*\\{[^}]*?type:\\s*([\\w.'\"]+)"],     // last group: the event name or a constant that resolves to it
    "subscribe": ["registerConsumer\\(\\s*([\\w.'\"]+)"],
    "registry": "src/events/event-schema-registry.js",                    // a file whose object keys are event types with label/description/source
    "ignore": ["cache.hit"]
  },

  "facts": {
    "tablesFrom": ["db/migrations"],          // folder(s) or file(s) with CREATE TABLE statements (.sql, schema.prisma, schema.rb). Default: the usual places
    "ownSchema": "^services/modules/([^/]+)/",// regex on the file path; group 1 is the schema (or table-name prefix) the file should stay inside
    "source": true,                           // false: embed no source lines in the page (same as build_page.py --no-source)
    "sourceLines": 160000                     // budget for function excerpts, spent on the highest-ranked files first; the rest show notes and a link. Source is stored compressed, about 12 KB per thousand lines
  },

  "proxy": false,                             // false: no second route check at all
  "cfg": { }                                  // merged last into the snapshot's cfg block: any wording or setting in snapshot-schema.md
}
```

### Recipe: kinds of code

Run `query.py kind` and `query.py kind other`. The built-in kinds are `entry, routes, middleware, ui, domain, events, jobs, integrations, data-access, db, config, util, other`, guessed from folder names, file-name suffixes and a few framework markers. You may invent kinds (`"sync engine"`, `"domain lib"`); the page colours the seven largest and greys the rest. `kinds.order` sets the row order of the import matrix, top layer first.

Good rules mirror how the team draws its architecture. Look for an architecture document, an ADR folder, import lint rules or a README per top-level folder before guessing.

### Recipe: feature slices

Run `query.py slice`. A slice is a product area that cuts across layers: its routes, services, models and jobs together. The scanner takes the first folder that is not a layer name, then matches loose files by name stem. Fix with rules when:

- one slice swallowed everything (a container folder the scanner did not recognise as one),
- slices are technical (`helpers`, `v2`), or
- more than half the files are "not in a named slice".

### Recipe: layer rules

A rule either names the only kinds allowed to import a kind (`to` + `notFrom`) or names a forbidden pair (`from` + `to`). Each offending import adds 6 points to the importing file, up to 18. After changing rules, read the "Layering signal" line: a few dozen breaks is a finding; many hundreds usually means a rule or a kind is wrong. Always update `layerText`, `layerShort` and `layerNote` to say in words what your rules are, because the page explains the signal with them.

### Recipe: permission checks

1. `query.py routes --no-guard | head -40`, then open a few of those routes.
2. If the check is a middleware or decorator the scanner did not recognise, add a pattern. Group 1 should capture the thing a reviewer wants to see: the action, permission, role or policy name. A quoted string is shown as written; a constant such as `GRAPH_ACTIONS.read` is resolved to its value when the scanner can find it and shown as "via constant".
3. If the check is a call inside the handler (`authorize(user, "update", doc)`), set `"body": true`.
4. If authentication middleware is being reported as the check but the team means authorisation, set `"only": true` so only your patterns count.
5. Name it: `guard.name` appears in tiles, table headers and tooltips ("Routes with no Cedar action found").

Routes that are public on purpose should not be reported as missing a check if the code says so explicitly (`@Public()`, `[AllowAnonymous]`, `AllowAny`): the scanner records those markers as the check. Where the code does not say so, leave them flagged; that is the point of the view.

### Recipe: routes the scanner missed

Custom patterns (`routes.patterns`) cover house routers: a regex with groups for method and path, an optional prefix and file scope. For anything irregular (routes built from a table, a gateway config), write them into `extra.json` `routes` instead.

### Recipe: routes declared as table rows

When routes are objects in an array (`{ method: 'POST', path: '/v1/x', roles: ['staff'], handler }`) or go through a local helper (`route('GET', '/x', ...)`), give `routes.patterns` a regex per shape so the scanner finds them. The rule that guards each row cannot be read by a pattern. Write a script in `<dir>/tools/` instead, and run it before every build:

```python
# <dir>/tools/derive_extra.py  -  reads the route tables, writes routePatches into extra.json
import json, re, sys
repo, kd = sys.argv[1], sys.argv[2]
extra = json.load(open(f'{kd}/extra.json')) if __import__('os').path.exists(f'{kd}/extra.json') else {}
patches = []
for r in json.load(open(f'{kd}/scan.json'))['routes']['list']:
    row = open(f'{repo}/{r["file"]}', encoding='utf-8').read().split('\n')[r['line'] - 1]
    roles = re.search(r'roles:\s*\[([^\]]*)\]', row); stub = re.search(r'notImplemented\s*[,}]', row)
    patches.append({'match': {'file': r['file'], 'line': r['line'], 'm': r['m'], 'path': r['path']},
                    'set': {'cedar': roles.group(1).replace("'", '') if roles else 'public', 'how': 'route', 'px': 0 if stub else 1}})
extra['routePatches'] = patches            # keep hand-written sections such as eventNotes
json.dump(extra, open(f'{kd}/extra.json', 'w'), indent=1)
```

Things such a script usually has to handle: a roles list held in a constant (`roles,` shorthand), a row that spans several lines, a stub handler, two tables that declare the same method and path (the later mount shadows the earlier), and tables that only the dev host loads. Use `px` for "live in production" and describe it in `cfg.proxy`, so the Routes view can filter on it. Check the result with `query.py routes --no-guard`: it should list only routes that are really open.

### Recipe: tables, settings and tests

Nothing to write for the common case: the build finds `CREATE TABLE` statements under the usual migration folders, then looks for those names in every scanned file. Schema-qualified names (`billing.invoices`) are matched anywhere; bare names (`invoices`) only after an SQL keyword such as `FROM` or `INTO`, to avoid matching ordinary words. A match preceded by `INSERT INTO`, `UPDATE` or `DELETE FROM` counts as a write. Settings are `process.env.X`, `import.meta.env.X`, `os.environ[...]` and `os.getenv(...)`. A test "imports" a file when one of its relative imports (or, in Python, a dotted import) resolves to it; this is not coverage, and the page words it as "a test file imports it".

Set `tablesFrom` when the schema lives elsewhere. Set `ownSchema` when the architecture says a module owns its tables; `query.py tables` then marks reads and writes outside a file's own schema, and the city's "database tables it touches" colour shows them. An ORM that never names the table in code (models only) will show few or no tables: say so in the hand-off.

### Recipe: no git, or a private code host

A scan of an unpacked archive has no commit and no remote. Set `cfg.host.blob` to `https://<host>/<org>/<repo>/blob/HEAD/{path}` and `cfg.branch` to a plain description ("uploaded archive") so file links work and the page footer is truthful.

### Recipe: owners

Order of precedence: `owners.rules`, then a CODEOWNERS file, then the feature slice or name of the route file. If the repository has a service catalogue, an OpenAPI grouping or tags, read it and write rules from it, and set `source` to that file's name so the page can say where owners come from.

### Recipe: events

`query.py events` lists what was found. Typical fixes:

- The bus has its own verbs: add `events.publish` / `events.subscribe` regexes. The last capture group is the event name, quoted, or a constant.
- There is a registry (one file listing every event type with label and description): set `events.registry`. Types then get their label, description and source from it, and the page links each type to its line.
- False hits (cache keys, metric names, DOM events): `events.ignore`.
- Event names are built at run time (`${model}.${action}`): the scanner cannot see publishers. Leave "no publish call found" as it is and explain the mechanism in each type's description (`extra.json` `eventNotes`).

If the system has no events at all, do nothing: the page explains the empty view.

### Recipe: the second route check

Found automatically, first match wins: a dev-server proxy table (Vite, webpack, setupProxy), an OpenAPI/Swagger file, the test suite. Set `"proxy": false` to drop it. To change its wording, override `cfg.proxy` (see `snapshot-schema.md`). To use a different check altogether (an API gateway allow-list, say), describe it in `cfg.proxy` and set `px` per route with `extra.json` `routePatches`.

### Recipe: wording

Anything in the snapshot's `cfg` block can be set under `"cfg"` in the profile: the display name, the labels of the two notes (`notes.cb`, `notes.bc`), the event-table wording, the help texts. See `snapshot-schema.md`. Use this when the codebase has established words for these things.

---

## notes.json

```json
{
  "src/middlewares/auth.js#auth": {
    "s": "Middleware factory: verifies the JWT and checks the caller holds every right the route asks for.",
    "bc": "Every protected route depends on it, so a mistake here opens or closes the whole API."
  },
  "src/models/User.ts#User.isAdmin@88": { "cb": "The policy layer, through the `can()` helper in policies/index.ts." }
}
```

- Key: `path#name`, where `name` is exactly the export name the scanner recorded (`Class.method` for methods, `Type::method` in Rust). `query.py file <path>` shows them. Append `@line` only to tell apart two exports with the same name in one file.
- Fields you leave out keep their scanned value. A non-empty field replaces it.
- Lengths: `s` up to about 220 characters, `cb` and `bc` up to about 280; longer text is cut.
- Keys starting with `_` are ignored (use them for your own comments).

What makes a good note:

| Field | Good | Not useful |
|---|---|---|
| `s` | "Recomputes the risk score of one identity from its open findings." | "Risk score function." |
| `cb` | "jobs/nightly-rescore.js run(), and POST /api/identities/:id/rescore." | "Various callers." |
| `bc` | "A changed owner or permission must change the score the same day, or certification campaigns target the wrong identities." | "Needed for scoring." |

## extra.json

For facts the scanner cannot produce and the profile cannot express. All sections optional.

```jsonc
{
  "eventNotes": {                                   // description per event type; or {label, desc, src}
    "invoice.paid": "Raised once the payment provider confirms settlement; drives the receipt email and the ledger entry."
  },
  "routes": [                                       // add routes; same method and path replaces a scanned one
    {"m": "POST", "path": "/webhooks/stripe", "file": "src/webhooks/stripe.ts", "line": 12, "cedar": "signature check", "how": "route", "owner": "Payments"}
  ],
  "routePatches": [                                 // change fields on scanned routes; match values are globs
    {"match": {"path": "/internal/*"}, "set": {"px": 0}}
  ],
  "removeRoutes": ["GET /healthz"],
  "events": {
    "types": [{"type": "ledger.closed", "label": "Ledger closed", "desc": "...", "src": "jobs", "p": "src/jobs/close.ts", "line": 40,
               "refs": [{"p": "src/jobs/close.ts", "l": 40, "tags": ["publishes"]}]}],
    "subscriptions": [{"fn": "registerLedgerListeners", "name": "Ledger listeners", "types": ["ledger.closed"], "enabled": "true", "actions": [], "onboarding": 1, "p": "src/boot.ts", "l": 71}],
    "consumers": [{"p": "src/consumers/ledger.ts", "keys": ["ledger"], "actions": ["onClosed"], "events": ["ledger.closed"], "required": []}],
    "remove": ["cache.hit"]
  },
  "nodes": { "src/legacy/big.js": {"g": "domain", "sl": "billing"} },      // per-file kind, area or slice
  "code": [ {"n": "handler", "k": "f", "p": "src/lambda/index.py", "l": 10, "s": "Lambda entry point.", "cb": "API Gateway.", "bc": ""} ],
  "cfg": { "events": {"autoCol": "At onboarding"} }
}
```

Prefer the profile for anything that follows a pattern (it survives the next scan and covers new code); use `extra.json` for one-offs.
