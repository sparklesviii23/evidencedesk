# How much context did the science agents save?

A first pass using the Evidence Desk compiler answered **84 of 100 scored items**. The agents explicitly left 16 unanswered. Reopening the complete abstracts, results and tables for the five incomplete questions recovered every missing item. The combined workflow used **314,908 tokens**, saving **128,397 tokens (28.96%)** compared with 443,305 for full text.

These figures cover ten matched questions. Two additional whole-corpus queries had effectively identical costs with both approaches. This is a small, exploratory study of particular scientific tasks. It measures the answers to specific questions, without establishing lossless scientific reasoning.

[Every answer compared with its key](audit.csv) · [Tokens and scores per question](tasks.csv) · [Totals](totals.json) · [Questions](questions.json) · [Source checks](key.json) · [Frozen source manifest](../compiler-1000/manifest.jsonl)

## What ran

The Codex Cloud VM verified all 1,000 XML articles against the [previous benchmark](../compiler-1000/REPORT.md). It prepared separate raw XML files from the exact stored originals. The control paths read raw XML using ElementTree. The compiled paths used the typed views. Every paper was eligible for screening. The first nine questions focused on 20 unique papers selected by explicit title terms. The tenth asked for a census of all 1,000 titles. Two further tasks actually queried paragraph and table content across all 1,000 papers.

The VM ran retrieval, constructed model requests, executed query plans, held the records and scored answers. A signed-in Codex CLI 0.169.0 on the operator's Mac provided model access over a verified SSH session. No account credentials were placed on the VM. Model inference used the hosted service. There were 43 scored model calls with GPT-6.3-Astra at low reasoning effort. Each was an ephemeral, read-only session with a fresh empty working directory and no model-executed shell or search commands. Separate setup checks are excluded.

The first pass held the prompt, question, target studies and scoring constant and rotated the order of the three conditions. The agents received one evidence package each. The model chose the search predicates itself in the separate two-stage whole-corpus tasks.

## Actual Codex usage for ten matched questions

| Method | Input | Of which cached | Output | Total | Saved against full | Correct | Wrong | Unanswered |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Full readable text | 442,023 | 51,072 | 1,282 | 443,305 | — | 100 | 0 | 0 |
| Ordinary keyword search | 191,772 | 91,648 | 1,246 | 193,018 | 56.46% | 86 | 0 | 14 |
| Compiler, one pass | 191,047 | 79,744 | 1,217 | 192,264 | 56.63% | 84 | 0 | 16 |
| Compiler, reopen incomplete questions | 313,093 | 142,720 | 1,815 | 314,908 | 28.96% | 100 | 0 | 0 |

The last row includes the first compiler pass and five new model calls. The three first-pass arms used 30 calls in total. The expanded read cost 122,644 additional tokens. It exceeded the full-text cost on four individual questions, Q01, Q02, Q07 and Q08. Removing the title census, the nine article-level questions cost 397,974 tokens for full text and 296,346 for the two-pass workflow, a 25.54% saving at 90/90.

The compiler's first pass used 754 fewer tokens than ordinary keyword search and answered two fewer items. Both methods benefited from moving selection into code. This experiment provides no evidence that the first-pass compiler is generally superior to inexpensive keyword search. Only the compiler received the exploratory second pass. A second-pass keyword comparison remains untested.

### Why the earlier 96.81% did not carry over

The [earlier retrieval test](../compiler-1000/REPORT.md) compared a narrow search response against sending the entire collection. Here a realistic full-text agent first narrows the candidate list. It reads the full text of the selected papers, plus the 1,000 titles on the census question. It never received a 15.9-million-token prompt.

Codex reports input and output tokens including session overhead. The ten user prompts alone measured 279,987 tokens for full text, 29,722 for keyword search and 29,003 for one-pass compiled evidence using the separate o200k_base tokenizer. The wider reads increased the compiled prompt total to 70,025, a 74.99% reduction in user prompt size. Starting each fresh Codex session contributed approximately 16,200 additional input tokens beyond those estimated prompt counts. The reported totals include that overhead. Cached input is already part of input, and reasoning tokens are already part of output. Cache hits varied by run. These figures do not predict billing or credit consumption.

## What the agents missed

The compiler and keyword agents gave no incorrect nonempty answers on the 100 scored fields. They had been told to return null when evidence was missing. The first compiler pass left out all the following source values. Inspection of the actual excerpts confirmed the key numbers were absent.

| Question | Full | Keyword | Compiler | After reopening | Missing from the first compiler answer |
|---|---:|---:|---:|---:|---|
| Q01 · Knee surgery | 10 | 8 | 8 | 10 | Timing subgroup sizes of 216 and 262 |
| Q02 · Prediction models | 10 | 6 | 6 | 10 | Abstract bootstrap AUC 0.928, test and external AUROCs 0.9022 and 0.8242, decrease of 0.0780 |
| Q03 · Solar cells | 10 | 10 | 10 | 10 | None |
| Q04 · Ecological measurement | 10 | 5 | 10 | 10 | None. Keyword search missed the abundance threshold and several scale-specific regression results |
| Q05 · Detection limits | 10 | 10 | 10 | 10 | None |
| Q06 · Domain shift | 10 | 9 | 8 | 10 | Intermediate plant detection AP50 of 71.9 and final AP of 65.4 |
| Q07 · Mediation and moderation | 10 | 8 | 7 | 10 | Coefficients −4.938 and −4.196, signed difference −0.742 |
| Q08 · Within-group improvements | 10 | 10 | 5 | 10 | Four pain means at baseline and week eight, plus the difference in reductions of 0.90 |
| Q09 · Eligibility and denominators | 10 | 10 | 10 | 10 | None |
| Q10 · All-title screen | 10 | 10 | 10 | 10 | None |

