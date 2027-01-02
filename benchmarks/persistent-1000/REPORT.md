# Reading related questions in one Codex thread

The first live run recovered **100 of 100 fields using 72,832 tokens**, saving 242,076 tokens (76.87%) against the earlier compiler workflow. A fresh thread with the same settings recovered the same 100 fields using 72,755 tokens. Both needed two turns. A smaller evidence budget required a third turn and raised the total to 110,150.

[Every scored field and the turn that supplied it](audit.csv) · [Per-turn usage](summary.json) · [Questions for the CLI](batch.json) · [Reading guide](../../docs/COMPILER.md#read-a-batch-in-one-codex-thread)

## What we compared

The Codex Cloud VM checked the same [1,000 article identifiers and XML checksums](../compiler-1000/manifest.jsonl) used in the [previous study](../agents-1000/REPORT.md). Nine questions selected 20 unique papers by title for detailed reading. The tenth screened all 1,000 titles. Two additional queries below examined text and tables across the corpus.

The first two rows reuse recorded control runs. The other three are new runs with one fresh thread each. The model was GPT-6.3-Astra at low reasoning effort throughout. We kept the [scientific questions](../agents-1000/questions.json), source filters and [reference answers](../agents-1000/key.json) fixed. The VM received the reference key for scoring after generation. Each question had ten graded fields. The original scorer accepts numeric values within 0.000001 and case-insensitive category matches. A blank is an abstention.

| Workflow | Calls | Input | Cached within input | Output | Total | Correct | Wrong | Blank |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Earlier full text | 10 | 442,023 | 51,072 | 1,282 | 443,305 | 100 | 0 | 0 |
| Earlier compiler with retries | 15 | 313,093 | 142,720 | 1,815 | 314,908 | 100 | 0 | 0 |
| [Persistent reader](first.json) | 2 | 70,831 | 29,311 | 2,001 | **72,832** | 100 | 0 | 0 |
| [Independent repeat](repeat.json) | 2 | 70,743 | 29,313 | 2,012 | **72,755** | 100 | 0 | 0 |
| [Smaller evidence allowance](lean.json) | 3 | 107,569 | 63,354 | 2,581 | **110,150** | 100 | 0 | 0 |

Totals count all reported input and output, including cached input and reasoning tokens once. They measure model use. Pricing, local processing and setup checks are outside these totals. The first run saved 370,473 tokens (83.57%) against full text. It combined batching, a smaller fixed session context, different passage ranking, title aggregation in code and targeted follow-ups. This comparison cannot isolate the effect of persistence alone.

## Where the savings came from

The first turn shared 91 blocks across 20 papers. The program sent counts for disjoint title matches so the model could combine them without reading 1,000 titles. The reader saved 84 answers, then requested 16 remaining fields from five papers. It sent 50 new blocks with no repeated block references. The repeat requested 48 new blocks for the same fields. Table headings can recur to preserve the meaning of each row.

| First run | New prompt tokens¹ | Reported tokens this turn | Correct so far | Still missing |
|---|---:|---:|---:|---:|
| Initial evidence | 19,015 | 30,801 | 84 | 16 |
| Targeted follow-up | 10,710 | 42,031 | 100 | 0 |

¹ The separate `o200k_base` count covers only newly submitted text. The second call included 29,311 cached input tokens from the existing thread.

| Question | Fields recovered in the follow-up |
|---|---|
| Q01 | Two subgroup sizes for physical therapy timing |
| Q02 | Two external comparison AUROCs and their difference |
| Q05 | Four gas detection limits and a ratio |
| Q08 | Four pain means and the difference in reductions |
| Q09 | The hip trial's noninferiority margin |

The default evidence allowances were 3,800 characters per source initially and 6,800 on the first follow-up. Reducing them to 2,600 and 4,800 lowered first-turn usage to 25,625 tokens. It also left 27 blanks. Three gas detection fields remained unresolved after the second turn. The third call added 44,339 tokens, including 39,319 cached. The smaller allowance used **51.24% more tokens overall** than the first default run.

## What the score missed

The score covers the prespecified fields. It leaves free-text explanations ungraded. In Q02 both default runs noticed that a paper's abstract and main text disagreed on bootstrap AUC (0.928 versus 0.864). The final explanations shifted to the other study and omitted the warning. The CLI now keeps `earlier_reasons` alongside the latest interpretation, derived locally from the saved turn history. This adds no model calls. Neither default explanation for Q06 mentioned the [previously documented difference](../agents-1000/REPORT.md) between the bird detector's abstract and table.

The reader reopens blanks only. A confident mistake stays filled. These two repeats establish performance on this fixed set, with no guarantee that a new question will surface every important qualifier.

## Separate full-corpus checks

In a [fourth thread](counts.json) the agent planned both original queries. The VM ran them, compared every article's flags against independently parsed raw XML, then sent grouped counts for interpretation. The reconstructed counts matched the earlier controls.

- A paragraph-only rule missed 18 of 71 papers with a 95% confidence interval match in table cells.
- Of 20 articles with both a randomization term and an NCT number in paragraphs, nine lacked a randomization term in their title.

The agent recovered **20/20 fields using 22,054 tokens** across two calls. The earlier compiled queries used 66,318 tokens. That saves 44,264 (66.75%). Combining the first default run and these two checks gives **120/120 in 94,886 tokens**, down 75.11% from 381,226. Including the independent repeat and smaller-budget trial, all nine new scored calls together used 277,791 tokens.

## Verify or repeat

The VM handled retrieval, orchestration, execution of structured queries and grading. Codex CLI 0.169.0 on the operator's Mac provided access to hosted inference over verified SSH. Sign-in credentials stayed on the Mac. Each thread ran from an empty temporary directory with read-only settings. No model-issued commands were needed.

From the repository root, recompute the audit and totals offline. With a private copy of the frozen archives, the second command also rebuilds all seven main prompts, verifies their hashes and checks that replaying the recorded answers reproduces the evidence references and results.

The study driver reads in frozen manifest order. A regular `read-batch` preview on a folder of archives without a review manifest reads in filename order. On the local copy it selected the same 20 papers in a different order. Use the study driver for an exact prompt comparison.

```bash
python -m tools.reader_results
python -m tools.reader_results --compiled /path/to/compiled
```

For a fresh run, put the frozen `PMC*.xml.edc` files in `compiled/` on a trusted VM in a private checkout. Run `python3 -m tools.agent_study prepare` there to recover and verify the raw XML for the additional checks. Install the `benchmark` extra on the signed-in operator machine. Set `host` and `work` to the verified SSH destination and private checkout. Use new output paths for each run. These commands start live model sessions.

```bash
python -m tools.reader_client --model gpt-6.3-astra --log private-first -- \
  ssh -T "$host" "cd '$work' && python3 -m tools.reader_bench first"
python -m tools.reader_client --model gpt-6.3-astra --log private-repeat -- \
  ssh -T "$host" "cd '$work' && python3 -m tools.reader_bench repeat"
python -m tools.reader_client --model gpt-6.3-astra --log private-lean -- \
  ssh -T "$host" "cd '$work' && python3 -m tools.reader_bench lean --initial 2600 --followup 4800"
python -m tools.reader_client --model gpt-6.3-astra --log private-counts -- \
  ssh -T "$host" "cd '$work' && python3 -m tools.reader_census counts"
```

For each run, the VM writes `record.json` and private per-turn files in the chosen directory. To regrade new results, use a separate checkout with the four records named `first.json`, `repeat.json`, `lean.json` and `counts.json` in this benchmark folder. Run `python -m tools.reader_results` there. Append `--replay` to the original VM driver command to reconstruct requests from its own saved turn files without a model session. The recorded reader source digests reflect the version at inference. The final CLI and formatting changes preserved the measured prompts in replay.
