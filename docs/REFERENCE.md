# Reference

The details behind the [README](../README.md): how searches are translated, what each database gives, how duplicates
are settled, how papers are screened and read, and what the exports contain.

- [The query language (EDQL)](#the-query-language-edql)
- [Data sources](#data-sources)
- [Deduplication and studies](#deduplication-and-studies)
- [Screening](#screening)
- [Full-text retrieval](#full-text-retrieval)
- [Extraction and meta-analysis](#extraction-and-meta-analysis)
- [PRISMA reporting](#prisma-reporting)
- [Evidence packet](#evidence-packet)
- [Recall benchmarking](#recall-benchmarking)
- [Agent access](#agent-access)
- [Keys and local access](#keys-and-local-access)
- [Command line](#command-line)

## The query language (EDQL)

EDQL is written once and compiled to every enabled source. Full reference:
[QUERY_LANGUAGE.md](QUERY_LANGUAGE.md).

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
| approximation | Field scope or structure changes (for example, PubMed `[tiab]` also searches author keywords) | Source held in `awaiting_approval` until a person approves it for this run |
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

Problems found during live testing are written up in [HANDOFF.md](HANDOFF.md). One example:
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
| `manual_upload` | Files uploaded by hand |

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

A small sample from a live run is in [examples/angptl3_live_run](../examples/angptl3_live_run). It holds the
PRISMA diagram, ledger, counts, PRISMA-S appendix, manifest and the first 13 pages of the packet PDF.

## Recall benchmarking

A reference set that was already screened by hand can be imported with `benchmark_import`, and the search
measured with `benchmark_recall`. For each missed record, EvidenceDesk diagnoses why it was missed:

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

34 tools cover the whole path, and `op` reaches the other operations. Answers are short text, work is taken in
batches, and each answer ends with the likely next step. See [AGENT_GUIDE.md](AGENT_GUIDE.md).

See [Paper search and cloud storage](PAPERS.md) for the reader profile, automatic registry checks, web intake, VM execution and encrypted backups. [Retrieval tests](PAPER_TESTS.md) cover cost and limitations.

## Keys and local access

- Keys for licensed databases go to the system keychain, or to a file only the user can read if there is none.
  They are set on the page or with `evidencedesk set-credential <source> <key>`, and are never shown to agents.
- The server listens on `127.0.0.1` only. Every call needs a token and a localhost `Host` header, so other web
  pages cannot reach it.
- What each database needs: [CREDENTIALS.md](CREDENTIALS.md).

## Command line

The [paper compiler guide](COMPILER.md) covers offline snapshots, private attachments, node types and packet formats.

```bash
evidencedesk serve [--port 8765] [--no-browser]   # the page and REST
evidencedesk mcp                                  # MCP server on stdio (same as evidencedesk-mcp)
evidencedesk agent <tool> [json | arguments]      # any agent tool from a shell
evidencedesk compile REVIEW --out DIR             # compile attachments to a new private directory
evidencedesk compiled DIR --phrase TEXT           # search with counts and a limit
evidencedesk compiled DIR --packets --all --tables  # XML statistics mentions and matching tables
evidencedesk read-batch DIR questions.json --preview --out preview.json  # inspect the initial request offline
evidencedesk read-batch DIR questions.json --out answers.json  # send selected XML evidence to Codex
evidencedesk read-batch DIR questions.json --store papers.sqlite --out next.json  # resume or reuse stored evidence
evidencedesk facts build DIR --out facts.sqlite   # local index of XML statements and table measurements
evidencedesk facts tables facts.sqlite TERM       # discover tables by article title or table caption
evidencedesk facts layout facts.sqlite PAPER:1    # numbered labels for the first table
evidencedesk facts run facts.sqlite questions.json --plan plan.json --out results.json
evidencedesk restore-source FILE.edc --out FILE   # verify and recover the original bytes
evidencedesk example                              # load the worked example
evidencedesk pack REVIEW / open FILE              # one .evidence file out, or in
evidencedesk exhibit REVIEW --out DIR [--names]   # read-only copy for a website; reviewers' names only with --names
evidencedesk verify                               # recompute the checksums of the history
evidencedesk set-credential <source> <key> [--clear]
evidencedesk test-connections
evidencedesk token                                # token for agents over REST; it cannot approve
```
