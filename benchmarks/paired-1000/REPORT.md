# Evidence Desk • 1,000 new papers on a Codex cloud VM

**The upgrade reduced review workload and missed all 15 papers with explicit fabrication findings.** Against the same 1,000 papers, it flagged 12 of 65 documented cases and 103 of 935 comparison papers. The original rule flagged 10 and 129 respectively. Neither screen located the reported fabrication in the 15-paper subset.

Both scoring programs used **zero language model calls and zero language model tokens**. They used CPU time, local OCR and disk storage. Collection, software development, labeling and visual inspection are separate from scoring.

## Paired decisions

| Group | Papers | Original | Upgraded | Added | Removed | Net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Explicit fabrication | 15 | 1 (6.7%) | 0 (0%) | 0 | 1 | −1 |
| Falsification or mixed findings | 16 | 2 (12.5%) | 4 (25.0%) | 2 | 0 | +2 |
| Other image or data findings | 34 | 7 (20.6%) | 8 (23.5%) | 4 | 3 | +1 |
| **All documented cases** | **65** | **10 (15.4%)** | **12 (18.5%)** | **6** | **4** | **+2** |
| **Comparison papers** | **935** | **129 (13.8%)** | **103 (11.0%)** | **50** | **76** | **−26** |
| All papers sent to review | 1,000 | 139 | 115 | 56 | 80 | −24 |

**How many false alarms?** If every comparison paper is legitimate, false positives fell by 26, a **20.2% relative reduction** or **2.78 percentage points**. Specificity rose from 86.2% to 89.0%. The controls were screened against the registry and publication metadata. Their underlying research has not been independently verified. Of 923 controls matched on both journal and year, the counts were also 129 and 103.

