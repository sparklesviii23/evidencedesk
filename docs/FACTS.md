# Query new measurements from a paper collection

`evidencedesk facts` builds an immutable SQLite snapshot from [compiled JATS XML](COMPILER.md). A new question can reuse the same table cells even when no agent has answered a similar question before.

## Build once

```bash
evidencedesk facts build DIR --out facts.sqlite
```

Use the directory from `evidencedesk compile`. To include a previous review's scientific caveats, add `--store papers.sqlite` with the path to its separate [evidence store](COMPILER.md#reuse-evidence-across-sessions). Inspect prior warnings with `evidencedesk facts notes facts.sqlite Q02`. Historical observations are linked to a question and its source checksums. They can discuss several papers. A title-only annotation requires a matching inventory. The tool keeps these observations separate from article text.

Keep the database and output files private. They contain source excerpts. Choose new output names. When the papers change, rebuild into another file. A snapshot stays usable without the XML files, but you need the original archives to check context. Review the build counts. The index skips non-XML sources and flags unusable tables. An omitted table or search miss cannot establish a zero result.

## Look up evidence offline

```bash
evidencedesk facts find facts.sqlite "cross-sectional" --kind limitation --limit 3
evidencedesk facts find facts.sqlite "associated" --kind relationship --limit 3
evidencedesk facts tables facts.sqlite "urban noise"
evidencedesk facts layout facts.sqlite PMC11666067:3
evidencedesk facts compare facts.sqlite PMC11666067:3 \
  --row GB --row RF --column "F1 Score / Test"
```

These examples use IDs from the [1,000-article study](../benchmarks/facts-1000/REPORT.md). In a regular review the paper ID may be a checksum. The number after the colon identifies the table in XML order. Check the printed label and caption. `compare` resolves exact labels first, then unique substrings. For two rows it returns the second value minus the first for each column. The example returns 0.818182 and 0.863636, a difference of 0.045454.

`find` retrieves sentences by literal text. The optional kinds `relationship`, `quantity` and `limitation` come from word and number patterns. A match can express negation or a hypothesis. Read the sentence and use `evidencedesk compiled DIR --ref REF` to inspect the source. These tags carry no assessment of causality or truth.

## Run a batch from code

Use a JSON list like the [study questions](../benchmarks/facts-1000/questions.json). Add an `expressions` list to each item or pass a separate [plan](../benchmarks/facts-1000/expressions.json) with `--plan`.

```json
[
  {
    "id": "test_f1",
    "sources": ["PMC11666067:3"],
    "question": "Compare test F1 for RF and GB.",
    "fields": ["RF", "GB", "RF minus GB"],
    "expressions": ["A2C6", "A6C6", "A2C6-A6C6"]
  }
]
```

```bash
evidencedesk facts run facts.sqlite questions.json --out answers.json
```

The letters A through Z refer to `sources` in order. `A2C6` addresses data row 2, column 6 of the first table. Use the numbering from `layout`, including label columns. Recheck addresses against each new snapshot. The tool expands merged cells and retains the original reference. Formulas support flat sums and differences, or one ratio of two cells. Model-generated plans cannot execute code, SQL or constants.

| Component | Meaning |
|---|---|
| `.main` or omitted | Leading value |
| `.spread` | Value following ±. Check the footnote for its meaning. |
| `.second` | Single parenthesized value. It may be a count, average or another statistic. |
| `.lo`, `.hi` | Endpoints printed together in parentheses or brackets. Verify the interval type. |

Results contain decimal strings, expressions, literal source cells, units when recognized, references, row context, table notes and warnings. Unreadable or invalid requests yield `null` with a reason or an explicit error. The tool refuses mismatched recognized units. Unrecognized units can be blank on both sides. Compatible labels alone cannot establish that two measurements are comparable.

Read `context` before relying on the calculation. It includes up to four candidate limitations per paper, citations, selected rows, historical warnings when available, and rule-based checks such as a coefficient outside its printed interval. Use `find` to look for further qualifications and verify the source. Rules can miss contradictory or differently worded results.

## Optionally translate English fields with Codex

```bash
evidencedesk facts run facts.sqlite questions.json --preview --out request.json
evidencedesk facts run facts.sqlite questions.json --model MODEL_ID --out planned.json
```

The preview writes the exact request locally. Only an explicit `--model` starts a signed-in Codex session. It receives the question, requested fields and numbered row and column labels for the tables you selected. Labels can themselves contain study data. Use this only when authorized to share those details. Check the generated `plan` against the labels. Reuse its JSON object with `--plan` to run it offline. Reading a result in another model consumes additional tokens.
