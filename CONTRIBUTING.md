# Contributing

## Layout

Everything the skill needs lives in `skill/pathfinder/`. That folder is what gets packaged, so it must stay self-contained: no imports from outside it and no files it does not need.

## Before a pull request

```bash
pip install playwright && playwright install chromium
tools/check.sh
```

This scans each fixture in `tests/fixtures/`, builds a page and runs the headless checks. The same runs in CI.

## Changing the page

The page is one template, `skill/pathfinder/assets/pathfinder.template.html`. When you add or change a view:

1. Describe what it reads in `skill/pathfinder/references/features.md`.
2. Add a check to `skill/pathfinder/scripts/check_page.py`.
3. Look at it in a browser. `check_page.py --shots <dir>` saves a screenshot of every view.

## README recordings

The GIFs in `docs/img/` are filmed from the Django-CRM demo page by `tools/make_gifs.py` (needs Playwright and ffmpeg). Re-run it after a change that alters how a view looks; pass view names to redo only some, for example `python3 tools/make_gifs.py city flows`.

## Changing the scanner

Add a small fixture under `tests/fixtures/` that shows the case, and note the behaviour or the remaining weak spot in `skill/pathfinder/references/scanner.md`.

## Examples

Only public repositories. A page embeds source excerpts, so never commit one built from private code. Pin each example to a commit in `tools/rebuild_examples.sh`.