**How many more cases?** Six new referrals and four dropped ones produced a net gain of two. The upgrade missed 53 of the 65 documented cases. In the 31 papers with either explicit fabrication or falsification and mixed findings, referrals went from 3 to 4. Ten of the 15 fabrication cases share [one notice](https://pmc.ncbi.nlm.nih.gov/articles/PMC7458024/). Excluding them gives 1/5 versus 0/5 for fabrication and 10/55 versus 12/55 for all other cases combined.

The share of referrals from the case group rose from 10/139 (7.2%) to 12/115 (10.4%). This share depends on the selected case mix. The paired change in the case group is small and uncertain (two-sided exact McNemar p = 0.754). For controls, p = 0.026 under the assumption of independent pairs. Shared research groups and cross-paper links limit that assumption. This run gives no reliable basis for claiming improved detection of fabricated studies in general.

## Did the tool find the documented problem?

Before looking at either prediction file, we mapped 107 main figures from 45 papers to their notices. Both screens referred 10 of those 45 papers. The number of papers with at least one match on the mapped figure number rose from **5 to 8**. We checked the marked regions against the notices.

* **One new lead matched the kind of problem reported.** The upgrade marked flow-cytometry plots in Figures 4, 5 and 9 of [PMC6917643](https://pmc.ncbi.nlm.nih.gov/articles/PMC6917643/). The [journal notice](https://www.frontiersin.org/journals/immunology/articles/10.3389/fimmu.2020.01863/full) identifies duplicated flow plots in those figures. Figure 5 includes matches between the YVAD and MCC950 columns. The notice gives no exact pair, and the boxes include shared axes and tick marks. The source event files would help establish what was reused.
* **Two new matches were at the wrong locations.** In [PMC5342511](https://pmc.ncbi.nlm.nih.gov/articles/PMC12581385/), the boxes are over bar charts in Figure 5C. The notice identifies a blot in 5B. In [PMC2871795](https://pmc.ncbi.nlm.nih.gov/articles/PMC5860794/), a Figure 4 match spans labels and a grid. It does not isolate the reported splicing or the cross-figure comparison.
* **Two exact panel comparisons appeared in both runs.** One concerns [Figure 2B](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0233203), which the investigation attributed to negligence. The other concerns [Figure 5A](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0155904), which the notice attributes to an error. Both screens missed the distinct panels that the notices associate with misconduct or intentional manipulation.
* **Of the three remaining overlaps**, [Figure 8](https://www.mdpi.com/1422-0067/26/13/5922) and [Figure 10](https://www.nature.com/articles/srep29056) show repeated fields consistent with issues in the notices. The [other Figure 4](https://pmc.ncbi.nlm.nih.gov/articles/PMC6031632/) includes a shared stain and schematic. These do not demonstrate the experimental manipulation described in the notice.

The sole baseline referral in the explicit fabrication group came from repeated text in a **Figure 10 legend**. The [disputed finding](https://pmc.ncbi.nlm.nih.gov/articles/PMC9978601/) concerned diffraction data in Figures 2 and 13b. The upgrade discounted that legend. Counting a paper-level referral as confirmation of fabrication would have given the baseline credit for an unrelated feature.

## What the four changes did

| Component | Observed behavior |
| --- | --- |
| Panel and caption analysis | Local OCR ran on 409 candidate images from 249 papers. It recognized 588 label occurrences, but only one paired region received distinct group labels on both sides. Of 770 within-figure signals, 201 were discounted as possible composites. Three OCR lines were too small to read. |
| Statistical checks | The tool evaluated 6,889 seed windows and nine eligible digit distributions. No simulation or digit-concentration signal fired. A 14-value cross-paper match involved ANOVA degrees of freedom in both papers, which can follow directly from the experimental design. |
| Persistent matching | SQLite stored 2,535,783 landmark postings and 2,994 distinct summary pairs counted per paper. Of 48 image links, 47 joined different files in the same paper. The one cross-paper match was discounted. Five cross-paper summary links involved five controls. Repeated small rounded values such as 0.07 ± 0.02 can coincide in unrelated studies. |
| Evidence scoring | Weighting removed 76 control referrals while introducing 50 others. In a spot check of eight removed control alerts, repeated diagrams and fluorescence overlays were common. Eight added examples included axis text, scale bars and repeated instrument labels. These examples were selected by masked ID among papers with boxes. They do not establish the true status of the controls. |

The bundle was tested together. No individual contribution to the net change can be isolated from this run. The next priority is to separate measurement areas from annotations, then compare actual chart traces and point clouds while excluding axes, legends and microscope labels. For numeric matches, distinguish measured quantities from design parameters, units and rounding conventions. Test any new rules on another held-out set.

## VM and verification

* All 1,000 papers were new to the previous benchmark and compiler corpus by DOI and PMCID. The scoring programs had no access to the labels. The person selecting the papers and preparing the labels knew case identities.
* Of 5,735 linked rasters, 5,733 were scanned and two were too small or flat. Of 1,766 table wrappers, 1,091 were usable for numeric runs. The tool indexed 39,726 numeric cells. Missing supplements, raw measurements and outside publications limit coverage.
* Four workers ran the unchanged baseline in 762.421 seconds (12 min 42 s). The upgrade reused the within-figure measurements and took 2,047.604 additional seconds (34 min 8 s). The combined scoring time was 46 min 50 s. This does not measure standalone upgrade speed. The downloaded index was 584 MiB by file length, passed SQLite's quick check and matched the VM checksum. No million-paper scaling claim follows from this test.
* Verification covered the frozen code manifest, input receipts, private answer-key hash, all masked file hashes, prediction receipts and both decision rules. All 211 local tests and eight focused VM tests passed.

See the [methods](METHODS.md), [frozen protocol](protocol.json), [summary with intervals and paired counts](summary.json), [case and notice map](notices.json), [per-case decisions](case-audit.json) and [visual inspection notes](inspection.json). The [region measurements](region-checks.json) are a post-run diagnostic for the 25 supporting boxes on mapped figures. They compare grayscale values across the aligned rectangles and high-frequency color differences on colored pixels. They are descriptive and were never used to change a decision.
