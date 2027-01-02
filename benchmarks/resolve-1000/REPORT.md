# Resolving ambiguous English questions on 1,000 papers

**93/100 on first exposure to the last set.** The previous parser got 75 right. The frozen resolver declined seven questions and returned no incorrect numbers. It passed 28 of 29 selected context checks. After inspecting the errors and revising the tool, the same 100 questions scored 100/100 with 29/29 checks. Each run used zero model calls.

[Measurements](summary.json) · [Per-question audit](audit.csv) · [Set A](questions.json) · [Set B](fresh/questions.json) · [Set C](holdout/questions.json) · [Controls](controls.json)

## First exposure

Each set was written after freezing its resolver. Changes made after A informed B, and changes after B informed C. The baseline was the same original parser throughout. A declined question earns zero points.

| Set | Target papers | Baseline correct | Resolver correct | Wrong | Declined | Context checks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 15 | 64 | 81 | 3 | 16 | 46/48 |
| B | 10 | 84 | 84 | 0 | 16 | 32/36 |
| C | 10 | 75 | 93 | 0 | 7 | 28/29 |
| Total | 35 | 223 | 258 | 3 | 39 | 106/113 |

* In A, “combined” in a study description triggered addition three times. For question 5 the result was 124.2 kg instead of a difference of 3.2 kg. The resolver now separates study wording from arithmetic.
* In B, a table dedicated to one condition competed with a table comparing several conditions. The resolver now checks column conditions and retains related results. For question 94 the requested table reports 1.50% and a comparison table reports 1.63%. The score uses the requested table.
* In C, five declines involved overlapping labels such as “Rank” and “Average rank” or related model names. Two involved “used” and “followed”. The resolver now checks complete short labels and recognizes those word forms.
* The remaining context miss in C was a training-time limitation in an author response to reviewers. The original index skipped correspondence. Rebuilding the index brings in tagged author comments with separate citations. A reviewer statement quoted in a reply may not express the authors' position.

## Replay after fixes

| Set | Correct | Wrong | Declined | Context checks | Distinct cited cells | VM seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 96 | 0 | 4 | 48/48 | 111 | 2.121 |
| B | 100 | 0 | 0 | 36/36 | 120 | 1.356 |
| C | 100 | 0 | 0 | 29/29 | 93 | 1.905 |

All four declines in A (36, 37, 38, 40) omitted the data split. For example, the temporal network's F1 was **94.1% in training** and **89.6% in evaluation**. The tool returned two independently cited interpretations per question and left the main answer empty. The [additional key](conditions.json) was added after discovering the ambiguity. All eight readings were verified separately and earn no extra points.

B49 uses the intact leading 82.94 in a cell with an unclosed parenthesis. Two other entries in its column confirm the notation. The result of subtracting 82.58 is 0.36 on the printed scale. The source needs review. The tool retains the damaged literal and warning and leaves the scale open.

The replay also declined all 20 new and 20 earlier negative controls. It answered 100/100 earlier development questions and 20/20 earlier held-out questions. These are regression checks. No new blind set followed the replay.

## What was measured

* A Codex Cloud VM running Python 3.13.5 indexed the same [1,000 XML articles](../compiler-1000/manifest.jsonl). The audit verified each original XML hash against the manifest and snapshot. There were 3,076 usable tables and 183 skipped tables. The coding agent that implemented the resolver selected tractable measurements from 35 distinct papers outside the previous question sets and wrote 300 distinct English prompts. The tool searched the full index. These are table lookups and calculations, with repeated questions per paper. They do not measure unrestricted scientific reasoning or coverage across all 1,000 papers.
* Each inference process received a read-only database and question strings. The keys were kept off the VM during inference. The answers and timing files were saved before grading. The [runner](../../tools/semantic_bench.py) blocks Python socket and process-launch events. No such events were observed. Local Python and SQLite perform the work without a model. Zero tokens applies to inference. Writing questions, building the tool and having another model read its answers are outside that count. Times include loading the parser and writing results, excluding index construction and grading.
* The [grader](../../tools/resolution_results.py) requires the correct source table, ordered cell expression and numeric value. It checks literal cells against original XML and compiled citations. Units are reported separately and were not graded. The unit field is blank on 190 of 296 single answers, including counts, ranks, dimensionless results and unresolved scales. Consult the labels and methods before interpreting the numbers.
* A context check requires a preselected phrase in every correct response for the target table. A table with no correct response earns no checks. Some phrases identify headers, populations or generic cautions. The audit also compares the article checksum, table reference, caption, headers, notes and all indexed limitation candidates. It verifies citations for extracted author comments. This measures retention of specific context, with no independent expert adjudication or guarantee that all scientific qualifications were found.
* The [scores](summary.json) identify the original parser as `previous` and the three frozen versions as `resolved` for A, `final` for B and `current` for C. The replay stages are `release` for label fixes, `provenance` for author replies and `units` for the final measurement handling. Each run records the parser, prompt and answer hashes. The local replay reproduced all 460 final responses and the local and VM grading files matched byte for byte.

## Reproduce the final replay

Use the repository root, an empty private output directory and the same compiled XML archives named by PMCID. The private answers contain excerpts. Only the aggregate scores and cell addresses are checked in alongside the questions and keys.

```bash
set -eu
umask 077
B=benchmarks/resolve-1000
S=benchmarks/semantic-1000
G=runs/units
mkdir -p "$G"
python -m evidencedesk.cli facts build compiled --out measurements.sqlite
for name in questions controls fresh holdout old-questions old-controls old-holdout; do
  case "$name" in
    questions|controls) prompts=$B/$name.json ;;
    fresh|holdout) prompts=$B/$name/questions.json ;;
    old-holdout) prompts=$S/holdout/questions.json ;;
    *) prompts=$S/${name#old-}.json ;;
  esac
  python -m tools.semantic_bench measurements.sqlite "$prompts" "$G/$name.json" > "$G/$name.run"
done
python -m tools.resolution_results measurements.sqlite compiled runs reports --versions units
```
