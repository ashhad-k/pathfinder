# A worked example: Flask and its tutorial app

A small, complete knowledge folder for a public repository (github.com/pallets/flask, the `src/flask` package
plus `examples/tutorial/flaskr`). Use it to see what each authored file looks like, or to build a sample page.

    git clone --depth 1 https://github.com/pallets/flask
    mkdir kd && cp profile.json flows.json requirements.json overview.json notes.json extra.json kd/
    python3 ../../scripts/scan_repo.py --repo flask --out kd --include src/flask --include examples/tutorial/flaskr
    python3 ../../scripts/build_page.py --dir kd --repo flask
    python3 ../../scripts/check_page.py kd/pathfinder.html

What it shows: `keep` bringing an examples folder back into scope, slices by product area, a guard given its
local name, tables read from one schema file, three walk-throughs across two parts, one business requirement with a met, a differs and an open rule, an overview with two block diagrams, seven
notes and seven event descriptions. It is thin on purpose (three flows, one requirement, few business-case
notes), so the coverage report
still lists work to do. The cited line numbers were verified against Flask's main branch in December 2026;
on a later commit the build will report some as relocated, which is the refresh workflow in action.
