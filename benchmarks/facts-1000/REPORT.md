# New questions on the 1,000-paper snapshot

Evidence Desk answered **100/100 numeric fields with zero model calls** when given structured questions. Two fresh Codex agents translated the same English questions into calculations. Those runs used **10,276 and 10,374 tokens**, each scored 100/100, and returned the same values, source references and qualifications as the structured run. All three passed ten predefined caveat checks.

[English questions](questions.json) · [Local expressions](expressions.json) · [Reference values](key.json) · [Field audit](audit.csv) · [Caveat checklist](caveats.json) · [Usage and coverage](summary.json) · [Using the tool](../../docs/FACTS.md)

## What zero means here

| Route | Calls | Input | Output | Total | Fields | Caveat checks |
|---|---:|---:|---:|---:|---:|---:|
| Local index construction | 0 | 0 | 0 | 0 | — | — |
| New structured calculations | 0 | 0 | 0 | 0 | 100/100 | 10/10 |
| [English to expressions](live.json) | 1 | 9,565 | 711 | 10,276 | 100/100 | 10/10 |
| [New independent session](repeat.json) | 1 | 9,563 | 811 | 10,374 | 100/100 | 10/10 |

These are model tokens inside the measured workflow. A structured request already specifies source cells and operations. A caller has to supply that information. The fresh English runs each received ten questions with explicit field lists and numbered table layouts. The model chose the cells and arithmetic. Code retrieved values, calculated answers, attached context and checked for inconsistencies. Source discovery, benchmark design, writing the structured requests and consuming the resulting JSON in another agent are outside the counts.

The two live runs together used 20,650 tokens including all reported input and output. Neither reported cached input. The [previous reader](../store-1000/REPORT.md) answered different questions. Dividing these totals by the earlier totals would mix retrieval gains with a change in task difficulty.

## Study design

The Codex Cloud VM verified the original XML checksums of the same [1,000 articles](../compiler-1000/manifest.jsonl). I selected ten articles outside the twenty used for detailed reading in the previous study. I chose tables suitable for quantitative comparison, read the original XML independently of the index and fixed the questions, numerical key and caveat checklist before running the live planners. These choices favor tabular questions. This is a development benchmark, with no independent expert adjudication.

The VM indexed all articles before the questions ran. It received no previous answers or evidence store for the live tests. The answer key, caveat checklist and structured expressions were withheld from the live planners. Each planner used GPT-6.3-Astra at low reasoning effort in a fresh read-only session via the operator's signed-in Codex CLI over verified SSH. Account credentials stayed on the Mac. The VM handled retrieval, calculation, storage and grading. The original scorer accepts absolute numeric errors up to 0.000001.

The index contains 151,234 candidate statements and 122,231 numeric table components. It marked 51,390 sentences with relationship cues and 4,267 with possible limitations. Categories overlap. The grid parser handled 3,076 of 3,259 table wrappers and reported 183 gaps. These included irregular grids, missing headers and wrappers without a single readable table. Repeated cells and distinct parts of a printed measurement count separately. The counts do not represent validated independent scientific claims.

## What the questions tested

All 66 distinct cited cells resolved to the original printed text. The following interpretations summarize the calculations and context. Each caveat check looks for specific evidence, source notes or a rule-based warning. The checks do not grade the completeness of an open-ended scientific explanation.

