# What the scanner understands

`scan_repo.py` uses only the Python standard library. Python files are parsed with the `ast` module; every other language is read with regular expressions over comment-stripped text. That makes it fast and dependency-free (about 2,000 files in ten seconds) and approximate: treat each section as a strong first draft and let the coverage report and your own spot checks decide what to correct.

## Contents

- What is left out
- Languages: imports, exports, doc comments
- Called by
- Routes by framework
- Events
- Kinds, areas, slices
- Known weak spots
- Extending the scanner

## What is left out

Files tracked by git (or, without git, everything outside the usual build and vendor folders), minus:

- tests, mocks, fixtures, stories, snapshots, benchmarks (kept aside: the second route check reads them);
- generated and minified code, `.d.ts`, protobuf output, numbered migrations, lock files;
- docs, examples and samples (unless `--include` names them);
- build tooling (`*.config.js`, `gulpfile`, `setup.py`, …);
- dot-folders, `node_modules`, `vendor`, `dist`, `target` and the like;
- files over 1.5 MB or with very long lines.

The report prints the counts per reason. `--keep-tests` keeps tests in the graph. `keep` globs in the profile win over every rule in this list except size: use them for a mock adapter the product really runs on, an entry file under `bin/`, or a docs folder that holds code.

## Languages

| Language | Imports resolved to files | External packages | Exports recorded | Doc comments |
|---|---|---|---|---|
| JavaScript, TypeScript, Vue, Svelte | `import`, `export … from`, `require`, dynamic `import()`; relative paths, `index` files, `.js`→`.ts`, tsconfig/jsconfig `paths` and `baseUrl`, `@/` and `~/`, workspace packages by `package.json` name | npm names; `node:` and Node built-ins as standard library | ESM exports, `export { }` lists, `module.exports` objects and properties, public methods of exported classes | JSDoc and `//` blocks above the declaration |
| Python | `import`, `from … import` (absolute and relative); imports inside functions count as dynamic | top-level module names; standard library from the running interpreter | top-level functions, classes and their public methods, UPPER_CASE constants; honours `__all__` | docstrings, else `#` comments above |
| Go | package imports mapped through `go.mod`, then to the file that declares each used symbol | module paths; no-dot paths as standard library | capitalised functions, methods, types, vars, consts | `//` comments above |
| Java, Kotlin | `import` by fully-qualified name; same-package and wildcard imports by the type names used | first two package segments; `java.`, `javax.`, `kotlin.` as standard | types, public methods (`Class.method`) | Javadoc/KDoc |
| C# | `using` namespaces, own and parent namespaces, global usings: an edge to each file whose type name is used | first two namespace segments; `System` as standard | types, public methods | `///` XML docs |
| Ruby | `require_relative`, `require` by path, and Rails-style constants autoloaded from `app/*` and `lib` | gem names; a short standard-library list | classes, modules, public methods, constants | `#` comments above |
| PHP | `use` by fully-qualified class, same-namespace class use, relative `require`/`include` | vendor/package from the first two namespace segments | classes, interfaces, public and top-level functions | PHPDoc |
| Rust | `mod x;`, `use crate::…`, `self::`, `super::`, workspace crates | crate names; `std`, `core`, `alloc` as standard | `pub` items, `pub fn` in `impl` blocks (`Type::method`) | `///` |
| C, C++ | `#include "…"` relative or by unique path suffix; `<…>` when it resolves inside the repository | library folder or header name; standard headers | functions (declarations in headers, definitions in sources), classes and structs, header macros | `//` and `/* */` above |

Other languages are not scanned. If the repository's main language is missing, see "Extending".

## Notes from doc comments

The first paragraph of a doc comment becomes the summary (`s`). Lines labelled `Called by:`, `Callers:`, `Used by:` become `cb`; `Business case:`, `Why:`, `Rationale:`, `Purpose:` become `bc`. Teams that already write such lines get them for free.

## Called by

When a doc comment names no caller, the scanner derives one for functions and classes: files that import the declaring file (directly or through one barrel/`index` file) and mention the name. It writes up to three as `path fn()` (the enclosing function of the first use) and counts the rest. Failing that: the route that names the function as its handler ("The router: GET /x"), the event it is registered for, or the process entry point.

