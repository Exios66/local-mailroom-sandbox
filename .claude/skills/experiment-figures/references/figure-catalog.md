# Figure catalog

Each experiment asks a few fixed questions. Each question has one figure, already built unless
marked *to build*. File names follow `<stem>.<figure>.svg`.

## Per-run figures (any sorter or decision-model run)

Built by `decision_figures.build` and written with each run's report tree
(`sandbox report build --run <run id>`).

| Figure | Question | Form | Notes |
| --- | --- | --- | --- |
| `routing` | Where did each document go? | Stacked horizontal bars per group (class, or defect recipe on calibration runs) | Status colours; counts inside segments; n at the bar end |
| `confidence` | Does class probability rank right answers above wrong ones? | Dot strip, right vs wrong, passed slate / parked amber | AUROC in the subtitle; under 5 errors the title says too few to judge |
| `risk-coverage` | What error rate does a probability floor buy at each coverage? | Step line, run's routing as a black point | The threshold-calibration view; only when there is at least one error |
| `form-mass` | Does document-form probability separate defects from intact documents? | Dot strip per group with the 0.5 park line | AUROC defects vs intact on calibration runs |
| `park-reasons` | Which rule parked documents? | Horizontal bars, humanized rule names | One document can fire several rules: say so |
| `subclass` | How accurate is the subclass, per class, among archived documents? | Horizontal bars, percent axis, Wilson 95% whiskers, k/n labels | Small n shows as wide whiskers, not as a confident bar |
| `latency` | How does latency grow with document size? | Log-log scatter, worst document labelled | Median in the title; p95, throughput and cost per 1,000 in the subtitle |

## Sorter vs decision model (H5)

Built by `comparison_figures.build` from `sorter_arms.compare`; written by
`scripts/compare_sorter_arms.py --figures DIR` or `--write`.

