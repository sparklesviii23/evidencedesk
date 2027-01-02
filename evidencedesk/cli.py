"""Command line: serve the UI/API, run the MCP server, manage credentials, test connectors."""
from __future__ import annotations

import argparse
import getpass
import json
import webbrowser


def main(argv=None):
    ap = argparse.ArgumentParser(prog="evidencedesk")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="start the local web UI + REST API")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true")
    mc = sub.add_parser("mcp", help="run the MCP server on stdio")
    mc.add_argument("--reader", action="store_true", help="expose only the paper lookup tool")
    c = sub.add_parser("set-credential", help="store a credential in the OS keychain (prompted, not echoed)")
    c.add_argument("source")
    c.add_argument("key")
    c.add_argument("--clear", action="store_true")
    sub.add_parser("test-connections", help="run every connector's connection test")
    sub.add_parser("token", help="print the token agents use for the REST API (it cannot approve anything)")
    ag = sub.add_parser("agent", help="call a lean agent tool, e.g. `evidencedesk agent status 1` or "
                                      "`evidencedesk agent decide '{\"review_id\":1,\"stage\":\"ta\",\"decisions\":[...]}'`")
    ag.add_argument("tool")
    ag.add_argument("args", nargs="*", help="a JSON object, or positional values")
    ag.add_argument("--as", dest="name", help="the agent's name (or EVIDENCEDESK_AGENT)")
    op = sub.add_parser("open", help="open a .evidence project file as a new review")
    op.add_argument("file")
    pk = sub.add_parser("pack", help="write a review into one .evidence file")
    pk.add_argument("review", type=int)
    pk.add_argument("--out")
    pk.add_argument("--texts", choices=["none", "open", "all"], default="open", help="which full texts go in (default: only those whose licence allows passing them on)")
    pk.add_argument("--anonymous", action="store_true", help="replace the names of people")
    pk.add_argument("--password", action="store_true", help="ask for a password and encrypt the file")
    ex = sub.add_parser("example", help="load the worked example: 41 published papers on nanopore sequencing in the clinic (fetched from PubMed and PMC, about a minute)")
    xb = sub.add_parser("exhibit", help="write a read-only recording of a review that opens in any browser")
    xb.add_argument("review", type=int)
    xb.add_argument("--out", required=True, help="an empty folder, or one written by this command before")
    xb.add_argument("--names", action="store_true", help="keep the names of people (left out by default)")
    co = sub.add_parser("compile", help="compile every review attachment into a private, reversible local archive")
    co.add_argument("review", type=int)
    co.add_argument("--out", required=True, help="new directory, including restricted originals")
    cq = sub.add_parser("compiled", help="query a compiled folder or .edc file, with coverage counts")
    cq.add_argument("source")
    cq.add_argument("--phrase", action="append", default=[])
    cq.add_argument("--kind", default="paragraph")
    cq.add_argument("--rule", choices=["statistics", "expanded"])
    cq.add_argument("--format", dest="source_format", choices=["xml", "pdf", "text", "opaque"])
    cq.add_argument("--ref")
    cq.add_argument("--packets", action="store_true", help="one compact JSON array per XML file")
    cq.add_argument("--tables", action="store_true", help="include matching tables with --packets --all")
    cq.add_argument("--limit", type=int, default=3)
    cq.add_argument("--offset", type=int, default=0)
    cq.add_argument("--all", action="store_true", help="all remaining hits, best redirected to a private file")
    from . import fact_query
    fact_query.configure(sub)
    rb = sub.add_parser("read-batch", help="answer a batch from compiled XML with Codex or a saved evidence store")
    rb.add_argument("source", help="compiled folder or XML .edc file")
    rb.add_argument("questions", help="JSON file of prompts, requested fields and title filters")
    rb.add_argument("--out", required=True, help="new private results file")
    rb.add_argument("--store", help="private SQLite evidence file for reuse across independent calls")
    rb.add_argument("--model", help="Codex model (defaults to the configured model)")
    rb.add_argument("--turns", type=int, default=3, help="maximum turns including the initial read")
    rb.add_argument("--initial", type=int, default=3800, help="first-turn evidence characters per source")
    rb.add_argument("--followup", type=int, help="first follow-up characters per source (5200 with store, 6800 otherwise)")
    rb.add_argument("--preview", action="store_true", help="save the initial prompt locally without model calls")
    cr = sub.add_parser("restore-source", help="recover one original file into a new path")
    cr.add_argument("source")
    cr.add_argument("--out", required=True)
    sc = sub.add_parser("scan", help="index a review, check its citations and optionally write local JSON Lines")
    sc.add_argument("review", type=int)
    sc.add_argument("--out", help="new private JSONL file, including all indexed text")
    sc.add_argument("--refresh", action="store_true", help="refresh registry lookups even when cached")
    bk = sub.add_parser("backup", help="send a portable review directly to a named rclone folder")
    bk.add_argument("review", type=int)
    bk.add_argument("destination", help="e.g. drive:EvidenceDesk")
    bk.add_argument("--texts", choices=["none", "open", "all"], default="open")
    bk.add_argument("--plain", action="store_true", help="explicitly skip project encryption")
    rs = sub.add_parser("restore", help="verify a remote backup and import it as a new review")
    rs.add_argument("remote")
    vm = sub.add_parser("vm", help="install or run EvidenceDesk over a verified Codex VM SSH profile")
    vm.add_argument("--config", help="OpenSSH configuration file")
    vm.add_argument("--dir", default="/workspace/evidencedesk", help="absolute VM project directory")
    vm.add_argument("profile")
    vm.add_argument("command", nargs=argparse.REMAINDER)
    sub.add_parser("verify", help="recompute the checksums of the recorded history")
    a = ap.parse_args(argv)
    import faulthandler
    import signal
    try:
        faulthandler.register(signal.SIGUSR1, all_threads=True)  # `kill -USR1 <pid>` dumps all thread stacks
    except (AttributeError, OSError, ValueError):
        pass  # no such signal on this system, or no real stderr
    if a.cmd == "facts":
        import sqlite3
        try:
            print(json.dumps(fact_query.cli(a), ensure_ascii=False))
            return
        except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
            raise SystemExit(str(exc)) from None
    if a.cmd == "read-batch":
        import sqlite3
        from . import evidence_store, reading
        try:
            options = dict(model=a.model, turns=a.turns, preview=a.preview, initial=a.initial)
            if a.followup is not None:
                options["followup"] = a.followup
            if a.store:
                result = evidence_store.run_file(a.source, a.questions, a.out, a.store, **options)
            else:
                result = reading.run_file(a.source, a.questions, a.out, **options)
            print(json.dumps(result, ensure_ascii=False))
            return
        except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
            raise SystemExit(str(exc)) from None
    if a.cmd in {"compiled", "restore-source", "compile", "scan", "backup", "restore", "vm"}:
        from . import cloud
        try:
            if a.cmd == "vm":
                raise SystemExit(cloud.vm(a.profile, a.command, a.dir, a.config))
            if a.cmd == "compiled":
                from . import compiled
                if a.packets:
                    if (a.ref or a.phrase or a.offset or a.kind != "paragraph" or
                            a.source_format not in (None, "xml") or a.limit < 1):
                        raise ValueError("packets use XML statistics rules and a positive per-paper limit")
                    if a.tables and not a.all:
                        raise ValueError("use --all to include tables")
                    count = 0
                    for doc in compiled.documents(a.source):
                        if doc.format == "xml":
                            source_id = doc.path.stem.removesuffix(".xml")
                            packet = compiled.packet(doc, source_id, a.rule or "expanded",
                                                     None if a.all else a.limit, tables=a.tables)
                            print(json.dumps(packet, ensure_ascii=False, separators=(",", ":")))
                            count += 1
                    if not count:
                        raise ValueError("no compiled XML sources")
                    return
                if a.tables:
                    raise ValueError("use --tables with --packets --all")
                result = compiled.query(a.source, a.phrase, kind=a.kind, rule=a.rule, ref=a.ref,
                                        limit=a.limit, offset=a.offset, full=a.all, source_format=a.source_format)
                print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
                return
            if a.cmd == "restore-source":
                from . import compiler
                doc = compiler.load(a.source)
                print(json.dumps({"bytes": doc.restore(a.out), "sha256": doc.sha256}))
                return
            if a.cmd == "compile":
                from . import compiler, service
                result = compiler.compile_review(service.db(), a.review, a.out)
                print(json.dumps(result))
                if result["missing_or_changed"]:
                    raise SystemExit(1)
                return
            if a.cmd == "scan":
                from . import papers, service
                result = papers.scan(service.db(), a.review, a.out, a.refresh)
            elif a.cmd == "backup":
                result = cloud.backup(a.review, a.destination, a.texts, a.plain)
            else:
                result = cloud.restore(a.remote)
            print(json.dumps(result, ensure_ascii=False))
        except (ValueError, OSError) as exc:
            raise SystemExit(str(exc)) from None
    elif a.cmd == "serve":
        import uvicorn
        from .api import get_app, token
        url = f"http://127.0.0.1:{a.port}/"
        print(f"EvidenceDesk on {url}  (API token in ~/.evidencedesk/api_token)")
        if not a.no_browser:
            webbrowser.open(url)
        uvicorn.run(get_app(), host="127.0.0.1", port=a.port, log_level="info")
    elif a.cmd == "example":
        from . import jobs, service
        from .example import load
        jobs.init(service.db())
        rid = load()
        print(f"Loaded as review {rid}. Everything in it was proposed by agents and waits for a person.")
    elif a.cmd == "exhibit":
        from . import exhibit
        r = exhibit.write(a.review, a.out, a.names)
        print(f"{r['files']} files, {r['bytes'] / 1e6:.1f} MB in {r['folder']}. Open index.html, or serve the folder.")
    elif a.cmd == "mcp":
        import os
        from .mcp_server import main as m
        if a.reader:
            os.environ["EVIDENCEDESK_MCP_READER"] = "1"
        m()
    elif a.cmd == "set-credential":
        from . import service
        from .credentials import CREDENTIAL_FIELDS
        fields = {f["key"]: f for f in CREDENTIAL_FIELDS.get(a.source, [])}
        if a.key not in fields:
            raise SystemExit(f"unknown credential {a.source}.{a.key}; known: "
                             + ", ".join(f"{s}.{f['key']}" for s, fs in CREDENTIAL_FIELDS.items() for f in fs))
        val = None if a.clear else (getpass.getpass(f"{fields[a.key]['label']}: ") if fields[a.key]["secret"]
                                    else input(f"{fields[a.key]['label']}: "))
        print(json.dumps(service.set_credential(a.source, a.key, val)))
    elif a.cmd == "test-connections":
        from . import service
        from .adapters import ADAPTERS
        for name in ADAPTERS:
            r = service.test_connection(name)
            print(f"{name:14} {'OK ' if r['ok'] else 'FAIL'} {r.get('detail', '')[:150]}")
    elif a.cmd == "agent":
        import inspect
        from . import agent, jobs, service
        fns = {f.__name__: f for f in agent.AGENT_TOOLS}
        if a.tool not in fns:
            raise SystemExit(f"unknown tool {a.tool}; tools: {', '.join(fns)}")
        fn = fns[a.tool]
        jobs.init(service.db())
        if len(a.args) == 1 and a.args[0].lstrip().startswith("{"):
            kwargs = json.loads(a.args[0])
        else:
            names = list(inspect.signature(fn).parameters)
            kwargs = {}
            for n, v in zip(names, a.args):
                try:
                    kwargs[n] = json.loads(v)
                except ValueError:
                    kwargs[n] = v
        from .http import SourceError
        from .query.parser import QuerySyntaxError
        import os
        door = agent._Door("cli")
        door.name = a.name or os.environ.get("EVIDENCEDESK_AGENT") or "cli-agent"
        old = service.db().one("SELECT id FROM sessions WHERE name=? AND ended_at IS NULL ORDER BY id DESC LIMIT 1", (door.name,))
        door.session = old["id"] if old else None  # each call is its own process; the name keeps them together
        try:
            res = door.call(a.tool, fn, kwargs, "cli")
        except QuerySyntaxError as e:
            raise SystemExit("SYNTAX ERROR " + e.message)
        except (ValueError, KeyError, TypeError, SourceError) as e:
            raise SystemExit(f"ERROR {type(e).__name__}: {e}")
        print(res if isinstance(res, str) else agent.compact(res))
        # background work started from the CLI must finish before the process exits
        import threading
        for t in threading.enumerate():
            if t.name.startswith(("job-", "run-")):
                t.join()
    elif a.cmd == "token":
        from .api import agent_token
        print(agent_token())
    elif a.cmd == "open":
        from . import service
        from pathlib import Path
        data = Path(a.file).read_bytes()
        pw = getpass.getpass("Password: ") if data[:9] == b"EVIDENCE1" else None
        try:
            r = service.import_project(path=a.file, password=pw)
        except ValueError as e:
            raise SystemExit(str(e))
        print(f"Review {r['review_id']}: {r['title']} ({r['texts']} full texts)")
    elif a.cmd == "pack":
        from . import service
        pw = None
        if a.password:
            pw = getpass.getpass("Password: ")
            if pw != getpass.getpass("Again: "):
                raise SystemExit("the two passwords differ")
        print(json.dumps(service.export_project(a.review, a.out, pw, a.texts, a.anonymous)))
    elif a.cmd == "verify":
        from . import service
        r = service.verify_ledger()
        print(f"{r['events']} events, unbroken" if r["ok"] else f"broken at event {r['first_bad_event']}")
        raise SystemExit(0 if r["ok"] else 1)


if __name__ == "__main__":
    main()
