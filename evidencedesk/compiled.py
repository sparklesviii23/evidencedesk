"""Bounded retrieval over Evidence Desk compiler output with explicit coverage."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re

from . import compiler

# Closed, versioned lexical workloads. These rules identify mentions, never conclusions.
STATISTICS = ("95% ci", "95% confidence interval", "not significant", "not statistically significant",
              "no significant difference")
EXPANDED = re.compile(r"95\s*%\s*(?:ci|confidence interval)|not (?:statistically )?significant|"
                      r"no significant difference|non[- ]?significant|did not differ significantly", re.I)


def paths(folder):
    """Use only the named review's local files. Never follow paths supplied by a paper."""
    root = Path(folder)
    if root.is_file():
        if root.suffix != ".edc":
            raise ValueError("expected an .edc file or a directory of compiled sources")
        return [root], []
    if not root.is_dir():
        raise ValueError("compiled folder not found")
    manifest = root / "manifest.json"
    if not manifest.exists():
        return sorted(root.glob("*.edc")), []
    selected, issues = {}, []
    for item in json.loads(manifest.read_text(encoding="utf-8"))["files"]:
        if item.get("error"):
            issues.append(item["id"])
            continue
        name = item["archive"]
        if not re.fullmatch(r"[a-f0-9]{64}\.edc", name) or name != item["sha256"] + ".edc":
            raise ValueError("bad archive name in review manifest")
        selected[name] = root / name
    return list(selected.values()), issues


def documents(folder):
    """Iterate through verified views with bounded memory. Check original() separately for source bytes."""
    files, issues = paths(folder)
    if issues:
        raise ValueError(f"{len(issues)} missing or changed review sources")
    for path in files:
        yield _open(path)


def _open(path):
    if path.is_symlink():
        raise ValueError("refusing symlink to archive")
    doc = compiler.load(path)
    if re.fullmatch("[a-f0-9]{64}", path.stem) and path.stem != doc.sha256:
        raise ValueError("archive does not match the review manifest")
    return doc


def select(doc, phrases=(), *, kind="paragraph", rule=None):
    """Yield every matching node. Plain phrases are disjunctive and case insensitive."""
    if rule and (phrases or kind != "paragraph"):
        raise ValueError("use a statistics rule alone")
    if rule == "statistics":
        yield from doc.paragraphs(STATISTICS)
    elif rule == "expanded":
        for node in doc.nodes("paragraph"):
            if EXPANDED.search(node.plain):
                yield node
    elif rule:
        raise ValueError("unknown rule")
    else:
        needles = [" ".join(x.casefold().split()) for x in phrases]
        if not all(needles):
            raise ValueError("empty phrase")
        for node in doc.nodes(kind):
            if not needles or any(term in node.plain.casefold() for term in needles):
                yield node


FIELDS = ("table-wrap", "fig", "ref", "disp-formula", "table-wrap-foot")


def matching_tables(doc, rule="expanded"):
    """Match individual JATS cells, then return the surrounding rows, captions and notes."""
    if doc.format != "xml" or rule not in {"statistics", "expanded"}:
        raise ValueError("use a statistics rule with XML")
    for table in doc.nodes("table"):
        entries = []
        matched = False
        for tree in compiler._walk(table._tree):
            tag = tree[0].rsplit("}", 1)[-1]
            if tag == "tr":
                entries.append(["tr"])
            elif tag in {"th", "td", "label", "caption", "table-wrap-foot"}:
                text = " ".join("".join(compiler._content(tree)).split())
                entry = [tag, text]
                if tag in {"th", "td"}:
                    if rule == "expanded":
                        matched |= bool(EXPANDED.search(text))
                    else:
                        matched |= any(q in text.casefold() for q in STATISTICS)
                    spans = {k: v for k, v in tree[1].items() if k in {"rowspan", "colspan"}}
                    if spans:
                        entry.append(spans)
                entries.append(entry)
        if matched:
            yield [table.ref, entries]


def packet(doc, source_id, rule="expanded", limit=None, *, tables=False):
    """Compact XML response with structural counts, total matches, and cited paragraphs."""
    if doc.format != "xml" or rule not in {"statistics", "expanded"}:
        raise ValueError("use a statistics rule with XML")
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("invalid limit")
    counts = Counter(n.tag for n in doc.nodes())
    hits, total = [], 0
    for node in select(doc, rule=rule):
        if limit is None or total < limit:
            hits.append([node.ref, node.plain])
        total += 1
    result = [source_id, [counts[tag] for tag in FIELDS], total, hits]
    if tables:
        result.append(list(matching_tables(doc, rule)))
    return result


def context(doc, ref):
    """Return original node text with its surrounding sections and structured evidence cues."""
    wanted = doc.resolve(ref)
    def visit(tree, trail):
        if tree is wanted._tree:
            return trail
        if tree[0].rsplit("}", 1)[-1] in ("sec", "table-wrap", "fig", "page"):
            label = next((" ".join("".join(compiler._content(x)).split()) for x in tree[4]
                          if x[0].rsplit("}", 1)[-1] in ("title", "label")), None)
            trail = trail + [dict(tag=tree[0], attrs=tree[1], label=label)]
        for child in tree[4]:
            result = visit(child, trail)
            if result is not None:
                return result
    return dict(kind=wanted.kind, attrs=wanted.attrs, text=wanted.text, parents=visit(doc.tree, []),
                **wanted.evidence())


def query(folder, phrases=(), *, kind="paragraph", rule=None, ref=None, limit=3, offset=0, full=False,
          source_format=None):
    """Count beyond the output budget. A zero match count never clears a coverage warning."""
    if offset < 0 or limit < 1:
        raise ValueError("use a positive limit and nonnegative offset")
    if ref and (phrases or rule or offset or full):
        raise ValueError("use a reference alone")
    files, issues = paths(folder)
    if not files and not issues:
        raise ValueError("no compiled sources")
    hits, n, formats, warning_files = [], 0, Counter(), 0
    for path in files:
        doc = _open(path)
        if source_format and doc.format != source_format:
            continue
        formats[doc.format] += 1
        warning_files += bool(doc.warnings)
        if ref:
            if ref.startswith(doc.sha256[:16] + "."):
                return dict(source=path.name, warnings=doc.warnings, **context(doc, ref))
            continue
        for node in select(doc, phrases, kind=kind, rule=rule):
            if n >= offset and (full or len(hits) < limit):
                hits.append([path.name, node.ref, node.plain])
            n += 1
    if ref:
        raise ValueError("unknown source reference")
    return dict(formats=dict(formats), missing_or_changed=issues, sources_with_warnings=warning_files,
                matches=n, omitted=n-len(hits), next_offset=offset+len(hits) if offset+len(hits) < n else None,
                hits=hits)
