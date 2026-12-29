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
    sub.add_parser("mcp", help="run the MCP server on stdio")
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
    sub.add_parser("verify", help="recompute the checksums of the recorded history")
    a = ap.parse_args(argv)
    import faulthandler
    import signal
    try:
        faulthandler.register(signal.SIGUSR1, all_threads=True)  # `kill -USR1 <pid>` dumps all thread stacks
    except (AttributeError, OSError, ValueError):
        pass  # no such signal on this system, or no real stderr
    if a.cmd == "serve":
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
        from .mcp_server import main as m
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
