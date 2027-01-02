# Paired benchmark methods

## What counts as a hit

The primary outcome is referral for review. Each article contributes once to each screen. “Added” counts papers referred only by the new screen. “Removed” counts papers referred only by the old screen. The net change is added minus removed. A relative reduction in control referrals uses the original number of control referrals as its denominator.

A second outcome asks whether a referral involved a numbered figure mentioned in the notice. Before inspecting predictions, the evaluator mapped 107 main figures from 45 cases. The map is a selected set of targets. For example, it omits Figure 7 of PMC5585406 even though its notice mentions panel 7e. The [frozen map](notices.json) stays unchanged. A baseline match needs an image signal on that figure. A new match needs a referred article and an image signal worth at least two points on that figure. A numerical alert elsewhere cannot earn a figure match. A match can concern a different panel or a normal overlay. Inspect the locations to establish whether the same observation is visible. The 20 cases without mapped figures remain in the primary outcome.

The [protocol](protocol.json) records the key, inputs and scorer hashes, case definitions and comparison plan. The baseline uses the unchanged primary rule from the [first benchmark](../blind-1000/REPORT.md). The two runs here use identical paper IDs and source rasters. The previous benchmark had a different case mix. Subtracting its results from these would confound a change in rules with a change in papers.

## How papers were selected