A function that nothing outside its file uses, but that its own file calls, gets "This file only, line N". That is a caller, so the function is not flagged.

Limits: calls through dependency injection, reflection, string names, templates or frameworks are invisible; very common method names (`get`, `run`) can match loosely. A function with no derived caller is flagged on the page, which is usually what a reviewer wants to see first. Where the caller is a framework, write `cb` in `notes.json`.

## Routes by framework

| Stack | Recognised | Prefixes | Checks recognised |
|---|---|---|---|
| Express, Koa router, Fastify, Hono, Restify, Polka | `router.get('/x', …)`, `.route('/x').get(…).post(…)`, `fastify.route({method, url})` | `app.use('/p', router)`, `mount('/p', router)`, `register(plugin, {prefix})`, tables of `{path, route}`, nested routers, barrel files | middleware arguments with auth-like names; router-wide `use(guard)`; Fastify `preHandler`/`onRequest` |
| NestJS | `@Controller` + `@Get/@Post/…` | controller path | `@UseGuards`, `@Roles`, `@Permissions`, `@Public`, class-level too |
| Next.js | `app/**/route.ts` exports, `pages/api/**` | folder path | session helpers in the file |
| Flask, FastAPI, Sanic-style | `@x.route`, `@x.get/post/…`, `@x.api_route` | `Blueprint(url_prefix=)`, `APIRouter(prefix=)`, `include_router`, `register_blueprint` | guard decorators; `Depends(...)` and `Security(...)` in the signature, in `dependencies=`, on the router, and through `Annotated` aliases |
| Django, DRF | `path`, `re_path`, `url`; `router.register` | `include(...)` | decorators, permission mixins, `permission_classes`, `permission_required` on the view the URL points to |
| Spring MVC, JAX-RS | `@GetMapping`…, `@RequestMapping`, `@Path` + `@GET` | class-level mapping | `@PreAuthorize`, `@Secured`, `@RolesAllowed`, `@PermitAll` |
| ASP.NET | `[HttpGet]`…, `[Route]`, minimal `MapGet`… | controller route, `MapGroup` | `[Authorize]`, `[AllowAnonymous]`, `.RequireAuthorization()` |
| Go: gin, echo, chi, fiber, gorilla, net/http | `r.GET("/x")`, `r.Get`, `HandleFunc`, Go 1.22 `"GET /x"` patterns | `Group("/p")`, `Route("/p", func…)`, groups passed to register functions in other packages | middleware arguments; `group.Use(...)` including when set before the group is handed on |
| Rails; Sinatra-style | `config/routes.rb` verbs, `resources`, `namespace`, `scope`, `member`/`collection` | nesting | `before_action :authenticate…` in the controller |
| Laravel, Symfony | `Route::get…`, `resource`, `apiResource`; `#[Route]` attributes | `prefix()->group`, `Route::group(['prefix'…])` | `->middleware('auth…')`, group middleware, `#[IsGranted]` |
| Rust: axum, actix-web, rocket | `.route("/x", get(h))`, `#[get("/x")]`, `web::resource` | none | none |

An identifier counts as a check when its name looks like authentication or authorisation (`auth`, `requireRole`, `can`, `jwt`, `permission`, `policy`, `guard`, `login_required`, …). Only callees at the top level of the middleware list count: `validate(authSchema)` is not a guard. Add house names with `guard.patterns`; remove false ones with `guard.ignore`.

GraphQL, gRPC and RPC-over-one-endpoint APIs are not HTTP routes in this sense. If the team reviews those as its API surface, list operations in `extra.json` `routes` with the operation name as the path.

## Events

Recognised without configuration:

