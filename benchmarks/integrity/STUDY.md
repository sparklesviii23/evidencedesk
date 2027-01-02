# Screening data and figures together

The [local command](../../docs/FACTS.md#check-supplementary-files) turns observations into checkable relationships. First establish which readings or images the paper presents as distinct. Then trace any repeated structure back to the methods, raw observations and panel labels. Only a reviewer with the relevant records can resolve the origin of a match.

These are development examples based on prior reports. Case selection, window sizes and checks were informed by the examples. They cannot establish accuracy on unseen papers. The [measured JSON](study-results.json) includes file hashes, counts, selected locations, fitted coefficients and offsets. Neither audit called a model. Times are single runs on a local Mac and exclude downloads.

## Metformin and PEN2

Use the [article and supplementary files](https://pmc.ncbi.nlm.nih.gov/articles/PMC8891018/) and [publisher source data](https://www.nature.com/articles/s41586-022-04431-8). Here each numbered file corresponds to the MOESM number. The PDF is the PMC version. Scan a folder containing the PDF, JATS XML, 18 figure JPEGs and all 20 supplementary files.

    evidencedesk facts study ./pen2 --factor 1.39388133 --out pen2.json

The run took **30.96 seconds** for 40 distinct files, including 78 sheets with 22,440 numeric cells and 219 PDF pages. It skipped one duplicate PDF and two ancillary files. MuPDF reported two color profile warnings. The figures come from published representations, without access to the original microscopy records.

The multiplier was suggested in advance. The scanner finds alignments without using that value, then tests it separately to six decimal places.

| Source | Target | Observation |
| --- | --- | --- |
| 10.xlsx, ED Fig. 1q, A10–A12 and A14–A18 | 12.xlsx, ED Fig. 3c, L4–L11 | 8 of 8 match after scaling and rounding. A13 is skipped. |
| 10.xlsx, ED Fig. 1q, A4–A9 | 12.xlsx, ED Fig. 3c, K23–K28 | 6 of 6 match using the same operation. |
| 10.xlsx, ED Fig. 1q, B4–B30 | 17.xlsx, ED Fig. 8f, B4–B30 | 27 nearly proportional observations. The least-squares multiplier through the origin is 1.05854455736. Maximum absolute residual is 1.00133 × 10⁻⁷. The span of the ratios is 6.52153 × 10⁻⁷. |
| 7.xlsx, Fig. 1a, B4–B6 | 12.xlsx, ED Fig. 3c, B4–B6 | All three numeric values coincide in order. |

On page 45, image object 698, the blue channel links Extended Data Figure 14a at 4 h and 14h labelled saline + NAC in MEFs. The displacement is about 628 pixels right and 2,792 down. Across 169 accepted local patches the median correlation is 0.9633. Green features give a similar displacement with 16 patches. The patches may overlap. The count is not a sample size. No tested simulation pattern matched this bundle.

## A separate test of a reported seed

For [the 2026 study of protein cages](https://www.nature.com/articles/s41586-026-10464-0), use just the [source workbook](https://static-content.springer.com/esm/art%3A10.1038%2Fs41586-026-10464-0/MediaObjects/41586_2026_10464_MOESM6_ESM.xlsx). The [public reproduction](https://github.com/Metascience-Observatory-Reproductions/Nature-2026-PMC13412984-10.1038--s41586-026-10464-0-cage-particle-sizes) suggested seed 42. We used a different split calculation. This workbook-only test does not determine whether an analysis was disclosed or appropriate.

    evidencedesk facts study Figs2-4.xlsx --out cages.json

In **1.55 seconds**, the default seed list found three blocks on `Fig2d_cone-angle_size` using NumPy RandomState(42). All 53,289 numeric cells contributed to coverage. The rounded test considered 362 candidate starts with 44 templates and performed four fits. Of 248 scale matches, 239 were monotone and counted separately. The nine others have not been adjudicated.

For integer runs with at least 60 rows, the first 32 observations must correlate at least 0.92 with the start of a standard normal sequence. Take the remaining run from the candidate start, capped at 2,048 rows. For length N generate 2N standard normal values. Fit a constant and weights on the first and second N values to the first two thirds of the rows using least squares. Round predictions to the nearest integer with ties to even. Both parts require correlation of at least 0.97 and at least 75% of the final third must be within one unit. If a candidate fails, try shorter successful lengths from the same sheet, seed and engine. This recovered the third block, which has 13 more integers after the matching portion.

| Cells | Rows fitted | Later rows | Exact | Within one, including exact | Later correlation |
| --- | ---: | ---: | ---: | ---: | ---: |
| D328–D477 | 100 | 50 | 46 | 49 | 0.9963 |
| E169–E318 | 100 | 50 | 49 | 50 | 0.9998 |
| F109–F258 | 100 | 50 | 28 | 46 | 0.9971 |
| Total | 300 | 150 | 123 | 145 | |

Later rows were excluded from fitting coefficients. The patterns were known during development and the candidates were selected using the data. A blinded study would require different papers, fixed rules and adjudicated examples, including properly disclosed simulations. No match here is a probability of fabrication. The [earlier cases](REPORT.md) show how a wrong sample label can escape image analysis entirely.
