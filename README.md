# Toolkit Readiness

A research pipeline and case study for the Composio AI Product Ops take-home. [Open the case study](https://shaurya002800.github.io/composio-toolkit-readiness/). It covers the 100 apps in the original order. No app credentials are needed for the supplied run.

## Reproduce the case study

Requires Python 3.10 or later and no dependencies.

```sh
python3 research.py
python3 render.py
# Open dist/index.html in your browser.
```

The checked-in root index is the GitHub Pages build. To update it after rerendering, copy the rebuilt dist/index.html to index.html.

The replay writes the matrix to `build/results.json` and `build/results.csv`. The rendered file is standalone and includes the matrix and diagnostic checklist. To refresh public docs or investigate selected apps:

```sh
python3 research.py --live --ids 31 41 60 82 92 --out build/live-sample
```

## How the research runs

1. Read the assignment app manifest and the initial analyst hypotheses.
2. Retrieve public documentation and record source redirects, retrieval status, and keyword signals for API style, authentication, access, CLI and MCP. This run used Codex web retrieval to capture signals. The live Python mode rechecks those same URLs independently over HTTP.
3. Revisit sampled areas where a single page can mislead, especially production access and MCP. Store explicit interpretation changes in the review file. The app matrix keeps initial claims, retrieval results and reviewed claims distinct.
4. Compute the before and after count for the same diagnostic claims and render the case study.

`data/research.psv` is an AI-drafted first pass. `data/observations.json` contains derived retrieval signals, not copied documentation. `data/review.json` contains AI-assisted interpretations based on the additional sources. `data/audit.json` is a diagnostic checklist intended for independent manual review by the candidate. Its current scores compare initial and revised claims against the same selected documentation references. The follow-up evidence informed the revisions, so the score measures corrections on this sample and should not be extrapolated to the full 100.

HTTP success and keyword matches establish source availability and help triage. They do not prove entitlement or that an operation succeeds. The pipeline never requests application credentials and does not exercise live API actions. Its live mode fetches known sources and does not discover new ones. Composio's SDK and MCP were optional for the brief. This version uses public vendor documentation; the Composio catalog is a separate source for prioritization.

`data/catalog.json` contains exact and curated alias matches against the public Composio toolkit catalog. A match indicates a listing, not coverage for the exact operation. An unmatched name may still have an integration under another name.

## Fresh discovery

```sh
python3 discover.py --ids 25 31 41 82 --out build/fresh-sample.json
python3 discover.py --out build/discovery.json
```

Discovery consumes the names and starting URLs. It reads public documents, ranks same-host links that mention authentication or API concepts, and follows one per app. Every candidate signal records the URL behind it. It does not consume either the original hypothesis fields or the curated corrections. Use `--seed-only` to isolate how much the additional page contributed. If a provider blocks plain HTTP clients or requires client-side rendering, the output preserves the failure and is a prompt for browser review. The tool deliberately escalates entitlement, permissions and the final verdict for review. To pass a new list, provide `--manifest path/to/apps.json` with a JSON array of objects containing `id`, `app` and an HTTPS `docs_url`.

The case study includes a captured full discovery run in `data/discovery-run.json`. Rerunning the main commands reproduces the matrix against the captured inputs. The reviewed matrix incorporates targeted browser research and explicit interpretations, rather than automatically treating a discovered keyword as a fact.

## Stratified review

The original published draft is Git commit `ff70bb1`. The sample in `data/audit-sample.json` was fixed before reading the ten sample sources. One concrete claim per app was scored against first-party documentation with all ten categories represented. Partial counts as unsupported. Unresolved cases are excluded from the comparable denominator and reported separately. The same AI-assisted review informed the changes and reconciled the results, so the scores measure repairs rather than held-out accuracy. No human candidate verification or authenticated endpoint test is claimed.
