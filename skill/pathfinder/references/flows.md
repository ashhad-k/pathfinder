# Writing walk-throughs (flows.json)

A walk-through follows one real request, job or event through the system as a sequence diagram. The reader steps through it arrow by arrow; each arrow has a short label, a sentence or two saying what happens and why it is done that way, and links to the lines of code behind it. The same steps drive a quiz and can be traced through the 3D city.

They are the part of the page a scanner cannot produce and the part reviewers remember, so they deserve the most care.

## Which flows to write

Aim for eight to twelve on a large codebase; five is the minimum for the section to feel complete. Group them into two to four **parts** (the page shows parts as headed groups). A set that works for most services:

| Part | Flows |
|---|---|
| Runtime and security | Signing in. What happens on one request (middleware chain, authentication, permission check, handler, data access). How a permission decision is made. |
| Getting data in / background work | One scheduled job run. One import or sync run. Delivering one event from publisher to consumer. Calling an outside system (retries, credentials). |
| The product's core | One flow for each of the three or four features that carry the business: the main write path of each, from the route to the stored result and the events it raises. |

`worklist.md` lists candidates drawn from the scan: entry points, the busiest route files, auth-related files, the event with the most references, job and integration files, and the feature slices with the highest review load.

Prefer flows that cross layers and touch high-ranked files. A flow that stays inside one file teaches little.

If the system has events, write one flow about delivering an event and give it the id `eventflow`: the Events page links to it.

## How to research one

1. Find the entry: `query.py routes <text>`, `query.py file <entry point>`, or the job or consumer registration.
2. Follow the calls by reading the code, not by guessing from names. `query.py file <path>` shows what a file imports and who imports it; `query.py path <a> <b>` shows how two files are connected.
3. Write down, for each hop, the file, the line and the symbol on that line. Note the decisions a reviewer would ask about: what is checked, what is stored, what happens on failure, what is deliberately not done.
4. Stop at eight to twelve steps. If the real path is longer, split it into two flows or drop the hops that add nothing.

## Format

```json
[
  {
    "id": "signin",
    "title": "Signing in",
    "part": "Runtime and security",
    "sub": "The SPA runs the authorization-code flow with PKCE. The API redeems the code, so the refresh token never reaches JavaScript.",
    "lanes": [["Browser", "v"], ["API", "b"], ["Identity provider", "o"], ["Postgres", "t"]],
    "steps": [
      {
        "f": 0, "t": 2,
        "l": "authorize, PKCE S256",
        "n": "login() makes a verifier and its SHA-256 challenge, keeps them for the round trip, and redirects to the provider.",
        "ev": [{"p": "src/services/authService.js", "l": 2008, "s": "login"}]
      },
      {
        "f": 2, "t": 0, "r": 1,
        "l": "code + state",
        "n": "handleCallback compares the returned state with the stored one and throws on a mismatch, so a callback only completes the sign-in it started.",
        "ev": [{"p": "src/services/authService.js", "l": 2083, "s": "handleCallback"},
               {"p": "src/components/auth/Callback.jsx", "l": 56, "s": "handleCallback"}]
      }
    ]
  }
]
```

| Field | Rules |
|---|---|
| `id` | Lower-case letters, digits and underscores only; unique. It is part of the page address (`#flow-signin-3`). |
| `title` | A plain phrase: "Signing in", "A sync run", "Raising a ticket". |
| `part` | The group heading. Flows with the same part are shown together. |
| `sub` | One or two sentences: the whole flow in brief, including the one design decision worth knowing. |
| `lanes` | Two to six actors, each `[name, hue]`. Hues: `v` violet, `t` teal, `b` blue, `o` orange, `p` pink, `a` amber, `g` green, `s` slate. Keep names short (about 12 characters with five lanes) or they spill out of their boxes. Use the same hue for the same actor across flows (the API always blue, the database always teal). |
| `steps[].f`, `.t` | Lane numbers, from and to, starting at 0. `f` equal to `t` draws a self-loop: something the actor does on its own. |
| `steps[].r` | `1` for a response (dashed arrow). Leave out otherwise. |
| `steps[].l` | The arrow label, at most about 30 characters: the message, not a sentence. "POST oauth-token: code", "roles, or 403", "save refresh token". |
| `steps[].n` | One to three sentences. Say what happens and the reason or the guarantee: "…so a callback only completes the sign-in it started." Name the function. |
| `steps[].ev` | At least one reference: `p` path from the repository root, `l` line number, `s` the symbol or exact text that is on that line. Two or three references are fine when a step spans caller and callee. |

Lanes are actors, not files: the browser, the API, a worker, the database, a queue, an outside system, a policy engine. Several steps usually share a lane. The quiz asks "who receives this message?", so lanes must be distinguishable and the label should not simply name the receiver.

## Evidence and what the build does with it

`build_page.py --repo <repo>` opens every cited file and sets a status on each reference:

| Status | Meaning | Shown as |
|---|---|---|
| `verified` | `s` occurs on line `l` | "at the cited line" |
| `relocated` | `s` occurs within 12 lines of `l`; `l` is corrected | "nearest mention" |
| `located` | `s` occurs elsewhere in the file, or no line was given; `l` is set to the nearest occurrence | "found by search" |
| `unverified` | the file does not exist or `s` is not in it | "not found" |

So:

- Cite the line where the thing is defined or called, and make `s` a string that is literally on that line: an identifier (`resolvePrincipalMembership`), a route fragment (`oauth-token`), a literal (`Authorization denied`). Not a description.
- For a method, `s` can be `Class.method`; the check falls back to the last part.
- Evidence outside the scanned scope (a front-end file when only the server was scanned) is allowed and verified the same way, but the city cannot light it. Prefer at least one in-scope reference per step.
- Do not write `st` yourself; the build overwrites it. A flow where most references had to be found by search is flagged on the page as "located by searching for the symbol, not checked by hand".

When the code moves, a rebuild turns verified references into relocated or located ones. The "Snapshot health" panel under At a glance counts them: that is how a stale walk-through shows itself. On a refresh, re-read the steps whose references moved and correct the notes if the behaviour changed.

## Checklist before you call a flow done

- Every step's note is something you read in the code, including the "why".
- Labels fit (about 30 characters) and read as messages.
- Responses are marked `r: 1`; the flow ends with the result reaching the actor that started it, where that makes sense.
- The build reports no `unverified` references and no warnings for this flow.
- Read the steps top to bottom without the code: would a new reviewer know where to look for the token check, the permission decision, the write, the failure path?
