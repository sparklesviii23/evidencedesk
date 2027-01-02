# Search papers, verify citations and move a review

Use the usual search or file import workflow to create a review. Attach a PDF to its report or retrieve an accessible full text. The examples below use review 1. Substitute your review ID.

## Start with one question

```
evidencedesk agent paper 1 'median deflection | vertical displacement'
evidencedesk agent paper '{"review_id":1,"query":"deflection","limit":2,"budget":800}'
```

Each hit has a report ID, registry status, passage reference, source location and verbatim text from the stored extraction. Inspect context before interpreting units, comparisons, negations or limitations. Copy a reference from a result into the following calls in place of `REF` and use its report number.

```
evidencedesk agent paper '{"review_id":1,"ref":"REF","budget":1600}'
evidencedesk agent take '{"review_id":1,"report_id":7,"facts":{"measurement":{"value":"4 mm","ref":"REF"}}}'
```

`take` resolves references in facts and findings before writing. It runs the existing quotation and arithmetic checks and leaves decisions to a reviewer. Verification means that the quote occurs in the extracted source. It cannot establish that the interpretation or data are sound. A page scan can contain OCR mistakes. Check the original figure or table when its layout matters.

- Use `paper` without keywords to list titles, or with `report_id` to browse a paper. `offset` pages through results. `ref` starts with the matching passage, followed by nearby passages from the same file in order of distance.
- Use short keywords. All words in one group must match within a passage. Separate alternatives with `|`. Search uses [SQLite FTS5](https://www.sqlite.org/fts5.html) with English stemming and BM25 ranking. Try `find` for looser matching and `read` with a section or regular expression if a relevant phrase spans passages.
- The budget measures characters including headers. Defaults are 1,100 characters and three hits. Limits are 200–8,000 characters and 1–20 hits. A small budget can omit results. No match cannot establish that a paper lacks an outcome.
- MCP clients can launch `evidencedesk mcp --reader` to expose only `paper`. This still updates the local index and records citation warnings. The ordinary MCP server includes the full review workflow. For REST, use `POST /api/agent/paper` and the [agent token](AGENT_GUIDE.md).

## Query the papers from code

Parsing, matching and arithmetic run locally. A model only needs the information that the calling code sends back to it. Printing a whole JSONL export into a chat can cost more than the original prose. Keep intermediate rows on disk or in Python.

Choose the least detail that answers the question.

```sh
evidencedesk agent paper '{"review_id":1,"query":"gauge recorded","select":"count"}'
evidencedesk agent paper '{"review_id":1,"select":"gauge recorded {n} mm","limit":10}'
```

1. `select="count"` counts matching reports and passages before pagination. It returns no paper text and performs no registry lookups. The count of extraction warnings covers the entire search scope. These are keyword hits. Several reports may describe the same study.
2. A literal `select` such as `"gauge recorded"` returns each matching sentence once, with its source location, parent passage reference and the report's registry status on first appearance. Use `{n}` once to match a number. The optional `query` filters the parent passage by keywords. Those keywords may occur in another sentence.
3. Expand `ref` for the surrounding evidence when a comparison, denominator or qualification is unclear. The reference attaches the full parent passage when used with `take`.

Templates are case-sensitive to preserve units such as `mm` and `mM`. They allow flexible whitespace and up to 160 characters. Use a word or punctuation as an anchor, with spaces or punctuation separating the numeric slot from words. Supply `query` or `report_id` if the template has no searchable words. Only `{n}` is interpreted. There is no facility to execute code supplied by papers or agents.

### Use the numbers locally

For repeated queries, synchronize the index once and reuse it in a Python script.

```python
from evidencedesk import papers

with papers.library(1) as library:
    print(library.count("gauge recorded"))
    for hit in library.matches("gauge recorded {n} mm"):
        if hit.number >= 15:
            print(hit.number, "mm", hit.ref, hit.location, hit.status)
```

`matches` yields one record per occurrence. Each has `number` (a Python `Decimal` or `None` for a simple phrase), `text`, `ref`, `location`, `report`, `method` and `status`. You can group or filter them in code without returning any sentences to the agent. Reopen the library after changing the review.

Numbers are candidates. The matcher supports signed decimal numbers with a decimal point, comma thousands groups and scientific notation. It does not interpret ranges, conditions, uncertainty, or decimal commas. Sentence boundaries are heuristic and a passage may start or end mid-sentence. A literal rule can miss a synonym, OCR error or different word order. Check the original before using a candidate as evidence. See [measurements and limitations](PAPER_TESTS.md#batching-and-selecting-sentences).

## Let code scan the library

```
evidencedesk scan 1
evidencedesk scan 1 --out passages.jsonl
```

`paper` automatically indexes new or changed reports. The first command precomputes everything and checks all active reports. It can run as a scheduled job with no model or prompt. A repeated scan skips parsing unchanged text. The second command writes a new private JSON Lines file with **all indexed text**, including locally licensed sources. Keep this file and the derived `*.papers-v1-*.sqlite` index private. Both are excluded from project backups. The index lives beside the main database and can be rebuilt after stopping clients and deleting its sidecar.

Each line holds report and source identifiers, the exact extracted text, location, kind, section, extraction method, segment number, starting character offset, reference and registry check. Segment -2 is the stored title and -1 the abstract. Each reference binds its review, report, position, source and text. A stale reference fails instead of silently citing another passage. Search again after restoring into a new review. The stored quotes and locations on proposals travel with the project.

Run a narrow filter locally and return only the matches to the agent.

```python
import json
import re

with open("passages.jsonl", encoding="utf-8") as rows:
    for row in map(json.loads, rows):
        if row["kind"] == "table" and re.search(r"\b\d+(?:\.\d+)?\s*mm\b", row["text"]):
            print(row["ref"], row["location"], row["check"]["flags"])
```

This finds candidates where the extractor preserved table structure. PDFs often yield page paragraphs. No paper text is executed.

## What makes a warning appear

`batch`, `read`, `find`, `paper` and `scan` check report identifiers. Open issues appear in the existing flags list. The checker sends the DOI to Crossref. If only a PMID is available it requests metadata from Europe PMC and checks a returned DOI. It sends neither the uploaded file nor the local title. Use `EVIDENCEDESK_OFFLINE=1` to disable new registry requests and web imports. Other existing search operations still use their own network connections.

| Signal | How to interpret it |
| --- | --- |
| Missing identifier, lookup failure or no registry record | Unresolved. Check the citation manually. Other registries and non-DOI publications exist. A failed request cannot erase an earlier notice. |
| Title mismatch | Compare the local and registry titles. Normalized exact matches and similar titles are distinguished. Similarity below 90/100, different numeric tokens or a change to “no”, “not” or “without” prompts review. This is a heuristic. |
| Correction, concern, withdrawal, reinstatement or retraction | Open the notice in the flag detail. Corrections can be minor. A retraction is marked serious. An article can have multiple notices. |

The checker follows [Crossref's updated-by links](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/) on the original work. It also checks imported retraction labels. A notice's outgoing `update-to` field refers to another paper. Coverage varies and updates can lag. Title agreement and an absence of warnings cannot establish authenticity. The checker covers the reports in the review. It does not recursively verify every citation in each bibliography, validate images or detect fabricated underlying measurements.

Successful lookups are cached for seven days, misses for a day and transient failures for five minutes. `evidencedesk scan 1 --refresh` rechecks immediately. The first scan of a large library can take time because registry requests are rate limited. Registry payloads stay local. Review flags travel in the project.

## Add a public article from the web

Prefer structured sources such as PubMed, Europe PMC or OpenAlex for literature searches. Use the optional `page` tool to save one permitted public article when a source has no suitable connector. Enable only trusted publisher hosts on the **execution host**. The host list is empty by default.

```
export EVIDENCEDESK_WEB_HOSTS=arxiv.org
evidencedesk agent page 1 https://arxiv.org/html/2307.03172v3
evidencedesk agent paper 1 'NaturalQuestions historical'
```

The default importer reads public HTTPS HTML with a main or article element. It rejects credentials in URLs, query strings, fragments, redirects, PDF URLs, non-public addresses and response bodies over 4 MB. A repeat URL reuses the saved extract. The record retains the URL and provider. A web extract can be a preview and does not advance full-text screening status.

For permitted pages that need rendering, an operator can opt into [Firecrawl](https://docs.firecrawl.dev/api-reference/endpoint/scrape). This sends the requested URL to that provider and can consume provider credits. Keep the key on the execution host. Agents select a URL and never receive the credential.

```
evidencedesk set-credential firecrawl api_key
export EVIDENCEDESK_WEB_PROVIDER=firecrawl
export EVIDENCEDESK_WEB_HOSTS=publisher.example
```

Use the publisher's API or a permitted upload for restricted material. No key grants universal access. The importer does not use browser sessions or institutional credentials.

## Codex Cloud and drive storage

Start a Codex Cloud VM and use its verified OpenSSH profile. `codexvm` below stands for an existing profile with a working tunnel and pinned host key. The command uses strict host verification and disables SSH agent forwarding. It does not create a VM or rely on a particular ChatGPT subscription. Put `--config /path/to/ssh_config` or `--dir /workspace/my-desk` before the profile if needed.

```
evidencedesk vm codexvm install
evidencedesk vm codexvm agent setup_review 'Bridge measurements'
evidencedesk vm codexvm scan 1
evidencedesk vm codexvm agent paper 1 'vertical displacement'
evidencedesk vm codexvm mcp --reader
```

The last command is a stdio server for an MCP client. Install from an editable Git checkout with `git` installed locally. Installation sends only committed package code, project packaging metadata and the local Python distribution's bundled pip wheel when available. It needs Python 3.12 or 3.13 with venv, tar, SQLite FTS5 and access to package downloads on the VM. The default directory is `/workspace/evidencedesk`. The review workspace lives under `private/home` there. Local reviews and credentials are never copied by install. Put an existing review on the VM by backing it up locally and running `restore` remotely.

Configure [rclone Google Drive](https://rclone.org/drive/) or [rclone OneDrive](https://rclone.org/onedrive/) on the host executing each transfer. Use named remotes you control. The VM wrapper checks `private/rclone.conf` in the VM directory before rclone's standard configuration. Prefer short-lived access in an owner-only file and remove it after the job. The CLI has no need for the Mac's refresh tokens. Signing into a browser alone does not configure rclone.

```
evidencedesk vm codexvm backup 1 google:EvidenceDesk
evidencedesk vm codexvm backup 1 onedrive:EvidenceDesk
evidencedesk restore 'google:EvidenceDesk/REPLACE_WITH_DIGEST.evidence'
```

Copy the exact `remote` value printed by backup. Use `vm codexvm restore` to restore on the VM. Transfer data flows between the execution host and the drive. The laptop running the command receives the result. A new review is created after the content hash and project integrity checks pass. Existing reviews stay in place. Save the remote path and password outside the VM before releasing it.

- Backups are encrypted by default. Use the interactive prompt or provision `EVIDENCEDESK_BACKUP_PASSWORD` on the execution host for unattended jobs. `--plain` explicitly disables encryption. Keep the password out of command arguments and agent tools.
- `--texts open` uses the project's license filter. `--texts none` omits source files. `--texts all` includes all available source files and needs appropriate rights. Check `texts_left_out`. Abstracts, notes, quotations and documents can still be sensitive even when source files are omitted.
- Only a review's portable `.evidence` project is transferred. Use the same backup for multiple restores. This is a point-in-time snapshot. It does not synchronize edits, save the whole VM, include rclone credentials or merge concurrent changes.
