# Writing the words on the page

Everything you author ends up in front of a reviewer: diagram titles, walk-through steps, requirement rules, notes. Write it the way a careful engineer on the team would explain it to a colleague. The build runs a wording check on the authored files and lists what to look at again; treat that list as prompts for judgement, since a pattern is only a problem when it does no work.

These rules are adapted from the Cut the Slop writing skill. If that skill is installed, use it as well for any long text.

## Headings and titles

A title says what the picture or section shows, in the words the team uses. It is a label, so it does not need to be clever.

| Avoid | Why | Prefer |
|---|---|---|
| Three clients, one API | counted slogan; the count packages the idea and tells the reader nothing they can look up | Who calls the API |
| Two locks on every row | count-led, metaphor | How a request is tied to one organisation |
| Not just a CRM, but a platform | negative parallelism | What the product covers |
| From request to response | false range | The path of one API request |
| Secure by design | manifesto line | Where access is checked |
| The power of row-level security | significance inflation | Row-level security policies |
| One file. One page. | mirrored fragments | A single HTML page |

Tests for a title:

- Could it sit above a different diagram in a different codebase? Then it is a slogan. Name the thing.
- Does it start with a number that the reader does not need? Drop the number.
- Does it contain a contrast (`not X`, `X, not Y`, `X vs Y`) that the content does not actually compare? Say the one thing.
- Would a team member use these words when pointing a colleague at this picture?

`kick`, `tab` and `title` on one diagram should not say the same thing three ways. `tab` is the short name for the list, `title` the full label, `kick` the category.

## Sentences under a title

- Do not restate the title. The first sentence adds the next fact.
- Each sentence carries a fact, a mechanism, a reason, a consequence or a constraint. Delete the ones that only sum up.
- No closing line written to be quoted. End on the last useful fact.
- State a contrast only when the code has two real alternatives, and name both.
- Keep counts for things the reader will count: steps, retries, limits. "Refreshing rotates the token" needs no "two things happen".
- Prefer the plain verb: is, has, uses, checks, sets, returns.
- Use the project's own terms consistently. Do not rotate synonyms (organisation, tenant, workspace) for variety; pick the one the code and docs use and explain the others once in `terms`.
- No em dashes. Use a full stop, a comma or a colon.

## Words that need a reason

These are fine when they are literally true and specific, and filler otherwise: seamless, robust, powerful, leverage, unlock, elevate, streamline, cutting-edge, game-changing, holistic, crucial, pivotal, key (as an adjective), ensure (when "checks" or "sets" is what the code does), simply, just, comprehensive, effortless, journey, landscape.

"Why" boxes and business-case notes are where inflation creeps in. Give the consequence instead of the adjective: write what breaks, who is affected or what the rule prevents.

| Avoid | Prefer |
|---|---|
| This is crucial for security. | A 403 would confirm the id exists in another organisation. |
| Ensures a seamless sign-in experience. | Staff sign in with an emailed link, so there is no password to steal. |
| A robust retry mechanism guarantees delivery. | A failed delivery is retried five times over about nine hours, then marked failed. |

## Evidence and scope

- Say only what you read in the code or the project's documents. A note the code contradicts is worse than no note.
- Use "always", "never", "every" and "guarantees" only when a line of code makes it so, and cite that line.
- When the documents and the code disagree, say which says what. Do not smooth it over.

## Before you hand off

Read every title on the Start here tour in order, then every flow and requirement title. If two of them have the same shape (count plus noun, "how X works", "X and Y"), rewrite some so each is the plainest label for its own content.
