# What the evidence store saved

Two independent runs from empty stores answered **100/100 fields** in one call each. They used **36,070** and **36,180** tokens. Both addressed all ten items on the separate [scientific caveat checklist](caveats.json). Reopening a completed store returned the identical answers, qualifications and source references with **zero model calls**.

The two-run mean fell from 72,793.5 tokens in the [previous single-thread study](../persistent-1000/REPORT.md) to 36,125 here, a **50.37% reduction**. The first new run saved 36,762 tokens (50.48%) against the earlier first run, 88.55% against the original compiler with retries and 91.86% against reading the selected complete papers.

[Field-by-field audit](audit.csv) · [Measured totals](summary.json) · [First final run](measured.json) · [Independent repeat](confirmed.json) · [Usage guide](../../docs/COMPILER.md#reuse-evidence-across-sessions)

## What ran

The Codex Cloud VM verified 1,000 XML articles from the [frozen manifest](../compiler-1000/manifest.jsonl). It screened all titles, selected 20 unique articles for nine detailed questions and computed disjoint title counts for the tenth. The two additional queries below examined content across all 1,000 papers. The model never received all 1,000 full texts.

The VM selected evidence, built requests, persisted validated responses, reopened the databases and scored the records. The operator's signed-in Codex CLI 0.169.0 connected over verified SSH for hosted inference. Credentials stayed on the Mac. All runs used GPT-6.3-Astra at low reasoning effort. Each new call had an independent read-only thread and a short scientific review brief. The VM received the reference key only after generation. The questions, filters and original [scoring key](../agents-1000/key.json) stayed fixed.

| Workflow | Calls | Input | Cached within input | Output | Total | Field score |
|---|---:|---:|---:|---:|---:|---:|
| Previous single thread, first run | 2 | 70,831 | 29,311 | 2,001 | 72,832 | 100/100 |
| Previous single thread, repeat | 2 | 70,743 | 29,313 | 2,012 | 72,755 | 100/100 |
| [Store with targeted follow-ups](cold.json) | 3 | 51,875 | 0 | 3,965 | 55,840 | 100/100 |
| [Same settings, fresh store](repeat.json) | 3 | 51,873 | 3,840 | 3,996 | 55,869 | 100/100 |
| [Store with measurement checks](measured.json) | 1 | 32,496 | 3,840 | 3,574 | 36,070 | 100/100 |
| [Final settings, fresh store](confirmed.json) | 1 | 32,498 | 0 | 3,682 | 36,180 | 100/100 |
| Identical completed batch reopened | 0 | 0 | 0 | 0 | 0 | 100/100 reused |

The first two rows are previously recorded controls. Token totals include cached input and reasoning once. Prices and local compute are outside the comparison. Zero tokens on reopening means the command made no model requests. It still checked local files. Sending the results to another agent would consume tokens.

## Why the first pass mattered

The initial store design sent 106 blocks and resolved 94 fields. Each follow-up used a fresh context with the original question, known values, missing fields and new evidence. Thirteen blocks resolved three more fields. Fifteen additional blocks resolved the last three. SQLite kept the full responses and earlier qualifications through both follow-ups.

The remaining gaps concerned a species-abundance definition and gas sensor measurements. The final settings also look for threshold definitions and paragraphs reporting several values in the requested unit family. They ask the reader to spell out limits on statistical interpretation. This brought the first request to 112 blocks, adding 2,216 newly submitted tokens and eliminating both follow-up calls. The store alone cannot account for all the savings. Retrieval, instructions, prior context and number of calls all changed.

## Did scientific caveats survive?

The previous study exposed two discrepancies that a correct field score could conceal. Both final runs stated both sides of each discrepancy, including the source locations. The replay checks the values against those source blocks, tests for the paired numbers and node references in the model's warnings, and checks that every recorded warning and explanation survives the merge.

| Source | First location | Other location |
|---|---|---|
| PMC11754242, bootstrap ROC AUC | Abstract node 173 reports **0.928** | Results node 1313 reports **0.864** |
| PMC11639462, bird detector precision, recall, mAP@0.5 and mAP@0.5:0.95 | Abstract 136 and comparison text 1457 report **94.6, 89.4, 94.8, 70.4%** | Table 4 row 3301 reports **94.7, 89.9, 94.9, 70.5%** |

I also reviewed the final explanations and caveats against the checklist written before the first live run. This qualitative review used the same ten questions. It is separate from the automated field score and has no independent second reviewer.

| Question | Qualification present in both final runs |
|---|---|
| Q01 | Timing was observational. Shorter stays cannot establish a causal functional advantage. |
| Q02 | Internal validation limits transportability. The two bootstrap AUCs disagree. |
| Q03 | Simulated cells and fabricated tandems provide different performance evidence. |
| Q04 | Herbarium identification errors cannot be assigned directly to online records. |
| Q05 | The areal limit depends on density. It cannot be ranked directly against gas mixing ratios. |
| Q06 | Evaluation domains differ. The narrative and table disagree on all four bird metrics. |
| Q07 | Cross-sectional relationships cannot establish temporal direction or causal mediation. |
| Q08 | Within-arm improvements do not establish between-arm superiority. |
| Q09 | The protocol and survey are excluded. Nonsignificance alone cannot prove noninferiority. |
| Q10 | Title keywords cannot establish trial completion or independent patient enrollment. |

The first three-call attempt scored 100/100 yet omitted the specific Q09 warning about nonsignificance. The two final runs made 34 and 36 caveat statements. These counts include overlapping observations, and the wording and additional qualifications vary. The checklist covers known risks. It cannot establish exhaustive scientific fidelity. A confident error can remain in the store until a new reading is requested. The settings were refined on these same papers, so a held-out study is still needed for a general accuracy claim.

## Whole-corpus queries

A separate [two-call check](counts.json) planned both queries and interpreted their grouped counts in independent contexts. The VM compared the flags for every article against independently parsed raw XML. Paragraph-only searching missed 18 of 71 papers with confidence intervals in table cells. Nine of 20 papers matching the randomization and registration-number rule in paragraphs lacked a randomization term in their title.

These queries achieved **20/20 in 14,754 tokens**, down 33.10% from 22,054. Combining this check with the first final run gives **120/120 in 50,824 tokens**, down 46.44% from 94,886. The ten new scored calls across all four main runs and the two corpus calls used 198,713 tokens in total. A small synthetic setup check is excluded.

## Verify and reproduce

Run the first command in the repository root to verify the recorded totals, field scores and preservation of the warnings. The second requires the original `PMC*.xml.edc` archives, replays all main requests from the source papers and saves a private store from the first final run. Both commands work offline. Omit `--keep-store` to verify without exporting. Use a new filename.

```bash
python -m tools.store_results
python -m tools.store_results --compiled /path/to/compiled --keep-store /private/papers.sqlite
evidencedesk read-batch /path/to/compiled benchmarks/persistent-1000/batch.json \
  --model gpt-6.3-astra --store /private/papers.sqlite --preview --out /private/check.json
```

For live replication, follow the [previous VM preparation steps](../persistent-1000/REPORT.md#verify-or-repeat) in a private checkout. Use new run directories. These commands start live model sessions.

```bash
python -m tools.reader_client --independent --model gpt-6.3-astra --log private-measured -- \
  ssh -T "$host" "cd '$work' && python3 -m tools.store_bench measured --measurements"
python -m tools.reader_client --independent --model gpt-6.3-astra --log private-counts -- \
  ssh -T "$host" "cd '$work' && python3 -m tools.reader_census counts --independent"
```

Repeat the first command with separate log and run paths for the independent repeat. Omit `--measurements` in the study driver to reproduce the earlier three-call configuration. The regular `read-batch --store` command enables measurement checks by default. On the VM, use `python3 -m tools.reader_census counts --independent --replay` to verify the saved corpus calls against both representations.
