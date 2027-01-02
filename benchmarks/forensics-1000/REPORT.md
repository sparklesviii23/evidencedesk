# Shared data and figures across 1,000 papers

Evidence Desk found **one shared repository accession**, five recurring benchmark names and **49 groups of matching images**. Review of the images found 48 groups of publishing graphics or dates and one shared trial flowchart template. No candidate showed a duplicated experimental photograph. No qualifying series of reported measurements matched across papers.

The [VM output](results.json) contains the source digests, controls, measurements, group members and locations. [Review labels](review.json) are separate, keyed by group ID. Screening ran on a Codex Cloud Linux VM with **zero model calls and zero model tokens**. A Python audit hook blocked outbound socket connections, DNS lookups, datagrams and subprocess launches during the benchmark. Source acquisition and subsequent human-readable review were separate. An agent reading the results still spends context.

## What overlapped

Two studies identify the same 198-patient breast cancer cohort, [GSE7390](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE7390). [One analysis](https://link.springer.com/article/10.1186/s13059-024-03264-0) used a version ordered along a computed trajectory. [Another](https://www.frontiersin.org/journals/immunology/articles/10.3389/fimmu.2024.1485123/full) included it among 14 cohorts. Check the participant overlap before treating these observations as independent. Both papers disclose the source.

The name screen found ImageNet in 16 papers, COCO in five and Cityscapes, Fashion-MNIST and MNIST in two each. These 27 mentions span 21 papers. A name can refer to an evaluation convention, pretrained weights or earlier work. Reading the source passages confirmed two examples of shared benchmark use. The [segmentation study](https://www.mdpi.com/1424-8220/24/6/1879) and the [color discrimination study](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2024.1415958/full) both used Cityscapes. A [classification study](https://pmc.ncbi.nlm.nih.gov/articles/PMC11108166/) and an [optical network study](https://www.nature.com/articles/s41586-024-07687-4) both used MNIST. These checks do not establish which individual examples overlap.

| Image rule | Groups | Visual review |
| --- | ---: | --- |
| Exact decoded pixels | 37 | Page artwork, license badges, dates and journal graphics. One CC BY graphic occurred in 228 papers. |
| Similar whole image | 10 | Date strips and publisher wordmarks. Some dates differ. |
| Aligned regions | 2 | An Elsevier logo and a participant-flow template |

Across 335 papers, 45 groups met the automated layout criteria. The other four were three Nature Portfolio wordmark matches and the flow diagrams in [a spinal injury trial](https://doi.org/10.7759/cureus.57686) and [a multiple sclerosis study](https://doi.org/10.3390/jcm13195845), both on PDF page four. The charts report 48 and 18 randomized participants respectively. The template is shared. The counts differ. Exact groups were reviewed using a representative for each identical raster and both images were inspected for each other comparison. Group counts include separate comparisons between variants of one graphic.

## Coverage and timing

The run used the [original manifest](../compiler-1000/manifest.jsonl) with the same 1,000 article IDs. Every original XML and PDF checksum matched. The frozen archive had 400 PDFs. The benchmark added 369 verified PDFs from the same PMC versions. Large downloads and transport errors left 231 articles on the figure-file path. For those, the VM verified 2,474 linked assets. There were 125 additional XML references to GIF files missing from the downloaded media. Ten articles in this set had no such image files. No paper was replaced.

| What the screen could inspect | Count |
| --- | ---: |
| PDFs and pages | 769 PDFs, 11,730 pages |
| Image fingerprints | 8,799 PDF rasters and 2,152 linked assets in 947 papers |
| Images with usable local features | 6,273 |
| Candidate whole-image and local comparisons | 1,911 and 686 |
| XML tables parsed | 3,076 of 3,259 |
| Numeric body cells parsed | 101,728 |
| Ordered six-value windows | 37,466 from 570 papers |
| Runs eligible for reordered matching | 3,606 |

The initial image extraction and comparison took 548.29 seconds using an earlier development pass. The final run took 117.25 seconds reusing verified fingerprints, rebuilding the table and dataset indexes, and running all comparisons again. During development the numerical rules changed and the perceptual candidate search was broadened. These times describe different passes. They exclude acquisition and the test fixtures. Looking up counts for all 1,000 papers on one open connection took a median of **27.547 ms** over seven trials. The private SQLite file is 131,850,240 bytes.

The PDF reader emitted color-profile warnings on some inputs. The screen misses small, masked, flat or oversized rasters, vector-only images, files it cannot decode and transformations that fail its similarity checks. It compares eligible values from published XML tables. It does not include raw participant data or a systematic collection of supplementary workbooks. A missing signal gives no assurance of independence or authenticity. See the [rules and limits](../../docs/FACTS.md#check-for-reuse-across-papers).

## Controls

Each of 20 synthetic sets contained a random texture and numeric vector, an exact copy, a mirrored JPEG with scaled values, a cropped JPEG with reordered values, and an unrelated control. The original four-band image search missed one mirrored fixture. Splitting the same 64 bits into six bands recovered that case. The final version detected 20 of 20 for each of the six rules and no matches in the 20 unrelated controls. The fixtures informed development. They cannot estimate error rates in real papers, which have no independent gold labels here.

## Reproduce the checks

Start with the [compiled archive](../compiler-1000/REPORT.md) and copy the original manifest to a private working directory as `manifest.jsonl`. Use a separate `together` folder containing the original 1,400 archives. Select rows whose PMCID occurs in `source_check.extra_pdfs` in the measured JSON into `pdfs.jsonl`. Place rows without a frozen PDF and outside that set in `media-rows.jsonl`. Keep all three manifests in original order.

```bash
python -m tools.forensic_pdfs pdfs.jsonl together > additional.jsonl
python -m tools.forensic_figures media-rows.jsonl together figures > media.jsonl
python -m tools.forensic_bench together figures study.sqlite > run.json
python -m tools.forensic_bench together figures next.sqlite --previous study.sqlite > repeat.json
evidencedesk facts reuse next.sqlite --focus
evidencedesk facts reuse next.sqlite --rule overlapping-image
```

Only the acquisition commands require network access. Compare the entire `source_check` object with the saved one before comparing findings. Repositories can change, and unavailable files can prevent an exact replay. Keep the downloaded papers, images and indexes private.
