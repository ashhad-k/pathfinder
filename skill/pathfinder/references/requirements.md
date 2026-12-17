# Business requirements (requirements.json)

A walk-through shows how one request travels. A requirement answers a different question, the one a product owner, an auditor or a new joiner asks first: **what is this system supposed to do, and does the code do it?**

Each requirement is stated in business words, broken into rules, and every rule points at the code that carries it out and says whether the code meets it. The build checks each citation against the working tree exactly as it does for walk-throughs.

## Contents

- Where requirements come from
- How to write one
- Format
- The four verdicts
- What the page does with it
- Common mistakes

## Where requirements come from

Do not make them up from the code. A requirement that is derived from the implementation can only ever say "met". Find what the business said first, then look for it.

Read, in this order (`worklist.md` lists the candidates it found in the repository):

1. Product and concept documents: glossaries, "how it works" pages, overview decks, a `_context/` or `docs/product/` folder.
2. Decision records and methodology notes: `DECISIONS.md`, `ADR-*`, files named after a method or a policy. These state rules with numbers ("top five", "minimum three tests") that are easy to check.
3. Architecture documents and READMEs, for the promises they make ("dynamic only", "never stores X").
4. The user's own request. If they name a feature ("twin predictions"), that is the first requirement.
5. Test names and docstrings of the central functions. A docstring that says "must never change production voting" is a rule.

Then pick three to eight requirements. Good ones are the product's core promises (what it predicts, what it charges for, what it keeps private) and the rules with money, privacy or correctness attached. One requirement per screen of the product is too many; one per promise is right.

## How to write one

1. **Name it as an outcome**, from the business side: "A twin predicts how its person would answer a question they were never asked", not "Prediction ensemble module".
2. **Write `need`**: who needs it and what goes wrong without it. One to three sentences.
3. **Write `how`**: the mechanism in plain words, short enough to read before the rules. Link the walk-throughs that show it in `flows`.
4. **List the rules.** A rule is one checkable statement: a number, a limit, a must or a never. Take them from the documents, in the documents' terms. Five to eight per requirement.
5. **For each rule, find the line that enforces it**, read it, and cite it: the comparison, the filter, the raise, the constant. Cite where the rule is enforced, not where it is mentioned.
6. **Give the verdict** (below). When the code does something else, say what, in `note`. This is the most valuable thing the page shows.
7. **Add `terms`** for the product's own vocabulary, with meanings taken from the glossary where there is one. A reader who does not know what a "proxy question" is cannot judge the rule about it.
8. **Name the `sources`**: the documents the requirement and its rules were taken from.

Look in more than one place before writing "met". Large systems often have an old path and a new path for the same job; a rule the new path meets may be broken by the old one. Search for every caller and every alternative implementation (`query.py find <text>`), and if two paths disagree, the verdict is `differs` and the note names both.

## Format

```json
[
  {
    "id": "twin_predicts",
    "title": "A twin predicts how its person would answer a question they were never asked",
    "area": "The twin",
    "need": "Researchers ask the panel new questions without fielding a survey. That only has value if each twin answers the way its own person would.",
    "how": "Each twin is seated with a committee of five configs chosen on evidence about that person. Every seat answers from the person's own earlier answers and the committee votes.",
    "flows": ["twin_answers"],
    "terms": [["Committee", "The handful of configs, five by default, that answer for one twin on one question."]],
    "sources": ["docs/prediction-how-it-works.html"],
    "rules": [
      {
        "r": "A seat sees only this person's own earlier answers.",
        "why": "No member's data may leak into another member's prediction.",
        "is": "met",
        "ev": [{"p": "backend/exploration/prompt_builder.py", "l": 321, "s": "\"respondent_id\""}]
      },
      {
        "r": "A respondent with fewer than five qualifying configs is topped up from the best configs overall.",
        "is": "open",
        "note": "The selection document describes this backfill. None was found in the prediction module: a respondent with fewer than five keeps what they have."
      }
    ]
  }
]
```

| Field | Rules |
|---|---|
| `id` | Lower-case letters, digits and underscores; unique. Part of the page address (`#reqs/twin_predicts`). |
| `title` | The outcome, as a sentence a product owner would say. |
| `area` | Group heading on the list page: a product area, not a folder. |
| `need` | Who needs it and why. At least a full sentence. |
| `how` | Optional. The mechanism in brief. |
| `flows` | Optional. Ids from `flows.json`; shown as "Walk through it" buttons. |
| `terms` | Optional. `[word, meaning]` pairs. |
| `sources` | Optional. Where the requirement was stated. Paths or document names. |
| `rules[].r` | One checkable statement in business words. |
| `rules[].why` | Optional. The reason for the rule. |
| `rules[].is` | `met`, `partial`, `differs` or `open`. |
| `rules[].note` | Required for `partial` and `differs`: what is missing, or what the code does instead. Recommended for `open`: where you looked. |
| `rules[].ev` | Code references, same shape as in walk-throughs: `p` path, `l` line, `s` text on that line. Required unless the rule is `open`. |
| `rules[].tests` | Optional. Test files that pin the rule. The page also lists test files that import the cited files. |

## The four verdicts

| `is` | Use when | Evidence |
|---|---|---|
| `met` | You read the line that enforces the rule, and found no other path that breaks it. | The enforcing line. |
| `partial` | The rule holds by default or on the main path, but a mode, a flag or an older path escapes it. | The line that holds, and where you can the line that escapes. |
| `differs` | The code does something else than the stated rule: a different number, a different formula, a different order. | Both sides: the line that follows the rule if there is one, and the line that does not. |
| `open` | The documents state the rule and you could not find it implemented. | None. Say in `note` where you looked. |

`open` and `differs` are findings, not failures of the page. Do not soften them into `partial`, and do not hide a stated rule because the code lacks it. Equally, do not report `differs` for a difference in wording: if the document writes a formula one way and the code another, work out whether they give the same number before deciding (and say so in `note` when they do).

A verdict is a claim about the code as it is in this snapshot. It is not a judgement of whether the rule is right.

## What the page does with it

- **Requirements** view: requirements grouped by area, each with a bar of its rules by verdict. Opening one shows the need, how it works, the vocabulary, links to the walk-throughs, and each rule with its verdict, note, the cited code typed out, the files that carry the requirement, the tables those files touch and the tests that import them.
- Selecting a cited name opens the function sidebar with the rule shown above the code.
- The file drawer lists the business rules a file carries.
- Search covers requirements and rules.
- `query.py reqs` prints every rule with its verdict and citation status.

Coverage reads `[ok]` with at least three requirements of two or more rules each and no citation unverified. After a refresh, run `relocate.py` to accept line numbers that only moved, then re-read any rule whose citation is now `located` or `unverified`: the rule may have stopped being true.

## Common mistakes

- Rules copied from function names. "validate_row validates the row" is a description, not a requirement.
- Citing the docstring that states the rule and not the code that enforces it. Cite the docstring only when the rule is a stated intent with nothing else to point at, and prefer `partial`.
- One giant requirement with twenty rules. Split by promise.
- Verdicts without reading alternative paths. The most useful findings on real systems are "the new path does this, the old path still does that".
- Technical rules with no business reason ("uses a thread pool"). If you cannot write `why` in business terms, it belongs in a walk-through step.
