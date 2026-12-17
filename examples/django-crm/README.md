# Django-CRM (BottleCRM)

Knowledge files for https://github.com/MicroPyramid/Django-CRM at commit `f63fe8cf22bd818cea45427b48ef59da24206ff1`. The Django REST API in `backend/` and the SvelteKit web app in `frontend/` are scanned; the Flutter app in `mobile/` is not.

| File | What it holds |
|---|---|
| `profile.json` | Kinds of code, feature slices, layer rules, what counts as a permission check |
| `overview.json` | The Start here tour: six diagrams, run commands, terms, conventions |
| `flows.json` | Six walk-throughs, 44 steps, each citing file, line and text |
| `requirements.json` | Seven business requirements, 43 rules with a verdict each |
| `notes.d/`, `notes.json` | What 187 functions and classes do and why the business needs them |
| `extra.json` | Descriptions of the background tasks and signals |

What the page reports: 40 rules met, 2 partly met and 1 where the documentation is behind the code (who counts as an organisation admin). Business-reason notes are thin outside the shared core.

Rebuild with `tools/rebuild_examples.sh` from the repository root.