* Start with the [Crossref Retraction Watch data](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/) and the [reason definitions](https://retractionwatch.com/retraction-watch-database-user-guide/retraction-watch-database-user-guide-appendix-b-reasons/). The registry combines fabrication and falsification. Use it to find candidate articles and verify the wording of the notices separately. Search retracted research articles and clinical studies for fabrication, falsification, image duplication, manipulation or research misconduct with relevant evidence of investigation. As in the preceding search, omit Acta Crystallographica. The resulting cases form a convenience sample.
* Use [Europe PMC](https://europepmc.org/RestfulWebService) and the [PMC open access collection](https://pmc.ncbi.nlm.nih.gov/tools/openftlist/) for the records. Require a research article with a Creative Commons license, at least 3,500 body characters, available XML, consistent identifiers and a linked notice for each case. Of 65 unused cases, 30 came from a previously gathered candidate pool and 35 from additional collection. None were scored in the previous benchmark. The 1,000 papers have unique DOIs, PMCIDs, PMIDs and original XML hashes. Both DOI and PMCID were checked against the previous 1,100 screened articles and the 1,000-paper compiler set. Four earlier examples were also excluded.
* The 65 cases have 56 distinct notices. Fifteen explicitly report fabrication or evidence of fabrication. Ten share [one editorial notice](https://pmc.ncbi.nlm.nih.gov/articles/PMC7458024/) and a corresponding author. The 15 also include a [disputed finding](https://pmc.ncbi.nlm.nih.gov/articles/PMC9978601/). Sixteen more report falsification, intentional manipulation or mixed findings. Another 34 document image or data problems. A notice may concern only one result or reuse elsewhere. This classification conveys what the notices report and makes no independent finding about intent.
* Select comparison papers from English-language journal and year queries. Exclude registry DOIs, retraction, correction and expression-of-concern markers and nonresearch records. Require at least one linked figure or table. Allocate distinct papers from 1,265 eligible candidates in rounds of 14 or 15 per case. Rank by matching journal, then absolute publication year difference, then absolute figure-count difference plus half the absolute table-count difference. Break ties with SHA-256 of the PMCID prefixed by `paired-v2/`. Of 935 controls, 923 match both journal and year, eight match journal only and four match year only. Their research records have not been independently audited. Controls provide a proxy for false alarms.
* Publication years range from 1999 to 2023 across 31 journals. The sources include 5,735 linked rasters and 1,766 table wrappers. Forty-seven papers lack linked rasters, including two fabrication cases, and 310 have no table wrappers. The input does not include raw lab records, full external supplements, other cited articles or every version of a figure. A substantial fraction of misconduct cannot be established from the available material.

## Blinding and safeguards

The preparer knew the labels. Both scoring programs operated blind. They received randomized IDs, numerical body paragraphs, table cells and linked images with opaque names. The new screen also received redacted figure captions required for context. The masking code strips front matter, references and status-bearing text. The raster pixels are unchanged, so identifying text can remain. OCR retains a small vocabulary of experimental labels. No registry lookup or author or journal scoring is performed. The answer key stayed off the scoring VM.

All selected XML and linked image files were checked against original source checksums or archive hash prefixes. The evaluator regenerated masked text, checked all original and masked asset hashes, and verified the case DOI, PMID and notice links. The original scorer started before the upgrade was complete. The [code and input hashes](frozen.sha256), figure map and decision thresholds were locked before opening either prediction file. No thresholds were selected from these results.

The four-worker Codex cloud runs used Python, PyMuPDF, NumPy, OpenCV, Tesseract and SQLite. A Python audit hook blocked common network calls and external program launches during scoring. The hook operates within Python and does not isolate native code. The language model call and token counters describe this code path, separate from account billing. Obtaining the articles, writing the code, constructing the key, checking the notices and interpreting results are separate work.

## What changed

1. **Panel context.** Candidate regions get a second check of aligned color channels, texture and local OCR labels. Caption keywords supply evidence of assays, diagrams, overlays or shared controls. A possible composite can explain a repeating channel. Nearby group labels can override that discount. These are heuristics and the OCR vocabulary is limited.
2. **Statistics.** Within-paper table checks cover repeated and scaled runs, a finite library of 22 candidate seeds, and concentration of terminal digits at selected decimal precisions. Rounding can cause a digit pattern. Digit concentration alone never triggers review. Simulation mentions in retained paragraphs can suppress a simulation signal, including when a mention refers to a different experiment.
3. **Persistent index.** Each new figure contributes a pixel hash, reduced raster and two bands of local ORB fingerprints. Common landmarks are skipped. The index verifies at most 12 candidates from votes plus up to 16 exact matches per figure. Processing order matters for bounded candidate lists. Comparisons include separate figures within a paper. SIFT translation votes require fine-detail agreement. Table checks also compare reordered printed summary pairs, which can reflect ordinary reuse of a cohort. This run starts empty and measures performance at 1,000 papers only.
4. **Review rule.** Keep discounted hits for inspection. Count the largest weight per figure file, one group of numerical checks and one group of linked images. Use at most two contributing groups, each worth at least two. A score of three triggers review. Scores are ordinal. The combined comparison cannot isolate the effect of any single change.

The upgrade reuses cached region and channel measurements from the original pass. It computes its own cross-paper and numerical matches. Neither previous decisions nor labels enter the new rule. The second runtime measures incremental work. The standalone command also has to produce the initial within-image measurements.

## Reproduce with the private inputs

Use the scorer versions recorded in commit `9664f8b`. After scoring, the standalone CLI was updated to redirect native diagnostics from spawned workers to standard error. The VM runner already handled this through its own initializer. The decision rules are unchanged. Keep the private key local. On a worker with the frozen source, the opaque ID list and a copy of the masked folders named `batches`, run the following in a fresh directory.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1
export TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata
export PYTHONPATH="$PWD/code:$PYTHONPATH"
sha256sum -c frozen.sha256
python3 -m tools.blind_screen batches keys baseline.json --jobs 4 --timeout 3600 > baseline.log
python3 -m tools.paired_screen batches baseline.json paired.sqlite upgraded.json --jobs 4 > upgraded.log
sha256sum baseline.json upgraded.json > predictions.sha256
```

Return both JSON files and logs, the frozen manifest and the prediction checksums to the private directory with `sealed.jsonl`, `keys` and `masked/`. From the current repository run `python -m tools.paired_evaluate PRIVATE_DIR NEW_OUTPUT_DIR`. The evaluator verifies the frozen population, all inputs, both prediction receipts, peer membership and decision rules. Public outputs contain aggregate results and the case audit. The originals, control identities, review page and individual predictions stay private.

The summary includes descriptive Wilson intervals and exact two-sided McNemar tests on discordant pairs. These assume independent papers. Shared notices, labs, journals, matched controls and cross-paper signals can violate that assumption. Treat the numbers as descriptions of this particular sample. No adjustment for multiple subgroup comparisons is applied.
