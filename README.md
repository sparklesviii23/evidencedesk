<div align="center">

# EvidenceDesk

**A place where AI agents and people work through scientific evidence together.**

![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-2a7f86)
![MCP](https://img.shields.io/badge/MCP-32%20tools-2a7f86)
![Tests](https://img.shields.io/badge/tests-71%20passing-4f8a5b)
![License: MIT](https://img.shields.io/badge/license-MIT-d9a05b)

<img src="docs/images/observatory.jpg" alt="The Observatory by day: a painted hill with a domed observatory above a bright sea, with the question and three ways in: what was found, what needs checking, and how it got here" width="100%">

</div>

An agent such as Claude Code or Codex gets a research question. It searches the databases, reads the papers,
takes out the numbers with the exact sentence each came from, pools them, writes claims and says how certain each
one is. The page shows that work while it happens. A person opens anything, follows it back to the words in the
paper, and agrees, changes it or sends it back.

There is no assistant or chat inside. The agent is whichever one is connected. EvidenceDesk is what it works with:
search, storage, checks, statistics, figures, history and the picture of it all.

## The five places

| | |
|---|---|
| <img src="docs/images/observatory-night.jpg" alt="The Observatory at night, with lit windows and constellations"> | <img src="docs/images/archive.jpg" alt="The Archive at night with the list of papers"> |
| **Overview**, the Observatory. What was found, what waits to be checked, the question, the steps, the history and kept versions. Papers are stars; papers behind the same claim form a constellation. | **Papers**, the Archive. Searches, papers, full texts, duplicates, and the works many papers rest on. |
| <img src="docs/images/nucleus.jpg" alt="The Nucleus: claims as a glowing core with papers circling it above a calm sea"> | <img src="docs/images/laboratory.jpg" alt="The Laboratory with a pooled result, what-if switches and a forest plot"> |
| **Evidence**, the Nucleus. Claims at the core, the papers they rest on around them; a topic lights up its own. Gaps, readiness for use, and papers that may share patients. | **Numbers**, the Laboratory. Pooled results, what-if questions, risk of bias, things that do not add up, and how agents have done. |
| <img src="docs/images/studio.jpg" alt="The Studio at night with an evidence brief open"> | <img src="docs/images/trace.jpg" alt="A claim traced through results and papers to the quoted words"> |
| **Writing**, the Studio. Documents tied to the evidence, manuscripts checked sentence by sentence, and files to take away. | **Any claim, traced.** From the claim through result and paper to the sentence itself. |

The scenery answers to the work. A small craft flies for each agent at work, a window lights up when an
investigation is finished, clouds gather when more things do not add up, and the light follows the time of day.
A black cat lives there. `H` hides everything except the painting.

**Getting around.** Five buttons below lead to the five places, and the row above shows what is in the current one.
The button at the top left goes back one step and says where to. The name of the investigation opens the others.
The menu at the top right has the light, the settings and the keys. With a paper, claim or result open, `←` and `→`
go to the one before and after it. `⌘K` finds anything by name.

## Try it

Needed: macOS or Linux, Python 3.12 or 3.13, and [uv](https://docs.astral.sh/uv/) (or pip). R with `metafor` is
optional and re-runs the statistics as a second opinion. `tesseract` is optional and reads scanned PDFs.

```bash
git clone https://github.com/sparklesviii23/evidencedesk.git
cd evidencedesk
uv venv --python 3.13 .venv
uv pip install -e ".[dev]"
.venv/bin/evidencedesk example        # 41 published papers on nanopore sequencing in the clinic, about a minute
.venv/bin/evidencedesk serve          # http://127.0.0.1:8765
```

**The example.** The papers come from PubMed and Europe PMC when it loads; none are stored in this repository. They
were picked by hand, so it is not a systematic search. Agents read them. No person has confirmed any of it, and
every item is marked *proposed* until someone does. Nine papers were read from their abstracts only.

### Connect an agent

```bash
claude mcp add evidencedesk -- "$PWD/.venv/bin/evidencedesk-mcp"
```

Then ask it something, for example:

> Use EvidenceDesk. Can nanopore sequencing find the cause of sepsis straight from blood?

Codex and other MCP clients use the same command. Agents without MCP can use the shell
(`evidencedesk agent status 1`) or REST (`POST /api/agent/<tool>`).
The [agent guide](docs/AGENT_GUIDE.md) has the details.

## What is in it

**From question to evidence**
- Nine ready paths: treatment review, diagnostic accuracy, rapid, scoping and umbrella reviews, evidence gap map, claims library, bringing a review up to date, and checking a manuscript.
- One search question, translated for PubMed, Europe PMC, ClinicalTrials.gov, OpenAlex, Scopus, Embase, Web of Science and ScienceDirect. Every difference in translation is shown. Exports from other databases can be imported.
- Citation chasing in both directions, trial registry matching, works that many papers rest on, terms that are growing, how much each new search still adds, and searches that repeat every month.
- Screening by one or two people with agreement statistics. Agents propose, people decide.
- Open full texts from seven routes. Every attempt is logged.

**From papers to claims**
- A finding is the smallest unit: a number or statement, its exact passage, where it stands, and how it was obtained. Passages are looked up in the paper. Arithmetic is checked.
- Risk of bias with QUADAS-2, RoB 2, ROBINS-I, AMSTAR 2 and the JBI case series list.
- Claims have wording, certainty with reasons (GRADE), evidence for and against, and a line on what should *not* be said.
- Papers that may describe the same patients are pointed out, so that they are not counted twice.
- Things that do not add up are flagged: numbers that contradict each other, a claim stronger than its evidence, a retracted paper, a result that no longer matches its data. Each flag can be opened, put right or set aside.

**Statistics**
- Bivariate model for diagnostic accuracy, random effects with Hartung–Knapp, proportions, and group comparisons (SMD, MD, ROM).
- What if: leave out one study, high risk of bias, studies with the maker involved, or numbers read from a figure. The answer and its figure change at once.
- Forest, summary ROC, funnel, Baujat, leave-one-out, risk of bias, overlap, gap map, readiness, timeline and PRISMA figures. Marks in a figure open the study behind them. Export as SVG, PDF or PNG.
- Each result comes with R and Python scripts and its data, so it can be repeated elsewhere.

**Writing**
- White paper, manuscript, clinical brief, abstract, poster, slides, plain summary and response to reviewers. Numbers and citations in the text are live links to the evidence. If the evidence changes, the document says so.
- Checklists after PRISMA 2020, PRISMA-DTA, PRISMA-ScR, STARD and STROBE in plain words, and one for the use of AI. References as BibTeX or RIS. Export to Word, PowerPoint, LaTeX, HTML and Markdown.
- A manuscript can be read in. Each factual sentence is checked against the paper it cites, and reported statistics are recomputed.

**Keeping track**
- Every change is recorded with who made it, and most can be undone. Versions can be kept, compared, branched and restored.
- Several agents can work at once. Steps are claimed, notes are left for the next agent, and unfinished work can be picked up.
- One `.evidence` file holds a whole investigation, with a password if wanted. `evidencedesk exhibit` writes a read-only copy that opens in any browser and can be put on a website.

## Who decides

Agents add, link, compute and draft. What they add is a proposal. Screening decisions, findings, claims, certainty
and documents become confirmed only when a person agrees on the page. The tools for that are not available to
agents, and the token agents use for REST cannot approve anything.

Text from papers is handed to agents as material to read. Instructions found inside a paper are not to be followed,
and the tools say so.

## How it is built

```
   agents                                        people
   MCP · shell · REST                            the page (static/, plain JavaScript, WebGL2)
        \                                         /        ▲
         \_______________  service.py  __________/         │ live events
                               |                           │
   search, texts    findings, claims, certainty    ledger (every change, undo)
   duplicates       pooling, figures, documents    versions, plan, notes, jobs
                               |
                 SQLite and files in ~/.evidencedesk
```

The page, REST, shell and MCP call the same functions. Data lives in `~/.evidencedesk`; `EVIDENCEDESK_HOME` picks
another folder. An older database is copied before it is upgraded, and upgrades only add tables and columns.

The scenery is painted by code in [`tools/paint`](tools/paint) and moved by one shader. It rests when the window is
hidden and stands still when the system asks for reduced motion. Without WebGL the plain paintings are shown. A
library of 5,000 papers runs at 60 frames a second on an M4 Pro.

---

# Reference

## The query language (EDQL)

EDQL is written once and compiled to every enabled source. Full reference:
[docs/QUERY_LANGUAGE.md](docs/QUERY_LANGUAGE.md).

```
SOURCES ALL
PUBDATE 2015 TO *

TITLE_ABSTRACT(
  (ANGPTL3 OR "angiopoietin-like protein 3")
  AND
  (CRISPR OR "genome editing" OR "base editing" OR "prime editing")
)
OR TITLE_ABSTRACT(CTX310 OR "CTX-310")
```

Language features:

- **Boolean operators:** `AND`, `OR`, `NOT`, upper case only. Precedence is `NOT` > `AND` > `OR`, and mixing
  `AND`/`OR` without parentheses gives a warning.
- **Field scopes:** `TITLE`, `ABSTRACT`, `TITLE_ABSTRACT`, `ALL_FIELDS`, `AUTHOR`, `JOURNAL`, `KEYWORDS`.
- **Search terms:** phrases in double quotes, and trailing-`*` truncation (at least 3 leading characters).
- **Proximity:** `NEAR/n(a, b)`.
- **Controlled vocabulary:** `MESH(...)` and `EMTREE(...)` with `NOEXP`, `EXP` and `MAJOR`.
- **Directives:** `SOURCES ALL [EXCEPT ...]` and `PUBDATE from TO to`.

**Strict by design.** Adjacent terms without an operator, a lower-case `and` between terms, pure negation and
nested conflicting fields are all errors. Each error reports a line, column, the offending span and a hint:

```
line 9, col 28: Missing operator between 'ANGPTL3' and 'liver'
  AND TITLE_ABSTRACT(ANGPTL3 liver)
                             ^^^^^
  hint: Join clauses with AND / OR / NOT, or quote a multi-word phrase (e.g. "ANGPTL3 liver").
```

**Translation fidelity.** Every compiled native query is fully parenthesised, so platform precedence quirks
cannot change its meaning. Each difference from EDQL is labelled with a severity:

| Severity | Meaning | Effect |
|---|---|---|
| info | Cosmetic or tokenisation difference | None |
| semantic | Documented platform behaviour that cannot be switched off (stemming, what "all fields" covers) | Shown, does not block |
| approximation | Field scope or structure changes (for example, PubMed `[tiab]` also searches author keywords) | Source held in `awaiting_approval` until you approve it for this run |
| unsupported | No native construct exists (for example, proximity in OpenAlex) | Not run automatically. The native query is offered for manual run + import |

A unit test checks that every term appears in every compiled query, so no clause can be dropped silently.

The editor autocompletes operators, fields, source names, the protocol's PICOS terms, and live MeSH
descriptors inside `MESH("…`, using the NLM MeSH lookup API.

## Data sources

| Source | Access | Verification |
|---|---|---|
| PubMed (E-utilities) | API, optional key | Tested live. Large result sets are split into date slices to get past the 10k limit |
| Europe PMC | API | Tested live: search, abstracts, OA full-text XML, supplements |
| ClinicalTrials.gov v2 | API | Tested live, including posted results and adverse events |
| OpenAlex | API, free key recommended | Tested live (anonymous) |
| Crossref | API | Tested live: DOI metadata, licences, TDM links |
| Unpaywall | API, contact e-mail required | Tested live |
| PMC Cloud Service (AWS Open Data) | Public bucket | Tested live |
| NLM MeSH lookup | API | Tested live (autocomplete) |
| Scopus, ScienceDirect | Elsevier API key + institutional entitlement | Implemented from vendor docs, **not verified live** |
| Web of Science Starter | Clarivate API key | Implemented from vendor docs, **not verified live** |
| Embase | No public search API | Compiled Embase.com query, run by hand, then RIS import |
| Ovid, CENTRAL, CINAHL, ICTRP, conference portals | Vendor UI | Import route |

**Run behaviour.** Each source run stores the exact native query, its notes, approval state, reported and
retrieved counts, retries and errors. It also stores its pagination cursor after every page. A run interrupted
by a crash or restart resumes from that cursor. A shared HTTP client handles per-host rate limits, exponential
backoff and `Retry-After`. "Zero results" and "access failure" are distinct outcomes, so a failed source is
never reported as an empty one.

Problems found during live testing are written up in [docs/HANDOFF.md](docs/HANDOFF.md). One example:
ClinicalTrials.gov synonym expansion turns 66 trials into 1,365, so EDQL emits `EXPANSION[Term]`.

## Deduplication and studies

Records are deduplicated into reports in two steps:

1. **Identifiers:** DOI, PMID and PMCID, plus NCT for registry records. A shared DOI with dissimilar titles
   goes to the review queue instead of merging. This happens, for example, when many conference abstracts
   share one supplement-issue DOI.
2. **Cautious bibliographic matching.** A pair is merged automatically only when all of these hold:
   - normalised titles are near-identical (similarity ≥ 97)
   - the publication years are equal
   - the first-author surnames agree
   - the report kinds are compatible
   - no identifiers conflict

   A pair scoring 85–97, or any pair with a conflict, goes to the review queue.

Merges are events that can be undone. Registry records merge only with other registry records. An article that
cites an NCT number becomes a *study-link suggestion*, not a duplicate.

**Studies** are the unit of synthesis. Reports link to a study but are never merged into it. Report types
include journal article, preprint, conference abstract, registry entry and erratum. Each report keeps its own
content. **Cohort links** record overlapping populations and shared control groups, which the analysis uses to
prevent double counting.

## Screening

- Two stages: `title_abstract` and `full_text`. Each decision is include, exclude or unclear, against a named
  protocol criterion.
- Any number of independent reviewers per stage, with a configurable number required. Disagreements go to
  adjudication.
- Full-text exclusions need a reason from the protocol's reason list. The defaults cover wrong
  population/intervention/comparator/outcomes/design, duplicate publication, not primary research, full text
  unavailable, and similar cases.
- **Agent proposals** are stored apart from confirmed decisions and never count toward a final decision or the
  PRISMA numbers. When a proposal quotes a passage, the passage is checked against the stored source text and
  marked verified or not.
- Keyword-based prioritisation can order the queue so likely includes come first.

## Full-text retrieval

Routes are tried per report, and every attempt is logged with its route, URL, status and detail, success or
not:

| Route | What it fetches |
|---|---|
| `registry_record` | ClinicalTrials.gov record including posted results (structured JSON) |
| `pmc_cloud` | PMC Cloud Service: JATS XML / PDF / media of open-access articles and author manuscripts, with licence |
| `europepmc_xml` | Europe PMC open-access JATS XML |
| `europepmc_supplements` | Europe PMC supplementary-files bundle, kept as-is and unpacked |
| `unpaywall_pdf` | Unpaywall best open-access location |
| `openalex_pdf` | OpenAlex `best_oa_location.pdf_url` |
| `crossref_tdm` | Crossref text-mining links, **only** when the work carries an open (CC) licence |
| `manual_upload` | Files you upload yourself |

Only openly licensed or publicly permitted routes are automated, and paywalled publisher sites are never
scraped. Bot challenges are logged as `bot_blocked`. Retrieval runs as a background job with parallel workers.

Text is extracted into located segments from these formats:

- PDF, using PyMuPDF, with tesseract OCR as a fallback for scanned pages
- JATS XML
- registry JSON
- Office documents

When extraction fails, the failure is shown. A report is never silently treated as having no text.

## Extraction and meta-analysis

Extraction rows hold arm-level data such as outcome, time point, n, mean, SD/SE/CI and units. Rows are
*proposed* by an agent or a person and must be *verified* (optionally edited) or *rejected* by a reviewer.
Only verified rows enter the analysis.

The analysis plan is saved before pooling. It sets these options per analysis:

- outcome and its aliases
- time point
- effect measure: SMD (Hedges g), MD or ROM
- method: REML
- inference: Hartung–Knapp
- minimum number of studies
- shared-control handling

**Pre-pooling checks** flag:

- incompatible outcomes, units or time points
- the same study counted through several reports
- shared control groups, which are split or blocked
- overlapping cohorts

**Output:** an analysis-ready CSV plus a self-contained R script that uses
`metafor::rma(method="REML", test="knha")`. The script draws a forest plot and runs a leave-one-out
sensitivity analysis. If R is installed, EvidenceDesk runs the script and collects the results.

## PRISMA reporting

The PRISMA 2020 flow diagram and the PRISMA-S search appendix are generated from **one ledger**. Each source
is categorised as a database, a register or another method, such as citation chasing and manual additions.
Seven reconciliation identities are re-checked on every export. Examples: records must equal duplicates
removed plus records screened, and the excluded count must equal the sum of exclusion reasons. Any identity
that fails is reported.

The PRISMA-S appendix lists each source with its platform, exact native query, search date, approvals,
filters, alerts and the record counts per step.

## Evidence packet

The export bundles everything a second reviewer, an editor or an AI agent needs to check the review:

```
packet-<timestamp>/
  evidence_packet.pdf      searchable, numbered report sections, TOC page + PDF bookmarks
  evidence_packet.md       same sections, ready to paste into an agent
  manifest.json / .csv     report -> identifiers, source records, files, retrieval attempts, extraction status
  originals/RPT-n/         original PDFs, JATS XML, registry JSON, supplements (unchanged)
  text/RPT-n.txt           one text file per report
  prisma/                  prisma_flow.svg, prisma_s_appendix.md, prisma_counts.json, prisma_ledger.csv
  csv/                     records, reports, screening_decisions, fulltext_exclusions, risk_of_bias,
                           extraction, studies, cohort_links, fulltext_attempts
```

Each report section labels its content by kind:

- **VERIFIED:** confirmed decisions and verified extraction rows
- **PROPOSED:** agent suggestions
- **LOCATED:** passages found by keyword rules, quoted verbatim with their location, and marked as unverified
  pointers

A category with nothing found is marked `NOT FOUND in available text`. Before the export finishes, it is
scanned so that no stored secret can end up in it.

A small sample from a live run is in [examples/angptl3_live_run](examples/angptl3_live_run). It holds the
PRISMA diagram, ledger, counts, PRISMA-S appendix, manifest and the first 13 pages of the packet PDF.

## Recall benchmarking

If you already have a manually screened reference set, import it with `benchmark_import` and measure the
search with `benchmark_recall`. For each missed record, EvidenceDesk diagnoses why it was missed:

- `not_found_in_open_indexes`: the record is in neither Europe PMC nor OpenAlex. It is probably only in a
  licensed database, a conference portal or grey literature.
- `strategy_gap`: the query does not match the record's title, abstract or keywords. The diagnosis names the
  failing concept block and quotes related wording from the record.
- `insufficient_record_text`: the open metadata has no abstract, so the record may match only on full text or
  licensed index fields.
- `retrieval_gap`: the query matches the record text locally, but no enabled source returned it. Check index
  coverage, field mapping and the native query.
- `lookup_failed`: the record could not be looked up.

## Agent access

32 tools cover the whole path, and `op` reaches the other operations. Answers are short text, work is taken in
batches, and each answer ends with the likely next step. See [docs/AGENT_GUIDE.md](docs/AGENT_GUIDE.md).

## Keys and local access

- Keys for licensed databases go to the system keychain, or to a file only the user can read if there is none.
  They are set on the page or with `evidencedesk set-credential <source> <key>`, and are never shown to agents.
- The server listens on `127.0.0.1` only. Every call needs a token and a localhost `Host` header, so other web
  pages cannot reach it.
- What each database needs: [docs/CREDENTIALS.md](docs/CREDENTIALS.md).

## Command line

```bash
evidencedesk serve [--port 8765] [--no-browser]   # the page and REST
evidencedesk mcp                                  # MCP server on stdio (same as evidencedesk-mcp)
evidencedesk agent <tool> [json | arguments]      # any agent tool from a shell
evidencedesk example                              # load the worked example
evidencedesk pack REVIEW / open FILE              # one .evidence file out, or in
evidencedesk exhibit REVIEW --out DIR [--names]   # read-only copy for a website; reviewers' names only with --names
evidencedesk verify                               # recompute the checksums of the history
evidencedesk set-credential <source> <key> [--clear]
evidencedesk test-connections
evidencedesk token                                # token for agents over REST; it cannot approve
```

## Tests

```bash
.venv/bin/python -m pytest tests -q                              # 71 tests with invented papers, no network
.venv/bin/python tests/mcp_smoke.py                              # a real MCP client against a scratch copy
.venv/bin/python tests/e2e_workflow.py http://127.0.0.1:8765 1   # against a running server
```

Pooled results are compared with R `metafor` when it is installed. In the example they agree.

## Known limits

- Network meta-analysis, survival curves, qualitative synthesis and health-economic models are not built.
- Finding papers by meaning is a word search with several wordings, not a language model.
- How one paper speaks about another (agreeing or not) is recorded by agents. It is not worked out by itself.
- There is no sync service. An investigation moves as an `.evidence` file.
- Zotero, Overleaf and Obsidian are reached through files (RIS, BibTeX, LaTeX, Markdown).
- Scopus, ScienceDirect and Web of Science were not tested with real keys.
- Europe PMC can be slow with supplementary files. They are given 30 seconds, then skipped and noted.
- The decisions in [examples/angptl3_live_run](examples/angptl3_live_run) came from a test script and are not real judgements.

## Documentation

- [docs/AGENT_GUIDE.md](docs/AGENT_GUIDE.md): connecting an agent, the tools, what they take
- [docs/QUERY_LANGUAGE.md](docs/QUERY_LANGUAGE.md): the search language and what each database supports
- [docs/CREDENTIALS.md](docs/CREDENTIALS.md): what each source needs and where to get it
- [docs/HANDOFF.md](docs/HANDOFF.md): how the database connections were checked (version 0.1)

## License

MIT. See [LICENSE](LICENSE). The fonts Quicksand and Manrope are under the
[SIL Open Font License](evidencedesk/static/fonts/OFL.txt).