| ID | Finding from the printed values | Qualification retained |
|---|---|---|
| F01 | The pilot's rounded gait means give changes of +0.05 and −0.07 m/s. The reported change row gives −0.05 and +0.08. | Change direction, rounding, sample size and the SD footnote matter. |
| F02 | Regular follow-up was 65.3% in South and 39.4% in North. The difference is 25.9 percentage points. | Subtracting marginal interval bounds cannot supply a confidence interval for that difference. |
| F03 | The AF1%RAC-2 contrast was +1 MPa at 28 days and −4 MPa at 90 days. | Mix labels and ages stay attached. The contrast alone cannot identify the cause. |
| F04 | Adding P-2BTh-F changed leading PCE by 0.14 points and average PCE by 0.04 points. | The footnote identifies the parenthesized PCE as an average over ten devices. |
| F05 | RF minus GB F1 was +0.045454 on test data and −0.001884 on training data. | The ranking reverses. These splits cannot establish external generalization. |
| F06 | The RF advantage over the neural network was 0.100 for pitted scab and 0.047 for yield per meter. | These are selected configurations. Each preprocessing row remains attached. |
| F07 | Total minus the two reported pore components left 0 and 0.001 cm³/g. | Rounding can leave a residual. An additional pore class cannot be inferred. |
| F08 | BET area fell 18.88 m²/g from undoped ZnS to 2% Ni. The biochar contrast was +30 m²/g. | Shared units across materials do not make their performance comparable. Pore diameter remains in Å. |
| F09 | The three specific indirect paths sum to 0.121. Total minus direct minus indirect leaves −0.001. | Retain path definitions and the rounding residual. Cross-sectional mediation cannot identify causal direction. |
| F10 | The subjective and utilization coefficients lie 0.2054 and 0.0562 above their printed upper limits. | The tool flagged all four queried coefficient rows. Verify scales and standardization before interpreting the intervals. |

On the Mac I linked the previous review only after the fresh benchmark. All 34 prior caveat texts were recovered under their original question IDs, including the conflicting bootstrap and bird-detection metrics. Retaining those warnings is distinct from independently discovering them again.

## Checks beyond the curated questions

Two literal screens compared indexed matches to an independent parse of the original XML, paper by paper. Both agreed on every article.

| Locations searched | First term | Second term | Both | Neither |
|---|---:|---:|---:|---:|
| Article paragraphs | cross-sectional · 123 | self-reported · 67 | 26 | 836 |
| Table captions | baseline · 44 | regression · 58 | 8 | 906 |

These counts measure wording. They cannot establish study design or methodological quality.

A separate [stress test](stress.json) excluded all 30 detailed-study papers. An independent XML parser found 30,963 candidate subtractions of adjacent unequal decimal cells in regular tables. A deterministic hash selected 1,000 across 548 tables and 336 articles before consulting the fact index. **979 matched both original cell literals and arithmetic, 21 were unresolved and zero returned an incorrect number.** All abstentions came from inconsistent or missing unit labels. For example, a patellar ratio and a displacement in millimeters share a column. This test measures literal extraction and arithmetic. Adjacent rows can still describe scientifically unrelated quantities, especially where neither unit is recognized.

## Repeat the checks

From the repository root, use a private directory of `PMC*.xml.edc` files from the original manifest. The following commands run offline. The scorer reconstructs the live prompts and checks the recorded plans, tokens, outputs, caveats, references and two corpus screens. It regenerates `audit.csv` and `summary.json`.

```bash
evidencedesk facts build compiled --out facts.sqlite
evidencedesk facts run facts.sqlite benchmarks/facts-1000/questions.json \
  --plan benchmarks/facts-1000/expressions.json --out answers.json
python -m tools.fact_results facts.sqlite compiled
python -m tools.fact_stress facts.sqlite compiled --out stress.json
```

For a new live run, install the benchmark extra on the signed-in operator machine. Have a trusted VM checkout and the built database ready. Set `host` and `work` to its verified SSH destination and private checkout. The command starts a model session. Use fresh directory names for a repeat.

```bash
python -m tools.reader_client --independent --model gpt-6.3-astra --log private-live -- \
  ssh -T "$host" "cd '$work' && python3 -m tools.fact_bench facts.sqlite live"
```

The VM writes `live/record.json`, `live/answers.json` and a per-turn file. Run `python -m tools.fact_bench facts.sqlite live --replay` there to verify that run without another model call. For a new paired grade, place copies of both records under `live.json` and `repeat.json` in this benchmark folder in a separate checkout.