- publish: `emit`, `publish`, `publishEvent`, `dispatchEvent`, `trigger`, `broadcast`, `produce`, `instrument`, queue `.add('name')`, `Event.create({name: …})`, object forms with `type:`/`event:`/`topic:`; `publishEvent(new XEvent(…))` and similar typed forms; Django `signal.send`; Laravel `event(new X)`; job-style `.delay()`, `.perform_later()`.
- subscribe: `on`, `once`, `subscribe`, `addListener`, `consume`, `registerHandler`; decorators such as `@OnEvent`, `@EventPattern`, `@KafkaListener`, `@RabbitListener`; typed handlers (`INotificationHandler<T>`, `IConsumer<T>`, Spring `@EventListener` by parameter type); static lists like `applicableEvents = [...]`; Django `@receiver` and `.connect`; Celery-style task decorators; `new Worker('queue')`.
- registries: objects keyed by event type whose values carry `label`/`description`/`source`; constants objects or enums named `…Events`, `…EventType`, `…Topics`, `…Signals`.

A name must look like a domain event (`order.created`, `user:signed_up`, `OrderShippedEvent`) or be both published and subscribed somewhere. Browser, stream and process events are ignored, as are files classified `ui`.

## Kinds, areas, slices

- Kind: from `kinds.rules`, else entry-point file names, else the first folder with a layer name (`routes`, `controllers`, `middleware`, `models`, `repositories`, `jobs`, `events`, `integrations`, `components`, …), else file-name roles (`*.controller.ts`, `OwnerRepository.java`, `models.py`), else framework markers in the file (`@Entity`, `DbContext`, `APIRouter(`), else generic folders (`services`, `lib`, `utils`). A file that defines routes becomes `routes`.
- Area: one folder below the root; an area holding more than a tenth of the files is split one level further, twice at most.
- Slice: `slices` rules, else the first folder that is neither a layer name nor a container holding most of the code, else a known slice whose name starts the file name, else the first word of the file name when three or more files share it.

## Import edges and cycles

Each edge carries a flag: 0 for an ordinary import, 1 for a lazy one (`import()`, a `require` inside a function), 2 for a type-only one (`import type`, or a list where every name is `type X`). Only flag-0 edges can form a cycle, since the others do not run at module load. Type-only edges are also left out of the layering signal: importing a type across a layer moves no code. If a file imports the same target both ways, the ordinary import wins.

## Known weak spots

- Routes declared as rows of a table are found only with `routes.patterns`, and their rule needs a project script (see `profile.md`).
- Table facts come from names in code. Django models are the exception: each `models.Model` subclass is listed as `app.Model` and matched wherever a file imports and uses it, with the app as its schema (set `facts.ownSchema` to the pattern that captures the app folder, such as `^backend/([^/]+)/`). Other ORMs that map models to tables without naming them (SQLAlchemy without `__tablename__`, TypeORM default names) still show nothing.

- Path aliases defined only in a bundler config (webpack, Vite) are not read. tsconfig/jsconfig `paths`, Node subpath imports (`"imports": {"#lib/*": ...}` in package.json) and SvelteKit's `$lib` are.
- Dart and Flutter code is not scanned.
- Java and C# edges are inferred from type names in scope, so two classes with the same simple name in different packages can be confused.
- Go files of the same package are not linked to each other (no import says so).
- Ruby outside Rails conventions resolves only explicit requires.
- C/C++ function detection is line-based and misses macros that declare functions.
- Route prefixes set through configuration (a global prefix in a properties file, an ingress) are unknown; add them with `routePatches` or note it in the hand-off.
- Decorator-free dependency injection hides both callers and checks.

When a section looks wrong for a whole language or framework, say so in the hand-off rather than papering over it with notes.

## Extending the scanner

Small gaps: use the profile (`routes.patterns`, `guard.patterns`, `events.publish`/`subscribe`) or `extra.json`.

A whole language: add a parser function next to the others in `scan_repo.py` that fills `f.imports` (spec, dynamic flag, line), `f.decls` (name, kind, line, doc) and `f.funcs` (line, name), a `resolve_<lang>` method that turns import specs into edges or package names, and register the extension in `LANG`, `PARSERS` and `ECOS`. The rest of the pipeline (kinds, slices, callers, scoring, the page) needs no change. Alternatively, produce the same snapshot shape with another tool: the page only cares about the format in `snapshot-schema.md`.
