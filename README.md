<div align="center">

<img src="docs/images/hero.webp" width="100%" alt="EvidenceDesk, a desk for scientific evidence. A painted hill at night, with a lit observatory above a sea, a city of thin towers on the horizon, a person in a scarf and a black cat.">

<br>

A painted place where AI agents work through research papers and people check what they find.<br>
Every number leads back to the sentence it came from.

<br>

[The places](#places) &nbsp;·&nbsp; [Searching](#search) &nbsp;·&nbsp; [Claims](#claims) &nbsp;·&nbsp; [Numbers](#numbers) &nbsp;·&nbsp; [Writing](#writing) &nbsp;·&nbsp; [Agents](#agents) &nbsp;·&nbsp; [History](#history) &nbsp;·&nbsp; [Files](#files) &nbsp;·&nbsp; [Running it](#start) &nbsp;·&nbsp; [Keys](#keys)

<br>

<img src="docs/images/trace.jpg" width="94%" alt="A claim about lung infection on the left, joined by lines to the results it rests on, the papers those came from, and the quoted sentences on the right.">

<sub>One claim, followed back: to its results, to the papers, to the words themselves.</sub>

</div>

<br>

An agent such as Claude Code or Codex gets a research question. It searches the databases, reads the papers, takes out the numbers with the exact sentence each came from, pools them, writes claims and says how certain each one is. The page shows that work while it happens. A person opens anything, agrees, changes it or sends it back.

There is no assistant or chat inside. The agent is whichever one is connected.

<br>

<a id="places"></a>
<img src="docs/images/head-places.webp" width="100%" alt="The five places">

Each part of the work has its own place. The light follows the time of day.

<table>
<tr>
<td colspan="2" valign="top">
<img src="docs/images/place-observatory.webp" width="100%" alt="The Observatory by day, a domed building on a green hill above a bright sea"><br>
<b>Overview</b>, the Observatory<br>
<sub>What was found, what waits to be checked, the question, the steps and the history. At night, papers are stars, and papers behind the same claim form a constellation.</sub>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<img src="docs/images/place-archive.webp" width="100%" alt="The Archive at dusk, a long hall of bookshelves with a stream on either side"><br>
<b>Papers</b>, the Archive<br>
<sub>Searches, papers, full texts, duplicates, and the works many papers rest on.</sub>
</td>
<td width="50%" valign="top">
<img src="docs/images/place-nucleus.webp" width="100%" alt="The Nucleus at dusk, a glowing atom above a calm sea with stepping stones"><br>
<b>Evidence</b>, the Nucleus<br>
<sub>Claims are the glowing core. The papers they rest on go around them.</sub>
</td>
</tr>
<tr>
<td valign="top">
<img src="docs/images/place-laboratory.webp" width="100%" alt="The Laboratory by day, a glass room with flasks and a brass model of an atom"><br>
<b>Numbers</b>, the Laboratory<br>
<sub>Pooled results, what-if questions, risk of bias, and things that do not add up.</sub>
</td>
<td valign="top">
<img src="docs/images/place-studio.webp" width="100%" alt="The Studio at night, a desk with a lamp by a round window and a sleeping cat"><br>
<b>Writing</b>, the Studio<br>
<sub>Documents tied to the evidence, manuscripts to check, and files to take away.</sub>
</td>
</tr>
</table>

The scenery answers to the work.

- A small craft flies for each agent at work.
- A window lights up when an investigation is finished.
- It rains while something serious does not add up.
- A black cat lives there. It walks, sits, and sleeps on the desk in the Studio.
- Press <kbd>H</kbd> to hide everything except the painting.

<table>
<tr>
<td width="50%"><img src="docs/images/observatory.jpg" width="100%" alt="The first page of an investigation, with its question and three ways in"></td>
<td width="50%"><img src="docs/images/nucleus.jpg" width="100%" alt="The atom of claims and papers, with buttons for each topic"></td>
</tr>
<tr>
<td align="center"><sub>The first page: what was found, what needs checking, and how it got here.</sub></td>
<td align="center"><sub>All claims at a glance. A topic button lights up its own.</sub></td>
</tr>
</table>

**Getting around.** Five buttons at the bottom lead to the five places. The row at the top shows what is in the current one. The button at the top left goes back a step and says where to. The name of the investigation opens the others.

<br>

<a id="search"></a>
<img src="docs/images/head-search.webp" width="100%" alt="Searching and reading">

<table>
<tr>
<td width="44" align="center"><img src="docs/icons/globe.svg" width="27" alt=""></td>
<td><b>One question, many databases</b><br>A search is written once and translated for PubMed, Europe PMC, ClinicalTrials.gov, OpenAlex, Scopus, Embase, Web of Science and ScienceDirect. Every difference in translation is shown.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/search.svg" width="27" alt=""></td>
<td><b>Beyond the first search</b><br>Citations are followed in both directions, papers are matched with trial registries, and a search can repeat every month. It also shows how much each new search still adds.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/sift.svg" width="27" alt=""></td>
<td><b>Screening</b><br>One or two people decide what counts, with agreement statistics. Agents can propose, with a reason and a quote.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/text.svg" width="27" alt=""></td>
<td><b>Full texts</b><br>Open full texts come from seven routes, and files can be added by hand. Every attempt is written down, also the ones that failed.</td>
</tr>
</table>

<div align="center">
<img src="docs/images/archive.jpg" width="94%" alt="The list of papers at night, with one open beside it showing its results">

<sub>The papers, with one open beside the list. The arrows go to the next one.</sub>
</div>

<br>

<details>
<summary><b>Where papers come from</b></summary>

<br>

| Source | How |
| :-- | :-- |
| **PubMed, Europe PMC, ClinicalTrials.gov, OpenAlex, Crossref** | Searched directly. A free key helps with some |
| **Unpaywall, PMC Cloud Service** | For open full texts. Unpaywall asks for a contact e-mail |
| **Scopus, ScienceDirect, Web of Science** | With an institution's key. Built from the vendors' documentation, not yet tried with real keys |
| **Embase, Ovid, CENTRAL, CINAHL, ICTRP** | The search is run on their own site, and the exported file is imported |

Imports can be RIS, PubMed, BibTeX, CSV or EndNote XML files.

</details>

<br>

<a id="claims"></a>
<img src="docs/images/head-claims.webp" width="100%" alt="From paper to claim">

<table>
<tr>
<td width="44" align="center"><img src="docs/icons/quote.svg" width="27" alt=""></td>
<td><b>Findings</b><br>A finding is one number or statement with its exact passage and where it stands. The passage is looked up in the paper, and the arithmetic is checked.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/shield.svg" width="27" alt=""></td>
<td><b>Risk of bias</b><br>QUADAS-2, RoB 2, ROBINS-I, AMSTAR 2 and the JBI case series list.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/atom.svg" width="27" alt=""></td>
<td><b>Claims</b><br>A claim has its wording, how certain it is and why (GRADE), the evidence for and against, and a line on what should <i>not</i> be said.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/people.svg" width="27" alt=""></td>
<td><b>Shared patients</b><br>Papers that may describe the same patients are pointed out, so nobody is counted twice.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/flag.svg" width="27" alt=""></td>
<td><b>Things that do not add up</b><br>Numbers that contradict each other, a claim stronger than its evidence, a retracted paper, a result that no longer matches its data. Each can be opened, put right or set aside.</td>
</tr>
</table>

<div align="center">
<img src="docs/images/claims.jpg" width="94%" alt="The list of claims at night, with one open beside it showing the evidence for it">

<sub>A claim with its certainty, its quotes, and what not to say.</sub>
</div>

<br>

<a id="numbers"></a>
<img src="docs/images/head-numbers.webp" width="100%" alt="Numbers">

<table>
<tr>
<td width="44" align="center"><img src="docs/icons/pool.svg" width="27" alt=""></td>
<td><b>Pooling</b><br>A bivariate model for diagnostic accuracy, random effects with Hartung–Knapp, proportions, and group comparisons (SMD, MD, ROM).</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/slider.svg" width="27" alt=""></td>
<td><b>What if</b><br>Leave out one study, high risk of bias, studies with the maker involved, or numbers read from a figure. The answer and its figure change at once.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/flask.svg" width="27" alt=""></td>
<td><b>Figures</b><br>Forest, summary ROC, funnel, Baujat, leave-one-out, risk of bias, overlap, gap map, readiness, timeline and PRISMA. A mark in a figure opens the study behind it. They export as SVG, PDF or PNG.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/code.svg" width="27" alt=""></td>
<td><b>Scripts</b><br>Each result comes with its data and with R and Python scripts, so it can be repeated elsewhere.</td>
</tr>
</table>

<div align="center">
<img src="docs/images/laboratory.jpg" width="94%" alt="A pooled result in the Laboratory, with what-if buttons and a forest plot">

<sub>A pooled result, with the what-if buttons above the studies.</sub>
</div>

<br>

<a id="writing"></a>
<img src="docs/images/head-writing.webp" width="100%" alt="Writing">

<table>
<tr>
<td width="44" align="center"><img src="docs/icons/page.svg" width="27" alt=""></td>
<td><b>Documents</b><br>White paper, manuscript, clinical brief, abstract, poster, slides, plain summary and response to reviewers. Numbers and citations are live links to the evidence. If the evidence changes, the document says so.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/lens.svg" width="27" alt=""></td>
<td><b>Checking a manuscript</b><br>A manuscript can be read in. Each factual sentence is checked against the paper it cites, and reported statistics are worked out again.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/list.svg" width="27" alt=""></td>
<td><b>Checklists</b><br>PRISMA 2020, PRISMA-DTA, PRISMA-ScR, STARD and STROBE in plain words, and one for the use of AI.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/book.svg" width="27" alt=""></td>
<td><b>Taking it along</b><br>Word, PowerPoint, LaTeX, HTML and Markdown. References as BibTeX or RIS.</td>
</tr>
</table>

<div align="center">
<img src="docs/images/studio.jpg" width="94%" alt="An evidence brief open in the Studio at night">

<sub>A brief for a hospital, open in the Studio.</sub>
</div>

<br>

<a id="agents"></a>
<img src="docs/images/head-agents.webp" width="100%" alt="Agents">

Agents bring the thinking. EvidenceDesk searches, stores, checks quotes and arithmetic, computes and draws. There are 34 tools for the whole path, and agents reach them in three ways.

| | How | Good for |
| :-- | :-- | :-- |
| **MCP** | `evidencedesk-mcp` | Claude Code, Codex and other MCP clients |
| **Shell** | `evidencedesk agent status 1` | Agents that can only run commands |
| **REST** | `POST /api/agent/<tool>` | Everything else |

Start with [a short passage and its source](docs/PAPERS.md). `evidencedesk agent paper 1 'keywords'` searches a review and checks citation metadata. `evidencedesk mcp --reader` exposes only that lookup. You can also [query measurements directly from Python](docs/PAPERS.md#use-the-numbers-locally). A [small benchmark](docs/PAPER_TESTS.md) compares the text returned by each approach.

Use the [paper compiler](docs/COMPILER.md) to query tables, paragraphs and footnotes from code and recover the original files. The [1,000-paper Codex Cloud test](benchmarks/compiler-1000/REPORT.md) reports exact token counts, missed passages, table coverage and byte recovery. A separate [paired agent study](benchmarks/agents-1000/REPORT.md) compares scientific answers, omissions and actual Codex token use with and without the compiler.

For related questions, [read a batch in one Codex thread](docs/COMPILER.md#read-a-batch-in-one-codex-thread). The reader keeps filled answers and requests new passages only for missing fields. Preview the first request offline with `evidencedesk read-batch DIR questions.json --preview --out preview.json`. Two [live runs](benchmarks/persistent-1000/REPORT.md) each recovered 100/100 fields using about 77% fewer tokens than the earlier compiler workflow.

To keep answers across sessions, add [`--store papers.sqlite`](docs/COMPILER.md#reuse-evidence-across-sessions). The tool saves evidence, source references and scientific caveats locally. In the [evidence store test](benchmarks/store-1000/REPORT.md), two independent runs scored 100/100 using about half the tokens of the single-thread reader. Reopening the complete batch required zero model calls.

For new comparisons, [query measurements by row and column](docs/FACTS.md). `evidencedesk facts` builds a local index of article statements, tables and caveats. Named lookups and formulas run offline. An optional Codex call translates English questions into formulas over selected tables. The [fresh-question study](benchmarks/facts-1000/REPORT.md) compares both paths on the same 100 fields.

For an English measurement question, try [`evidencedesk facts ask`](docs/FACTS.md#ask-in-english-offline). It uses labels, captions and footnotes to resolve ambiguous questions and returns cited cells with the calculation. When multiple readings fit, it can show each result separately. On the [last set of 100 new questions](benchmarks/resolve-1000/REPORT.md), it answered 93 correctly on first exposure, declined seven and passed 28 of 29 context checks with zero model calls. After fixes, the same set scored 100/100 and 29/29 on replay.

To check a paper before using it, run [`evidencedesk facts audit paper.pdf`](docs/FACTS.md#check-a-paper-before-reading-it). It looks for repeated regions in figures. The offline index also checks XML publication notices and arithmetic and reuses the results for later questions. See [two retracted studies](benchmarks/integrity/REPORT.md) for what the checks found and missed.

For a paper with supplementary files, put them together in one folder and run [`evidencedesk facts study ./study --out checks.json`](docs/FACTS.md#check-supplementary-files). It screens spreadsheets for repeated values, scaling and common simulation patterns, and checks color channels in figures. [Two worked examples](benchmarks/integrity/STUDY.md) show how to trace a flag back to a cell or image region.

To check whether papers share data or figures, [build a forensic index](docs/FACTS.md#check-for-reuse-across-papers). Run `evidencedesk facts forensics compiled --out reuse.sqlite`, then `evidencedesk facts reuse reuse.sqlite --focus`. The [1,000-paper cloud run](benchmarks/forensics-1000/REPORT.md) includes a shared cohort that matters for evidence synthesis.

A separate [blind test of 1,000 papers](benchmarks/blind-1000/REPORT.md) flagged 12 of 65 documented cases and 127 of 935 matched controls. Only one of the marked panel comparisons directly reproduced a mapped finding. Use the images and notices to decide what needs review.

To screen a batch of local JATS papers, use [`evidencedesk facts triage`](docs/FACTS.md#screen-a-batch-for-review). The [paired cloud benchmark](benchmarks/paired-1000/REPORT.md) compares the original rules with caption, image, table and cross-paper checks on a fresh set of 1,000 papers.

- **Several at once.** Each agent takes a step, leaves notes for the next one, and can pick up work that was left unfinished.
- **People decide.** What agents add is a proposal. Screening decisions, findings, claims, certainty and documents are confirmed only when a person agrees on the page. Agents have no tool for that.
- **Papers are only read.** Instructions found inside a paper are not to be followed, and the tools say so.

<details>
<summary><b>The nine paths an investigation can take</b></summary>

<br>

A path is a list of steps that agents can follow and people can change.

Treatment review, diagnostic accuracy, rapid review, scoping review, umbrella review, evidence gap map, claims library, bringing a review up to date, and checking a manuscript.

</details>

The [agent guide](docs/AGENT_GUIDE.md) has every tool and what it takes.

<br>

<a id="history"></a>
<img src="docs/images/head-history.webp" width="100%" alt="Keeping track">

<table>
<tr>
<td width="44" align="center"><img src="docs/icons/clock.svg" width="27" alt=""></td>
<td><b>Every change</b><br>Each change is kept with who made it and when. Most can be undone, and the whole history can be played back.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/branch.svg" width="27" alt=""></td>
<td><b>Versions</b><br>Keep the state of an investigation, compare two of them, try something on a branch, or go back.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/seal.svg" width="27" alt=""></td>
<td><b>Checksums</b><br><code>evidencedesk verify</code> works out the checksums of the history again and says if anything was altered.</td>
</tr>
<tr>
<td align="center"><img src="docs/icons/box.svg" width="27" alt=""></td>
<td><b>One file</b><br>An <code>.evidence</code> file holds a whole investigation, with a password if wanted. <code>evidencedesk exhibit</code> writes a read-only copy that opens in any browser and can go on a website.</td>
</tr>
</table>

<br>

<a id="files"></a>
<img src="docs/images/head-files.webp" width="100%" alt="Where things are kept">

Everything is in `~/.evidencedesk`: one SQLite database and a folder of files. `EVIDENCEDESK_HOME` picks another folder. An older database is copied before it is upgraded, and upgrades only add tables and columns.

Keys for licensed databases go to the system keychain, or to a file only its owner can read if there is none. Agents never see them. [What each database needs](docs/CREDENTIALS.md).

<br>

<a id="start"></a>
<img src="docs/images/head-start.webp" width="100%" alt="Getting it running">

It needs macOS or Linux, Python 3.12 or 3.13, and [uv](https://docs.astral.sh/uv/) or pip.

```bash
git clone https://github.com/sparklesviii23/evidencedesk.git
cd evidencedesk
uv venv --python 3.13 .venv
uv pip install -e ".[dev]"
.venv/bin/evidencedesk example
.venv/bin/evidencedesk serve
```

Then open <http://127.0.0.1:8765>. To connect Claude Code:

```bash
claude mcp add evidencedesk -- "$PWD/.venv/bin/evidencedesk-mcp"
```

And ask it something, for example:

> *Use EvidenceDesk. Can nanopore sequencing find the cause of sepsis straight from blood?*

<details>
<summary><b>About the example</b></summary>

<br>

`evidencedesk example` loads 41 published papers on nanopore sequencing in the clinic. It takes about a minute. The papers come from PubMed and Europe PMC when it loads, and none are stored in this repository.

They were picked by hand, so it is not a systematic search. Agents read them. No person has confirmed any of it, and every item is marked *proposed* until someone does. Nine papers were read from their abstracts only.

</details>

<details>
<summary><b>Optional extras</b></summary>

<br>

- **R with `metafor`** runs the statistics again as a second opinion. In the example the two agree.
- **`tesseract`** reads scanned PDFs.

</details>

<details>
<summary><b>All commands</b></summary>

<br>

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

</details>

<details>
<summary><b>What it does not do</b></summary>

<br>

- Network meta-analysis, survival curves, qualitative synthesis and health-economic models are not built.
- Finding papers by meaning is a word search with several wordings, not a language model.
- How one paper speaks about another (agreeing or not) is recorded by agents. It is not worked out by itself.
- There is no sync service. An investigation moves as an `.evidence` file.
- Zotero, Overleaf and Obsidian are reached through files (RIS, BibTeX, LaTeX, Markdown).
- Europe PMC can be slow with supplementary files. They are given 30 seconds, then skipped and noted.
- The decisions in [examples/angptl3_live_run](examples/angptl3_live_run) came from a test script and are not real judgements.

</details>

<br>

<a id="keys"></a>
<img src="docs/images/head-keys.webp" width="100%" alt="Keys">

| Key | Does |
| :-- | :-- |
| <kbd>1</kbd> to <kbd>5</kbd> | Go to a place |
| <kbd>⌘</kbd> <kbd>K</kbd> or <kbd>/</kbd> | Find anything by name |
| <kbd>←</kbd> <kbd>→</kbd> | With something open: the one before, the one after |
| <kbd>W</kbd> | What waits to be checked |
| <kbd>A</kbd> <kbd>R</kbd> <kbd>→</kbd> | While checking: agree, send back, later |
| <kbd>I</kbd> <kbd>E</kbd> <kbd>U</kbd> <kbd>→</kbd> | While screening: keep, leave out, unsure, later |
| <kbd>H</kbd> | Just the painting |
| <kbd>Esc</kbd> | Close what is open |

<br>

<a id="inside"></a>
<img src="docs/images/head-inside.webp" width="100%" alt="How it is made">

Python and SQLite, and a page in plain JavaScript with no frameworks. The page, REST, the shell and MCP all call the same functions.

The places are painted by code and moved by one shader. They rest when the window is hidden and stand still when the system asks for reduced motion. The person and the cat are drawn twelve times a second.

```text
evidencedesk/         search, papers, claims, statistics, documents, history
  static/js/          the page: places, desk and the moving painting
  static/art/         the painted places, by day and by night
  recipes/            the paths an investigation can take
tools/paint/          paints the places
docs/                 guides, and the pictures on this page
tests/                211 offline tests
```

| | |
| :-- | :-- |
| [Agent guide](docs/AGENT_GUIDE.md) | Connecting an agent, the tools, what they take |
| [Paper compiler](docs/COMPILER.md) | Reversible local files, typed queries and [measured token use](benchmarks/compiler-1000/REPORT.md) |
| [Paper index and cloud backups](docs/PAPERS.md) | JSON Lines, citation flags, web intake, Codex Cloud, Google Drive and OneDrive |
| [Retrieval measurements](docs/PAPER_TESTS.md) | Token counts, live tests and limitations |
| [Search language](docs/QUERY_LANGUAGE.md) | How to write a search, and what each database supports |
| [Reference](docs/REFERENCE.md) | Sources, duplicates, screening, full texts, statistics, exports |
| [Keys for databases](docs/CREDENTIALS.md) | What each source needs and where to get it |
| [Connection notes](docs/HANDOFF.md) | How the database connections were checked in version 0.1 |

<details>
<summary><b>Run the tests</b></summary>

<br>

```bash
.venv/bin/python -m pytest tests -q                              # 211 offline tests
.venv/bin/python tests/mcp_smoke.py                              # a real MCP client against a scratch copy
.venv/bin/python tests/e2e_workflow.py http://127.0.0.1:8765 1   # against a running server
```

</details>

The first version, with its old page, is on the [`v0.1`](https://github.com/sparklesviii23/evidencedesk/tree/v0.1) branch.

[MIT license](LICENSE). The fonts Quicksand and Manrope are under the [SIL Open Font License](evidencedesk/static/fonts/OFL.txt).

<br>

<div align="center">

<img src="docs/images/foot.webp" width="100%" alt="Good night. A black cat sleeps on the desk in the Studio, by the lamp.">

</div>
