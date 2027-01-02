# Answering English measurement questions offline

On a Codex Cloud VM, Evidence Desk answered **100 of 100 development questions** in **1.43 seconds** with **zero model calls**. It passed **34 of 34 context checks**. On a further 20 free-form questions written after freezing the parser, it answered **15 correctly**, declined five and returned no incorrect numbers. A new paper or phrasing can still produce an error.

[Final measurements](summary.json) · [Development questions](questions.json) · [Cell audit](audit.csv) · [New free-form questions](holdout/questions.json) · [Free-form audit](holdout.csv) · [Usage guide](../../docs/FACTS.md#ask-in-english-offline)

## What the numbers mean

Each free-form input was a single English question. The parser received no article IDs, table numbers, row or column coordinates, answer fields or formulas. It searched a fresh index built from the same [1,000 full-text XML articles](../compiler-1000/manifest.jsonl). The VM verified all 1,000 checksums. The papers form the search space. Each answer uses a particular table, and the 100 questions target ten articles.

| Final VM run | Papers targeted | Correct | Declined | Wrong | Seconds |
|---|---:|---:|---:|---:|---:|
| Development questions | 10 | 100 | 0 | 0 | 1.43 |
| New free-form questions | 4 | 15 | 5 | 0 | 0.52 |
| First stress sample, unquoted labels | 242 | 827 | 173 | 0 | 4.47 |
| Same comparisons, quoted labels | 242 | 837 | 163 | 0 | 1.62 |
| Fresh stress sample, unquoted labels | 113 | 801 | 89 | 0 | 2.48 |
| Same fresh comparisons, quoted labels | 113 | 827 | 63 | 0 | 1.38 |

All 20 [negative controls](controls.json) elicited an abstention. They tested missing conditions, ambiguous groups, unsupported units, inequality-only cells, unwarranted inference and other requests the tool should decline. The five unanswered free-form questions count against the score. Their absence from the wrong-answer column gives no guarantee of future reliability.

The timed process imported the parser, opened the SQLite snapshot, built the topic vocabulary, interpreted questions, retrieved measurements, calculated answers, assembled context and wrote a private JSON file. The times are single runs on Python 3.13.5. They exclude preparing the corpus, building the database and scoring. The index held 151,234 candidate statements and 122,231 numeric components. Of 3,259 table wrappers, 3,076 were usable and 183 were skipped.

The parser uses ordinary local computation. It makes no language model requests and has no automatic fallback. The [runner](../../tools/semantic_bench.py) also installed a Python audit hook that would abort on socket or process launches. None occurred. Zero model tokens applies to the query process. Writing questions, building the software, having an agent read the returned text and synthesizing scientific conclusions have separate costs. The [previous model-assisted experiment](../facts-1000/REPORT.md) used different questions and supplied layouts, so it cannot give a paired token savings percentage for this study.

## Checks and limitations

The development set comprised 53 lookups and 47 calculations. It used articles outside the 30 previously chosen for detailed reading. I selected tractable tables, inspected the original XML and fixed the [key](key.json) and [input hashes](SHA256SUMS) before implementing the parser. The first local implementation answered 65 questions. I used its failures to improve the parser. This makes the 100-question set a development benchmark. The separate [20-question set](holdout/key.json) used four more papers outside both stress samples. I wrote it after freezing the English parser. Both sets were authored within this project and lack independent expert review.

The VM wrote answers before receiving the corresponding keys for grading. It had no previous answers or evidence-store annotations in its database. After reviewing unit labels I corrected a BMI label from kg to kg/m², rebuilt the index and replayed the tests in a separate directory. The final replay had the same values, expressions and abstentions. The VM audit and local replay of the scoring agreed byte for byte.

For the free-form sets, the [scorer](../../tools/semantic_results.py) requires exact decimal equality, the expected source, the ordered expression and the cited cells. For each correct answer it verifies the cell text both at its compiled reference and at the expected row and column in the original XML. It also checks the source checksum, table reference, headers, caption, footnotes and every indexed limitation candidate. Units have targeted regression tests and were reviewed separately. Blank units remain unresolved.

* All 112 distinct development cells and 20 further free-form cells resolved. The successful answers retained all 48 and 14 respective indexed qualification passages. The checks include cross-sectional design, limits on generalization, sampling method, measurement definitions and warnings against causal interpretation.
* The 34 development checks and eight additional checks are table-specific phrases in the returned context. Each phrase must be present in **every correct answer for that table**. Abstentions supply no evidence. Some checks concern context or generic cautions. A phrase match cannot establish that every scientific qualification in a paper has been found or understood.
* The myasthenia study's printed indirect-effect interval spans 0.05 to 0.10. The result gives a width of 0.05 alongside the authors' limitation on causal interpretation. The water sensor results preserve the reference method, concentration units, sample count and test footnote.
* The additional free-form run declined questions 5, 8, 11, 12 and 19. These involved group synonyms, sensitivity phrasing, overlapping pulse-rate tables, a median described in a footnote and an ambiguous accuracy column. It returned the unusual printed F1 score of 9.872% in question 18. Faithful extraction cannot establish that the source value is scientifically correct.

## Stress test and changes prompted by errors

The [generator](../../tools/semantic_stress.py) independently read the original XML. It required simple rectangular tables, distinct row labels, a unique column label and two different simple numeric literals. It excluded the 40 papers used in earlier detailed studies and this development set. The first sample took the 1,000 lowest deterministic hashes from 11,663 eligible adjacent-row subtractions. The fresh sample used all 890 remaining eligible cases after excluding every article selected for that first sample.

Both versions supply the exact article title and printed label wording in an English subtraction question. One puts quotation marks around labels. These pairs test a useful path for agents that know the printed labels. They are easier than unconstrained language in some ways and include ambiguous comparisons or incompatible units in others. Grading compares the decimal difference, source, ordered expression and both original literals. The stress tests do not independently grade scientific caveats.

The [first VM run](first.json) at commit `fbb2dcc` had 703 correct, 283 abstentions and 14 wrong unquoted results. Measurement names such as “Ratio” and “Sum of Squares” changed the operation. I gave explicit subtraction priority and added whole-label matching. The revised parser passed all 827 comparisons it attempted on that sample. I then ran the disjoint 890 cases and the new free-form questions without further changes to the English parser. For the fresh quoted cases, 28 abstentions involved multiple plausible tables, 28 involved incompatible units and seven involved unresolved labels.

## Reproduce the final run

From the repository root, use the compiled XML collection matching the manifest. Choose new private paths for all outputs. The generator and scorer need the study keys. The query runner needs only the prompts and database. To keep grading separate, copy just the prompt files to a clean test directory and return the output files to the grading directory.

```bash
set -eu
umask 077
mkdir inputs outputs reports
python -m evidencedesk.cli facts build compiled --out facts.sqlite
python -m tools.semantic_stress compiled inputs/stress
python -m tools.semantic_stress compiled inputs/fresh --fresh

run_questions() {
  python -m tools.semantic_bench facts.sqlite "$2" "outputs/$1.json" > "outputs/$1.run"
}
study=benchmarks/semantic-1000
run_questions questions "$study/questions.json"
run_questions controls "$study/controls.json"
run_questions holdout "$study/holdout/questions.json"
for mode in plain quoted; do
  run_questions "$mode" "inputs/stress/$mode.json"
  run_questions "fresh-$mode" "inputs/fresh/$mode.json"
done
python -m tools.semantic_results facts.sqlite compiled inputs outputs reports
```

The [summary](summary.json) includes input and output hashes and timings. Raw answers contain source excerpts and stay private. The CSV files contain numerical results, units and addresses only.