Two examples illustrate scientific risks that a score can hide.

- In [PMC11754242](https://pmc.ncbi.nlm.nih.gov/articles/PMC11754242/) the abstract gives 0.928 for a bootstrap AUC while the main text gives 0.864. Both short methods returned the latter and left the former blank. The wider read exposed the discrepancy. Reporting a single value without checking both sections would conceal it.
- In [PMC11639462](https://pmc.ncbi.nlm.nih.gov/articles/PMC11639462/) the abstract and comparison narrative give the bird detection numbers used in the key. Table 4 lists slightly different values for the row labeled YOLOv8n-bird. The full answer and the wider read both flagged the difference. The short compiler answer returned the keyed metrics without that caveat. The scoring rubric did not reward identifying that discrepancy.

The free-text explanations were retained for review. Only the ten explicit fields per question were scored. Matching all 100 fields cannot establish that every qualification was preserved. All three methods listed the expected 20 article IDs. The two shorter methods also listed a generic corpus marker on Q09.

## Two additional agent-directed queries across all 1,000 articles

For each question an agent chose a structured query, the VM evaluated it over the corpus, and a fresh model call interpreted the group counts. Both methods offered equivalent fields through a restricted language. The control used native XML tags and the compiler used named nodes. Before scoring, the VM checked that all source-level flags matched across the two representations.

| Question | Source-level result | Raw XML | Compiled |
|---|---|---:|---:|
| C1 · How much does paragraph-only searching miss? | 144 papers matched the 95% confidence interval rule in paragraphs, 71 in table cells and 53 in both. Paragraph-only search missed 18 of 71 table-positive papers (25.4%). | 10/10 | 10/10 |
| C2 · How reliable is a title screen? | 20 papers had both a randomization term and an NCT number in paragraphs. Nine lacked the randomization term in their title (45%). This is a lexical proxy for reporting. | 10/10 | 10/10 |
| Total reported tokens | Four calls per method | 66,300 | 66,318 |

The compiler used 18 extra tokens on these tasks. Once a program computes the same aggregates directly from XML, the model receives nearly identical inputs. The result supports running counts and comparisons in code whenever feasible.

Across all 12 questions, full text plus raw XML queries used 509,605 tokens. The two-pass compiler plus compiled queries used 381,226 tokens, saving **128,379 tokens (25.19%)** at 120/120 scored fields for both approaches. The main and whole-corpus tasks have different designs, so the separate comparisons above are more informative.

## How to interpret and repeat the study

- The corpus contains 1,000 versioned XML articles. PDFs, external supplements, figures that require vision and OCR accuracy were outside the agent comparison. Questions were written from inspection of this corpus. Each first-pass condition ran once per question. Numerical fields within a question are dependent, particularly derived differences. The sample is too small to estimate general scientific accuracy.
- The [question set](questions.json) and [key](key.json) were set before the first answers. No key was sent to the models. Numbers were scored within 0.000001 absolute tolerance. Category strings were trimmed and compared without regard to case. Null counted as unanswered. Answers and model-reported usage are available in [first-pass records](answers.jsonl), [second reads](recheck.jsonl) and [whole-corpus records](census.jsonl).
- The full-text control used normalized XML text. Both short methods received the beginning of the abstract and lexical ranking using only the question with a shared 5,400-character ceiling per paper. The keyword control used overlapping plain-text windows. The compiler used section-aware paragraphs, captions, headers, rows and notes. These selectors are benchmark code. They are separate from the earlier fixed statistics rule.
- The second read was designed after observing the omissions. It reopened complete abstracts, results and findings sections, and tables with headers and notes for every matched paper on a question containing any null. It filled only the missing fields. No key was used to decide which items to retry. A confidently wrong answer would survive this policy. The separate fallback_replay entry in [totals](totals.json) is a counterfactual using previously observed full-text answers on incomplete questions. It is excluded from all measured totals.
- The complete experiment used 1,083,849 reported tokens across 43 calls, counting every control and retry exactly once. Execution logs matched all local response hashes and usage records. The VM also rebuilt the original prompts and checked them against their saved hashes.

### Offline scoring

From the repository root, recompute the comparison tables from the saved model outputs without making any new calls.

```bash
python -m tools.agent_results
```

### Fresh model run

A fresh run consumes Codex usage and can produce different answers. Copy the repository and the 1,000 verified XML archives to a private VM directory. The expected filenames are `compiled/PMC*.xml.edc`. The control reads separate XML files restored by the preparation command. Use a fresh directory for new model calls. Reusing the same directory resumes saved sessions.

On the VM install the project dependencies and prepare the sources.

```bash
umask 077
python -m tools.agent_study prepare
```

On the signed-in operator machine use a working SSH alias, a trusted VM directory, the benchmark dependency and the same model if available. The remote Python environment must have Evidence Desk dependencies installed. The client sends model responses only through the SSH session. Substitute the host and directory for your setup.

```bash
umask 077
python -m pip install -e '.[benchmark]'
for driver in "agent_study run" "agent_census" "agent_recheck"
do
  python -m tools.agent_client --model gpt-6.3-astra --log ./private-events -- \
    ssh -T my-cloud-vm "cd /workspace/my-study && python3 -m tools.$driver"
done
```

Inspect the VM files `runs/graded.jsonl`, `census/graded.jsonl` and `recheck/graded.jsonl`. In a separate checkout, copy them to this directory as `answers.jsonl`, `census.jsonl` and `recheck.jsonl` respectively before rescoring. Preserve the original measurements for comparison.
