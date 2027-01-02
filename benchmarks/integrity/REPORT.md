# Offline screening of publications, measurements and figures

For the separate spreadsheet and color-channel checks, see [two supplement audits](STUDY.md).

Evidence Desk scanned 1,000 XML articles and 400 accompanying PDFs locally. The first build with the revised filters took 209.71 seconds. Looking up all 1,000 cached summaries took a median of **11.73 ms** over 11 trials on an open connection. The [measured results](summary.json) include input hashes, pixel coordinates, coverage and timings. These checks use no model. An agent reading a report still consumes context.

## Two published cases

In [Gong et al., PLOS ONE](https://doi.org/10.1371/journal.pone.0314544), the pixel-only scan flagged two pairs on page 6 in Figure 1C. Comparing the boxes with the [March 2026 retraction](https://doi.org/10.1371/journal.pone.0344272) located two of four cited published panel pairings. The authors disagreed with the retraction. The separate underlying image archives were outside this test.

| Panel comparison | Verified patches | Median local correlation |
| --- | ---: | ---: |
| Migration, control and mimic | 25 | 0.957 |
| Invasion, control and mimic-NC | 14 | 0.948 |

The other two invasion comparisons went undetected. The matches measure texture similarity and have no interpretation as probabilities of wrongdoing.

In [the Scientific Reports study](https://doi.org/10.1038/s41598-021-96351-2), the [US Office of Research Integrity](https://ori.hhs.gov/content/case-summary-bhan-arunoday-k) identified a different origin for the image in Figure 2D and problems in supplemental figures. The screen identified the retraction label, a [linked publisher notice](https://doi.org/10.1038/s41598-024-56291-z) and a linked misconduct notice. **The pixels alone did not reveal the wrong sample identity.** This case needs external evidence.

Both papers informed development. They are demonstrations, not blind tests. The image routine uses only embedded raster pixels. The benchmark separately rescans the original PDFs without supplying XML or notice data and checks agreement with the cached coordinates. It also checks 20 seeded synthetic textures, 20 translated copies and 20 horizontally mirrored copies after JPEG compression. Both copies were located for each seed. The 20 unmodified controls produced zero matches. These simple fixtures cannot estimate sensitivity or specificity in the literature.

## Collection coverage

The [same 1,000 XML checksums](../compiler-1000/manifest.jsonl) were verified against the index. Of 5,722 raster objects, 3,292 were scanned across 377 PDFs. The image path excluded 2,066 small objects, 17 shared backgrounds and 347 other skipped objects. The numeric checks applied to at least one expression in 244 articles. An article without a suitable expression or usable image may have no relevant coverage.

The first development pass flagged 260 papers, including hatching patterns, repeated logos and nonstatistical uses of P. Filtering locally repeating textures, common artwork, repeated placements and ambiguous mathematical notation brought this to 104 papers with at least one signal. That count includes 16 linked corrections. It is not a count of fabricated studies. The cohort has no adjudicated labels. Legitimate repeated artwork, controls, rounding and extraction errors can still trigger checks.

## Reproduce

Use the [publisher PDF](https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0314544&type=printable) and [XML](https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0314544&type=manuscript) for PONE0314544. For PMC8521584 use the [publisher PDF](https://www.nature.com/articles/s41598-021-96351-2.pdf) and [PMC XML](https://pmc-oa-opendata.s3.amazonaws.com/PMC8521584.1/PMC8521584.1.xml). Use compiler.compile_bytes to create four archives named as in the measurements. The case benchmark rejects changed versions. Run the following in a private folder from the repository root with a fresh database path.

    python -m evidencedesk.cli facts build compiled --out papers.sqlite
    python -m tools.integrity_bench cases examples.sqlite --collection papers.sqlite

The [audit guide](../../docs/FACTS.md#check-a-paper-before-reading-it) explains how to check a single paper and inspect flags. No paper bytes are checked into the repository.
