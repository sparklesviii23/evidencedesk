# How the masked benchmark ran

This benchmark measures the chance that the tool sends an article to review. It does not estimate the prevalence of fabricated research. The researcher who prepared the labels could read the notices. The scoring program had no access to the key. This was a single-blind retrospective test with a separate unlabeled screen.

## Assembling the samples

1. Start with the [Crossref Retraction Watch data](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/). The [reason codes](https://retractionwatch.com/retraction-watch-database-user-guide/retraction-watch-database-user-guide-appendix-b-reasons/) combine falsification with fabrication. Treat them as search terms. The [protocol](protocol.json) records the registry file hash, input list hashes and code versions.
2. Select retracted research articles or clinical studies with a matching reason and valid PubMed IDs. The source query omitted Acta Crystallographica. Look up both publication records through [Europe PMC](https://europepmc.org/RestfulWebService) and the [PMC Open Access collection](https://pmc.ncbi.nlm.nih.gov/tools/openftlist/). Check DOI and PMID links, original research type, at least 3,500 body characters, Creative Commons status of the original, retraction metadata and availability of both XML records.
3. Read the notices. Retain 25 articles whose notices explicitly report fabrication, including some with additional findings, and 40 with falsification, fraudulent manipulation or combined findings that do not isolate fabrication. The [case list](notices.json) has 65 original papers and 64 notices. One notice covers two articles. Evidence ranges from an author's report to an institutional finding. A finding can apply to one panel. This convenience sample excludes ambiguous suspicions, ordinary corrections and retractions solely for error.
4. Sample English open research papers from the case journals and publication years. Exclude the earlier corpus, previously inspected examples, any DOI in the registry snapshot, marked retractions, indicated corrections or expressions of concern, and non-research content. Require figures or tables. From 1,410 eligible candidates, assign distinct controls to cases in rounds of 14 or 15 per case. Prefer the same journal, then nearest year, then smaller absolute figure-count difference plus half the absolute table-count difference. Break ties by the SHA-256 of the PMCID prefixed with `eb-blind-v1/`. All 935 matched year and 916 also matched journal. **These are presumed negatives.** Their original data and research conduct have not been independently certified.
5. Separately query titles and abstracts mentioning microscopy, immunofluorescence, flow cytometry, western blots or randomized controlled trials. Use the same publication-status filters, a March–October 2026 first-publication window, 0–3 indexed citations, at least five figures, at least one linked raster and the same hash ranking. Take 100 distinct papers. At sampling, 87 had no indexed citations. This selects recent work with material to inspect. Neither low citation counts nor these subjects imply a greater likelihood of misconduct. The papers have no positive or negative labels and no role in the confusion matrix.

The registry can lag events. Follow-up time differs between older and recent papers. Papers within a journal or research group can be correlated. The three sample types share no DOI, PMCID or original XML hash. No paper overlaps the earlier compiler benchmark by PMCID.

## Scoring and unmasking

The local preparer shuffled articles and assigned random IDs. It retained numeric body paragraphs, table cells and linked rasters, omitted front matter and references, suppressed status phrases and identifiers, and replaced filenames with sequence numbers. Each paper's receipt binds its masked XML and ordered rasters. All 6,400 source images matched publisher archive checksums or CDN hash prefixes. Image pixels are unchanged. Identifying text inside a raster may survive. The image rules perform no OCR.

The two VM runs used separate indexes, with three workers for the 1,000 papers and one for the 100 recent papers. Only opaque IDs and the masked material went to the scoring programs. The programs use local Python, SQLite, NumPy, MuPDF and OpenCV, with an audit hook blocking common network operations and child program launches. There is no model client in the scoring path. The model counters describe the scoring code. They are separate from account billing. Literature retrieval, label review, development and interpreting the output are outside the zero-token claim.

| Rule | Paper enters review when at least one signal qualifies |
| --- | --- |
| Primary | Repeated textured region or color channel within a figure, a selected exact, similar or overlapping image between papers, or equal, scaled or reordered measurement sequences between papers |
| Strict | An image match has at least 20 verified patches and a median correlation of at least 0.95 |
| Broad | Any primary alert or a selected literal arithmetic warning about a count and percentage, p-value range or interval order |

Shared dataset names, accessions, repository DOIs and likely layout matches do not contribute. The three rules were fixed in the [scoring program](../../tools/blind_screen.py) before running. All papers stay in the denominator, even those with no usable images. A paper with multiple matches counts once per rule. The screen does not compare separate figure files within the same paper, read external supplements, inspect unpublished data, authenticate samples or validate every numerical claim. The text checks use a subset of the full Evidence Desk audit.

A separate, exploratory map recorded 89 main figures in 43 articles before opening the predictions. It follows named findings in the primary notices, excluding other papers' figures and supplemental locations. A mapped figure can include several panels. An empty map means no specific main figure was selected for this comparison. The map is independent of the primary score. A shared figure number is a lead for checking the panels and captions.

## Rechecking the run

The private run directory contains the sealed local key, masked inputs, two ID lists, predictions, logs and hashes. The repository includes aggregate results and public case references. Keep private review materials out of version control.

On the scorer use only the masked directory, ID files and code. Use new output paths. For stable input order on repeat runs, make the full input tree available before starting. The original run started while files were arriving in batches, so exact processing times and file order can vary.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.blind_screen masked a.ids a.json --jobs 3
python -m tools.blind_screen masked b.ids b.json --jobs 1
```

On the key holder's machine, run from the repository root with `RUN` set to the private directory. Compare each prediction hash to the final line of its VM log first. Then run the evaluation into a new file.

```bash
KEY=$(python -c 'import json; print(json.load(open("benchmarks/blind-1000/protocol.json"))["key_sha256"])')
python -m tools.blind_evaluate "$RUN/sealed.jsonl" "$RUN/masked" \
  "$RUN/a.json" "$RUN/b.json" "$RUN/rechecked.json" --key-sha256 "$KEY"
cmp "$RUN/rechecked.json" benchmarks/blind-1000/summary.json
```

The evaluator rejects changes to the key, repeated articles, missing or misassigned predictions, cross-cohort links, receipt mismatches and inconsistent rule decisions. Wilson 95% intervals are descriptive binomial intervals. They do not account for matched sampling, dependence between cases, selection bias or errors in the control labels.
