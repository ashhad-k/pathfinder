# Pathfinder

**Code gets written faster than anyone can read it.** Pathfinder is a Claude skill that turns a repository into one verified, explorable HTML page for the people who have to understand and review it.

It answers the questions a reviewer or new joiner actually has: what is this system, where should I look first, how does a request travel through it, and does the code do what the business asked?

**[Live demo: Django-CRM](https://YOUR-ACCOUNT.github.io/pathfinder/django-crm.html)** · **[Live demo: Flask](https://YOUR-ACCOUNT.github.io/pathfinder/flask.html)**

![The Start here tour, moved through with the arrow keys](docs/img/start.gif)

## Why it is more than diagrams

- **It explains intent, not only structure.** Each business requirement is written down with the rules that follow from it, and each rule gets a verdict: met, partly met, differs, or not found in code.
- **Every claim is tied to a line and checked.** Walk-through steps and rules cite a file, a line and the text on it. The build verifies each citation against the repository, and after new commits it reports which ones moved or broke.
- **It says where to spend attention.** Files are ranked by visible risk signals, with the reason for each, so review effort goes where it matters.
- **It is one file.** No server, no account, no build step for the reader. Open it in a browser or host it anywhere.

## What is on the page

Ten views, in the order of the page's menu. The recordings are from the [Django-CRM demo](https://YOUR-ACCOUNT.github.io/pathfinder/django-crm.html).

| View | What it answers |
|---|---|
| [**Start here**](#start-here) | What is this system, and how do I get going? A tour of architecture diagrams and first steps, moved through with the arrow keys. |
| [**At a glance**](#at-a-glance) | How is the code laid out, and where should I look first? Every file by layer, in request order, with its review rank and the reason. |
| [**City**](#city) | What does the whole thing look like? Files as buildings, coloured by kind of code, that you can turn, select and walk into. |
| [**Flows**](#flows) | How does a real request travel through the code? Step by step, with the code behind each step. |
| [**Requirements**](#requirements) | Does the code do what the business asked? Each rule with a verdict and its line of code. |
| [**Routes**](#routes) | What endpoints exist, and what check stands in front of each? |
| [**Events**](#events) | Who publishes what, and who listens? |
| [**Services**](#services) | Which storage, databases, queues and other outside services does the code reach, and from where? |
| [**Modules**](#modules) | Who imports whom, and where are the cycles and layer breaks? |
| [**Packages**](#packages) | Which third-party packages are used, and by which files? |

### Start here

What is this system, and how do I get going? A tour of architecture diagrams and first steps, moved through with the arrow keys. The recording at the top of this page shows it.

### At a glance

How is the code laid out, and where should I look first? Every file by layer, in request order, with its review rank and the reason.

![At a glance](docs/img/control.gif)

### City

What does the whole thing look like? Files as buildings, coloured by kind of code, that you can turn, select and walk into.

![City](docs/img/city.gif)

### Flows

How does a real request travel through the code? Step by step, with the code behind each step.

![Flows](docs/img/flows.gif)

### Requirements

Does the code do what the business asked? Each rule with a verdict and its line of code.

![Requirements](docs/img/requirements.gif)

### Routes

What endpoints exist, and what check stands in front of each?

![Routes](docs/img/routes.gif)

### Events

Who publishes what, and who listens?

![Events](docs/img/events.gif)

### Services

Which storage, databases, queues and other outside services does the code reach, and from where? Found from imports, client calls and infrastructure files.

![Services](docs/img/services.gif)

### Modules

Who imports whom, and where are the cycles and layer breaks?

![Modules](docs/img/modules.gif)

### Packages

Which third-party packages are used, and by which files?

![Packages](docs/img/packages.gif)

### Themes

The reader picks a theme from the top bar and the page remembers it: Mint Studio (the default), Graphite, Blueprint, Signal and Classic. A theme changes colours, fonts, corner shapes, how diagram boxes are drawn and the code block colours. Add `?theme=graphite` to a page's address to open it in a given theme.

![The same slide in Mint Studio, Graphite, Blueprint and Signal](docs/img/themes.jpg)

### The function sidebar

Open any function from any view to see what it does, why the business needs it, who calls it and its code.

![The function sidebar with a caller graph and the code](docs/img/function.jpg)

## How it works

Two kinds of knowledge go into a page.

1. **Scanned.** `scan_repo.py` reads the repository and works out the import graph, kinds of code, exports and their callers, routes and the checks in front of them, events, tables and tests. No code from the repository is executed.
2. **Authored.** Claude reads the code and the project's own documents, then writes the overview and diagrams, the walk-throughs, the business requirements and the notes. Every citation it writes is verified by the build.

`build_page.py` merges both into one HTML file and prints a coverage report that says which views are filled, which are thin and what to write next. It also runs a wording check on the authored text and lists titles and sentences that read like slogans or filler, following the rules in [`references/writing.md`](skill/pathfinder/references/writing.md).

## Install

**As a Claude skill.** Download `pathfinder.skill` from the [latest release](https://github.com/YOUR-ACCOUNT/pathfinder/releases/latest) and add it to Claude as a skill, if your plan and organisation allow custom skills. Then ask:

> Build a Pathfinder for this repository.

**With Claude Code.** Copy the skill folder into your skills directory:

```bash
git clone https://github.com/YOUR-ACCOUNT/pathfinder
cp -r pathfinder/skill/pathfinder ~/.claude/skills/pathfinder
```

## Run the scripts yourself

The scripts need Python 3.9 or later and nothing outside the standard library. Without the authored files you get the scanned views only (at a glance, city, routes, events, services, modules, packages).

```bash
S=skill/pathfinder/scripts
python3 $S/scan_repo.py  --repo /path/to/repo --out kd
python3 $S/build_page.py --dir kd --repo /path/to/repo
open kd/pathfinder.html
```

To smoke-test a page in a headless browser:

```bash
pip install playwright && playwright install chromium
python3 $S/check_page.py kd/pathfinder.html
```

## What it scans

JavaScript and TypeScript, Python (including Django and DRF), Ruby on Rails, Java and C#. The frameworks whose routes it recognises and the known weak spots are listed in [`skill/pathfinder/references/scanner.md`](skill/pathfinder/references/scanner.md). Dart and Flutter code is not scanned.

## Privacy

- A page **embeds source excerpts** of the repository it was built from. Treat a page built from private code as private. Build with `--no-source` to leave the code out.
- The page makes one outside request, to Google Fonts for the typefaces of the chosen theme, and falls back to system fonts when offline. Everything else, including the 3D library, is inside the file.
- The scanner reads files and runs `git` for the commit id. It executes nothing from the repository.

## Repository layout

```
skill/pathfinder/     the skill: SKILL.md, the page template, scripts and reference notes
examples/             authored knowledge files for the public demos
docs/                 the demo pages, served by GitHub Pages
tools/                packaging, check and rebuild scripts, and the README recordings
tests/fixtures/       small repositories the checks run against
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Before opening a pull request, run `tools/check.sh`.

## Licence

MIT. See [LICENSE](LICENSE). Bundled third-party code is listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
