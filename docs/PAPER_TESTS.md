# What an agent has to read

An agent can burn tokens on the same results at several steps. A database returns duplicates, a website includes menus and references, and a second agent starts over. A full table may be needed for one question and useless for the next. Small answers also have a failure mode. If an excerpt omits the denominator, comparator or negation, it can mislead.

The [paper workflow](PAPERS.md) puts PDF extraction, indexing, matching, registry lookups and quote resolution in ordinary code. Use it to narrow a question, then inspect the context that matters. Save a proposal and hand it off so the next agent can check the same source. The program does not decide which study to believe.

## Reproduce the measurements

Run from the editable checkout with the development dependencies installed.

```sh
uv pip install tiktoken
.venv/bin/python tests/bench_papers.py
.venv/bin/python tests/bench_papers.py --web
```

Both runs use a fresh temporary workspace. The first run uses generated PDFs. The optional second run also downloads one public HTML article. [tiktoken](https://github.com/openai/tiktoken) may download its encoding on first use. Counts use `o200k_base` on the returned strings, including headers and source locations. No model is called. These counts exclude prompts, tool protocol overhead, model reasoning, final answers and costs for external services. They cannot predict a bill.

### Three lookups in a public article

The [arXiv HTML version of Lost in the Middle](https://arxiv.org/html/2307.03172v3) yielded 10,703 tokens of extracted text once. The test seeks the query count, the format of generated identifiers and the distractor retrieval system. Search inputs and expected strings are visible in [the benchmark](../tests/bench_papers.py).

| Approach | Calls | Expected strings found | Total returned tokens |
| --- | ---: | ---: | ---: |
| `read` in the known report, first keyword as regex | 3 | 3/3 | 2,636 |
| `find` across the review | 3 | 3/3 | 1,032 |
| `paper` across the review, including one expansion | 4 | 3/3 | 608 |

`paper` returned 41% fewer tokens than `find` here. The first hit for the query count named the dataset. The next sentence gave the number, so the benchmark asked for adjacent passages using the first hit's reference. The test uses a known answer to trigger that extra call. In practice the agent has to recognize when context is missing. Finding a string does not test scientific reasoning or recall across a field.

### Six lookups in six generated PDFs

Each eight-page PDF contains a different measurement among repeated calibration terms. The test requires the correct gauge name and value together. The targeted reading baseline already knows which PDF to open.

| Approach | Expected strings found | Total returned tokens |
| --- | ---: | ---: |
| Whole text of each known PDF once | 6/6 | 19,783 |
| `read` in the known report, exact regex | 6/6 | 1,405 |
| `find` across the review, default | 0/6 | 5,378 |
| `find` across the review, one hit | 0/6 | 236 |
| `paper` across the review, default | 6/6 | 570 |
| `paper` across the review, one hit | 6/6 | 570 |

This is a stress test of repeated language on long pages. The original search often matched a title or a generic mention early on a page. A small response by itself was a poor measure of success. The indexed lookup requires the keywords together in one short block. That can miss terms spanning blocks. Use synonyms, a broader search or the source section when appropriate.

### Batching and selecting sentences

The same six generated PDFs were searched for the same six measurements. Each method recovered all six expected strings. The single keyword call used `query="gauge recorded"` and a large enough budget to return all hits. The template used `select="gauge recorded {n} mm"`. It assumes the wording and unit are known.

| Approach | Calls | Argument tokens | Reply tokens | Median local time |
| --- | ---: | ---: | ---: | ---: |
| One keyword lookup per measurement | 6 | 94 | 570 | 2.45 ms |
| One keyword lookup for all measurements | 1 | 21 | 510 | 0.61 ms |
| One template for all measurements | 1 | 20 | 234 | 0.74 ms |

Selecting sentences reduced reply tokens by 54% compared with the single keyword call. The six separate calls used 664 tokens of arguments and replies combined, compared with 254 for the template. The timing covers ten repetitions of each method on a warm local index, with registry networking off. It excludes PDF extraction, model latency and network transport. The template does extra work to filter the hits. It does not always improve execution time.

The [Python interface](PAPERS.md#use-the-numbers-locally) also produced the six expected decimal values, 13 through 18, with source references. An ordinary Python program can process these without a model call. Passing a value to a model still consumes context.

As a separate wording-specific check on the public arXiv article, `select="{n} queries"` found the expected count in one 66-token reply. This single lookup does not test the other two public article questions.

### MCP overhead

A live MCP client enumerated 34 tools in the normal profile and one in `mcp --reader`. Compact JSON containing each tool's name, description and input schema measured 4,021 and 194 tokens respectively with the optional selection argument. Clients can cache or defer schemas, so this is a payload measurement. The reader client also retrieved a page-specific measurement remotely over SSH.

## Verification notes

- The original 84 tests passed on macOS and on a Codex Cloud Linux x86-64 VM. With the new selection tests, 89 tests passed on macOS. The test suite uses invented records and mocked external responses.
- A separate live Crossref check used the [original record with an incoming retraction](https://api.crossref.org/works/10.1021/am300292v) and the [original record with a correction](https://api.crossref.org/works/10.1088/1361-6595/aaebdb). An intentionally incorrect local title triggered a third, independent warning. The mismatch was introduced in the test fixture.
- The direct importer fetched two public arXiv pages. Repeated URLs used saved extracts. The optional Firecrawl path was tested with a simulated provider response.
- Both live transfers below ran from the VM using temporary access. Each backup included one generated three-page PDF and a proposed measurement with a verified passage on page 2. The tests used `--texts all` for the invented document and a new random password for the test run. File sizes vary between runs.

| Live storage | Encrypted bytes | Restored as new review | Page 2 match | Verified proposal | History check |
| --- | ---: | --- | --- | --- | --- |
| Google Drive | 4,673 | Yes | Passed | Passed | Passed |
| OneDrive | 4,672 | Yes | Passed | Passed | Passed |

Both temporary storage folders were removed and checked for absence. The temporary credentials were removed from the VM and the temporary Microsoft configuration was deleted locally. No account IDs, access tokens, private review files or machine-specific connection profiles are needed to run the unit tests.
