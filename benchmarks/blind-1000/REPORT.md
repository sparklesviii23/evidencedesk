# Blind screening of 1,000 research papers

**The screen missed 23 of the 25 papers with explicitly documented fabrication.** It also sent 127 comparison papers to review. These results rule out using this screen alone to accept or reject a paper. The algorithm can point to specific regions worth comparing with the original data.

The Codex cloud VM made **zero model calls and used zero model tokens during scoring**. Obtaining the publications, interpreting the notices, preparing this benchmark and visually reviewing the results were separate work. The scoring program received randomly assigned IDs, masked numerical text, tables and original image files. It could not look up the publication history. The person constructing the answer key knew the labels.

## How many papers were flagged?

A flag is a request for review. A paper with multiple alerts counts once. The 25 fabrication cases include some with additional findings. The next 40 papers have documented falsification, fraudulent manipulation or mixed findings that cannot be separated from the notice alone.

| Primary rule | Papers | Flagged | No flag | Flag rate | Approximate 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Explicit fabrication | 25 | 2 | 23 | 8.0% | 2.2–25.0% |
| Falsification or mixed findings | 40 | 10 | 30 | 25.0% | 14.2–40.2% |
| All documented cases | 65 | 12 | 53 | 18.5% | 10.9–29.6% |
| Matched comparison papers | 935 | 127 | 808 | 13.6% | 11.5–15.9% |

Under the assumption that all controls are legitimate, the primary rule produced 127 false positives and 808 true negatives, for 86.4% specificity. The true false-positive rate is unknown because the comparison papers lack independent verification. All controls matched a case's publication year, and 916 also matched its journal.

Of 139 primary alerts, **12 came from known cases (8.6%)**. A random draw from this sample would contain 6.5% known cases on average. The value of 8.6% depends on the case mix here. It cannot be used to estimate the chance that an arbitrary flagged paper is fraudulent.

## Did the warning find the documented problem?

Before opening scores, we mapped 89 main figures from 43 papers to findings in their notices. The other 22 papers remained in the main analysis. Eight of the 43 mapped papers received a primary alert. In only **three** did a flagged figure number match one in the map. All three were in the falsification or mixed group. The tool flagged none of the 21 mapped figures in the explicit fabrication group.

| Source | What the image check found | Comparison with the notice |
| --- | --- | --- |
| [PLOS ONE, Figure 1E](https://pmc.ncbi.nlm.nih.gov/articles/PMC3342296/) | 51 matching blue-channel patches at median correlation 0.9769 across two differently labeled cell lines | **Direct match.** The [notice](https://pmc.ncbi.nlm.nih.gov/articles/PMC6988904/) describes the same repeated non-irradiated panels and reports the institutional finding in 1E. |
| [PLOS ONE, Figure 7](https://pmc.ncbi.nlm.nih.gov/articles/PMC3463541/) | DAPI staining reappearing in the merged view in 7A | The [notice](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0343105) identifies incorrect labeling in 7B. |
| [Scientific Reports, Figure 2D](https://www.nature.com/articles/srep37227) | Red and blue channels reappearing in the merged view | The [notice](https://www.nature.com/articles/s41598-019-53858-z) concerns an empty pSTAT3 control. |

This leaves **one directly corroborated panel match** in the mapped subset. Some other notices give no panel numbers. The figure comparison cannot resolve those cases. A paper-level hit can be incidental even in a confirmed fabrication case. For example, the [Cell Reports notice](https://pearl.plymouth.ac.uk/pms-research/1682/) identifies Figure 2K and 2O. The tool flagged Figures 1, 3 and 7.

## What generated false alarms?

After scoring we visually inspected a reproducible sample of 20 flagged controls. We ranked the flagged controls by SHA-256 of the PMCID prefixed with `audit-controls-v1/` and inspected the first 20. These are plausible explanations of highlighted patterns. They are a single reviewer's observations, with no change to the scores or the control labels.

| Main explanation | Papers | Example |
| --- | ---: | --- |
| Combined view repeats a component | 13 | A stain is shown alone and in a composite. A fused scan includes the anatomical image. |
| Shared illustration or layout | 5 | The same network is colored twice, or a scheme repeats across conditions. |
| Related frames or derived maps | 2 | An imaged field persists across a time series. |

Matching pixels alone cannot establish that the caption implied independent observations. A useful next test would compare panel labels and caption relationships before escalating matches, then validate that rule on a fresh corpus. Silently dropping all channel matches could lose useful evidence such as the Figure 1E comparison.

## Sensitivity to the screening rule

| Rule fixed before scoring | Fabrication | Other documented cases | Controls | Cases missed |
| --- | ---: | ---: | ---: | ---: |
| Strict patch rule | 2/25 | 6/40 | 73/935 | 57/65 |
| Primary | 2/25 | 10/40 | 127/935 | 53/65 |
| Broad, including arithmetic | 3/25 | 10/40 | 138/935 | 52/65 |

Requiring more patches and stronger similarity removed 54 control alerts and lost four case alerts. Adding arithmetic checks to the primary rule added 11 control alerts and one case alert. We did not tune any of the thresholds on these results.

## Coverage and cost

The main run took 1,062 seconds on three workers including comparisons. It processed all 1,000 masked XML files, 5,671 of 5,674 linked images and 1,149 of 1,325 tables for numeric sequences. Three images were too small or flat. The scan indexed 12,829 eligible numeric windows. **All 139 primary paper alerts arose within individual figures.** The cross-paper search found no image or measurement match meeting the primary rule in this sample. Its bounded search does not exhaust all possible pairs or transformations.

The VM logged some ICC color profile warnings during image decoding. No raster processing failures were counted. Subtle color differences may depend on the decoder. External supplementary workbooks, raw experimental records, detached PDFs and vector graphics outside the supplied figures were outside this test.

## Separate check of recent research

An independent run processed 100 low-citation papers first published during March–October 2026. All 726 linked images were scanned. The run took 1,693 seconds on one worker. This sample was deliberately rich in figures. Comparing its flag rate with that of the older controls would confound selection, subject matter and image characteristics.

| Rule | Papers flagged out of 100 |
| --- | ---: |
| Strict | 30 |
| Primary | 50 |
| Broad | 51 |

Of the 50 primary alerts, 40 involved a repeated color channel and 32 involved a repeated region, with 22 in both groups. The ground truth is unknown. None was included in the estimates of sensitivity or false positives.

After reviewing highlighted figures, we selected four panel pairs across three papers for closer inspection. The labels differed, and designated areas aligned after translation. The largest correlation in each of four small offset searches ranged from 0.9297 to 0.9950. This was an exploratory visual check on selected areas, with no calibrated error rate. The files alone cannot distinguish a legitimate shared source, an assembly mistake and intentional misrepresentation. The private review page keeps the figure links, labels, coordinates and comparison views together. No new paper has been classified as fabricated.

## Audit files

* [Selection, blinding, limitations and rerun instructions](METHODS.md)
* [Frozen protocol and hashes](protocol.json)
* [Article and retraction identifiers with pre-unmasking figure map](notices.json)
* [Per-case warnings and figure agreement](case-audit.json)
* [Aggregate results, coverage, timings and prediction hashes](summary.json)

The frozen rules, case labels and figure map are in local commit `af68485`. No case or control was discarded after inspecting its score.
