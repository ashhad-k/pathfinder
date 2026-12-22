# Changelog

## Unreleased

- Three new themes from the Theme Lab, each with a light and a dark version: SourcePermit flat (now the default), Blueprint (`blueprintlab`, a glass remake of Blueprint) and Leadora (Urbanist, soft glass cards, black pills and coral). The five existing themes and System stay as they were.
- With a new theme on, the sidebar becomes an app panel: brand, a repository card, the nav, a review-progress card, and a footer row with three theme dots and a light/dark switch.
- The mind map draws its labels in the theme's text colour, so they stay readable on dark themes.
- Diagrams keep the same margin on every side, so group labels no longer touch the top edge.
- The tour hint is shorter, is announced to screen readers, and the arrow buttons name their keys.
- `tools/gen_system_theme.py` splits nested selector lists correctly and skips rules scoped to other themes.
- With a new theme on, every view shares one header: a breadcrumb row (Home > Page; the repository and commit on Start here), the page title, and first-level tabs in an underlined row. Toggles such as 3D/Flat stay inside their cards. The repository card moves from the sidebar to the Start here breadcrumb.
- Long pages get a frosted section bar once the title scrolls away: page name, section links with counts, Top and search. Jumps flash the target, focus its heading and update the address, so Back returns. On small screens the sections become a menu and a back-to-top button appears.
- Search lists matches on the current page first.
- Routes and Events filters, file panel numbers, the city summary and package facts share one tile: number first, orange for a problem, a ring while filtering, dashed at zero.
- The four find boxes behave the same: Enter opens the first match, Escape clears.
- Diagrams keep 24px inner padding and a 10px node radius. Start here no longer repeats its tabs when you come back to it.
- Diagrams gain zoom controls, drag to pan, a slim scrollbar and a dot grid. Full screen inside a frame no longer renders inside the card.
- The load map at file level is a ruler: symbols sit at their real lines, with a full list underneath.
- The scatter chart uses one log scale for the whole codebase and shades the corner to review first.
- Tables with 60 or more rows show 50 at a time and scroll with the page.
- An open drawer closes whenever the page changes. The event bus stays in view when stepping between groups, and the At a glance menus stay inside the card.
- Count badges have one look, and the focus ring no longer shows after a click.
- Start here is now the Dashboard. Its sections (Intro, The big picture, From the scan, Getting started) are nested under it in the menu, in a group that folds. The step counter and arrows sit beside the title. Old `#start` addresses still work.
- The Dashboard's first page lists the rules that are not fully met and links to every step.
- Fixed: the step counter went blank after leaving the page and coming back.
- A tighter menu and progress card, and a menu that takes one row on a phone.

## 2.1.0

- At a glance opens as a mind map grouped by feature.
- Diagram boxes size themselves to their text; long folder names break after `/`, `_`, `-` and `.`.
- Full screen button on Start here diagrams, the mind map, branch tree, load map and walk-through diagram.
- Line numbers of four or more digits no longer wrap in code blocks; the mind map legend no longer covers the pager.

## 2.0.0

- At a glance replaces the Control room and the Code map. Its default view, Layers, stacks every file by layer in request order; one toolbar holds grouping, view, search, filters and more. Old `#map` addresses open At a glance.
- One name per file across the page, and one computed sentence saying what each file is.
- Nothing opens on hover; the function sidebar opens on click.
- File panel rebuilt as foldable sections. City: paired screen files share a lot, large folders split into districts, labels no longer overlap, toolbar menus.
- Source documents: the build embeds the documents that requirements and the overview cite, and the page has a reader for them.
- Tour bar with named parts and steps; walk-through controls above the diagram.
- Build: Python files of kind `other` become `app logic` or `boilerplate` (`kinds.splitOther: false` in the profile turns this off). Lanes of the Layers view can be set with `cfg.lanes`.
- Retired Code map code removed from the template.

## 1.1.0

- Services view: the storage, databases, queues, email, sign-in and other outside services the code reaches, the parts of the code that call each one, the operations seen, resources declared in CDK, Terraform or CloudFormation files, and the names of the settings that point at them.
- Start here gains a computed slide for the same picture.
- New script `rp_services.py`, called by the build.

## 1.0.0

First public release.

- Start here: a tour of architecture diagrams and first steps, moved through with the arrow keys.
- Control room, 3D code city with a summary, code map, modules and packages graphs.
- Flow walk-throughs with the cited code typed out, a quiz and trace-to-the-end.
- Business requirements with a verdict per rule and verified code references.
- Route and permission map, event bus.
- Function sidebar with a caller graph and the code.
- Facts: tables (SQL, Prisma, Rails, Django models), settings, tests.
- Five themes the reader can switch between: Mint Studio (default), Graphite, Blueprint, Signal, Classic.
- Writing rules for authored text and a wording check in the build.
- Scripts: scan, build, query, merge notes, relocate citations, headless page check.