| Figure | Question | Form |
| --- | --- | --- |
| `runtime` | How long does each arm take for the same documents? | Bars of total wall-clock run time (active time, first request to last answer, when the comparison is a subset of a run; one basis for every arm, and no figure when another document ran inside a subset's window), labelled with documents/min and hours per 100k; title gives the speed-up range |
| `latency` | How long does one document take? | Dot strip per arm on a log axis, median bar and label |
| `quality` | Is the decision model non-inferior? | Forest plot: candidate minus reference, 95% paired bootstrap, dashed red margins |
| `routing` | How many documents does each arm send to a person, and how many does it auto-route wrongly? | Stacked bars, status colours |
| `cost-quality` | What does each arm cost for its accuracy, at this sample's length mix? | Scatter of cost per 1,000 documents against subclass-unit accuracy, direct labels, cost basis in the subtitle; billed totals when every arm has them, else list price × tokens for all; a cost direction in the title only on billed totals with n ≥ 1,000 |
| `pricing` | What does each model charge, by prompt size? | Step line of list input price per 1M tokens against prompt tokens (log), from `config/api_prices.yaml` with its checked date; each compared call's prompt size as tick rows |

### Decision suite (`sandbox sorter-cmp report`, rb1-cmp1000)

`sorter_cmp` adds decision views to a comparison: decision metrics, tuned cutoffs, routing overlap and
break-even. `comparison_figures.build` then draws the figures below, and a report without those views
draws none of them. Small-multiple figures pass `panels=True` to `_heading`, which lifts the heading
above the panel titles.

| Figure | Question | Form |
| --- | --- | --- |
| `accuracy` | How accurate is each arm on class, subclass and unit? | Three dot-and-interval panels with 95% Wilson intervals; colour by system |
| `class-f1`, `subclass` | Where is each arm weak? | Labelled heatmaps, arm by truth class |
| `confusion` | Which classes does each arm confuse? | Small-multiple matrices; errors on a red ramp; columns use unique prefixes of the row names |
| `risk-coverage` | How well does each arm rank its own errors? | Step lines of misroutes against reviews per 1,000 as one cutoff sweeps (symlog); dots mark staging cutoffs, diamonds mark tuned cutoffs |
| `reliability` | Does stated confidence match accuracy? | Small-multiple calibration dots sized by bin count; ECE in each panel title |
| `review-views` | What do an arm's own tuned cutoffs change? | Dumbbells for reviews and misroutes per 1,000, staging against tuned, each labelled "staging → tuned" |
| `routing-overlap` | Which documents does one arm send to a person that another sends on? | Heatmap, row arm by column arm |
| `break-even`, `break-even-tuned` | At what review cost does each arm have the lowest total? | Total per 1,000 against the assumed review cost; an inset shows where the cheapest lines cross |
| `context-reach` | What can each arm read, and where does it refuse? | Prompt tokens against document length (log-log); an X marks each over-context refusal |
| `scale-projection` | What do the rates mean at a large mailroom's volume? | Log-log lines of the API bill and review hours a month from 10k to 100M documents, with values at 25M in the margin; misroutes a month at 25M as dots with intervals |
| `scale-total` | What is the monthly total at 25M documents? | Monthly total against review cost (log-log), at staging and at tuned cutoffs |

The two `scale-*` figures project the measured rates in a straight line. They are drawn only when the
break-even view is comparable: billed costs on at least 1,000 paired documents. Their subtitles say
"straight-line projection".

`review_round` (`python scripts/rb1_cmp1000_review_round.py simulate`) replays each arm with the opposite
decision model as reviewer and writes `rb1-cmp1000-review-full.simulated.*`:

| Figure | Question | Form |
| --- | --- | --- |
| `simulated.outcomes` | Does review save more documents than it worsens? | Diverging bars, saved against worse per pair and policy, staging and refreshed cutoffs (symlog) |
| `simulated.routing` / `routing-staging` | What reviews and misroutes remain with a reviewer? | Dumbbells, arm alone against each review policy, per 1,000 |
| `simulated.calibration` | How do the refit cutoffs move? | Dumbbells, staging against refreshed cutoff per class; hollow where the target is not met |

Run time is only comparable at the same concurrency on the same documents; the figure says when
concurrency differs. Cost is only comparable on the same basis and at scale: the subtitle names any arm priced from
`config/api_prices.yaml` rather than billed, and no figure claims a cheaper arm before a clean
comparison of at least 1,000 billed, paired documents. Refresh the sheet with
`scripts/refresh_api_prices.py --check` before quoting a price.

## Chunk windows on isolated specialist runs (#214)

Built by `window_figures.build`; written by `python -m mailroom_sandbox.window_figures --run
"<label>=<run dir>" ... --base <label> --cand <label> --stem <stem> --out <dir>`, with a
`<stem>.figure-data.csv` per-document table. Merge-rule AUROCs require the original
window confidences from each source `items.jsonl` (`job.routing_audit.window_rule_separation`);
they are not included in that CSV. Retain each run's `dataset.jsonl` too:
`window_figures.load_run` reads its document IDs and labels. Specialists use the third-system colour (aqua); the paired
reference run is neutral grey.

| Figure | Question | Form |
| --- | --- | --- |
| `runs` | How close is each run to the quality target? | Dot strip of per-document score per run, mean bar, n, dashed target |
| `paired` | Did a change (length fix, window length) move quality on the same documents, and stop losing windows? | Paired scatter, diagonal "no change", lost-window documents in red |
| `window-rules` | Does any window merge rule separate documents that met the target? | Dot plot of AUROC per rule and run, dashed chance line; too few on one side says so |
| `confidence` | Does the specialist's final confidence rank document quality? | Scatter of confidence (jittered) against score, dashed target, AUROC in the title |
| `window-count` | Does quality move with the number of windows read? | Dot strip by window count (5 or more folded), mean bar, n |

## Form-floor calibration (question set A vs B)

`decision_figures.paired_svg(stem, compare_result, base, cand)`: two panels, defects passed and
intact parked, base grey and candidate blue, the decision (adopt, reject, inconclusive) in the
title. *To wire*: `scripts/rb1_form_floor.py compare --figure`.

## Incremental scaling of the decision-model sample (*to build*)

Question: are the estimates stable as n grows? Form: one line per measure (park rate, misarchive
rate, subclass accuracy) against cumulative n, with a Wilson band, one panel per measure (never
two scales on one axis). Colour: the system colour; bands at 20% opacity of it.

## Per-class, per-stage thresholds (*to build*)

Question: which floor per class keeps misarchives under the target at the most coverage? Form:
small multiples of the per-class risk-coverage step line, shared axes, the chosen floor marked.

## Adding a figure

1. Name the question and the decision in the table above (add a row).
2. Implement it in the module that owns the data (`decision_figures` for a run,
   `comparison_figures` for arms), with `fs.Fig`, `fs.heading`, `fs.axis_labels` and the colour
   roles.
3. Compute the title from the data (see `text-rules.md`), add it to the report order
   (`_FIGURE_ORDER`, `_FIGURE_ALT` in `report_campaigns.py`) if it is a per-run figure.
4. Test: fixture build, computed title, `lint_svg == []`, determinism.
