"""Local REST API + web UI. Binds to 127.0.0.1. Every /api call needs a per-install token and a localhost Host
header, which blocks cross-site requests and DNS-rebinding attacks from web pages.

Two tokens: the page's own (~/.evidencedesk/api_token, injected into the served page) speaks for the person;
the agents' (`evidencedesk token`) can do everything except the operations only a person may use. This keeps an
agent from approving its own work by accident. It is not a wall: a program running as the same user can read both.

  GET  /api/operations            list of operations with parameters and docs
  POST /api/op/{operation}        call an operation with a JSON object of keyword arguments
  POST /api/agent/{tool}          the lean agent tools, answers in plain text (X-EvidenceDesk-Agent: name)
  GET  /api/live?after=N          server-sent events: what happened, who is working, searches in progress
  plus file routes for uploads, downloads, figures, documents, project files and zipped evidence packets.
"""
from __future__ import annotations

import inspect
import io
import json
import logging
import os
import secrets
import threading
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse

from . import __version__, engine, ledger, service
from .credentials import install_log_redaction, redact
from .db import data_dir
from .http import SourceError
from .query.parser import QuerySyntaxError

log = logging.getLogger("evidencedesk.api")
STATIC = Path(__file__).parent / "static"

# operations callable through /api/op (UI + agents). Credentials can be SET here (local UI) but never read.
OPERATIONS = [
    "list_reviews", "create_review", "get_review", "protocol_template", "save_protocol", "get_protocol",
    "list_protocol_versions", "draft_query_from_protocol", "validate_query", "preview_query", "complete_query", "grammar",
    "save_query", "list_saved_queries", "start_search", "search_status", "approve_source", "skip_source", "resume_search",
    "cancel_search", "list_runs", "run_dashboard", "rerun_saved_query", "run_diff", "import_records", "list_reports",
    "get_report", "get_record", "report_text", "dedup_candidates", "decide_candidate", "merge_reports", "split_record",
    "undo_merge", "merge_events", "list_studies", "create_study", "link_report_to_study", "unlink_report_from_study",
    "suggest_study_links", "decide_study_link", "add_cohort_link", "merge_studies", "retrieve_fulltext",
    "fulltext_summary", "upload_fulltext", "mark_fulltext_unavailable", "screening_queue", "propose_screening",
    "reviewer_decision", "adjudicate", "conflicts", "set_priority", "keyword_prioritize", "propose_extraction",
    "enter_extraction", "verify_extraction", "reject_extraction", "list_extraction", "propose_rob",
    "save_analysis_plan", "analysis_checks", "export_analysis", "prisma_counts", "prisma_s", "export_evidence_packet",
    "export_tables", "list_sources", "test_connection", "set_credential", "citation_chase", "benchmark_import",
    "benchmark_recall", "audit_log",
] + service._research.NEW_OPERATIONS


def token() -> str:
    p = data_dir() / "api_token"
    if not p.exists():
        p.write_text(secrets.token_urlsafe(32))
        p.chmod(0o600)
    return p.read_text().strip()


def agent_token() -> str:
    p = data_dir() / "agent_token"
    if not p.exists():
        p.write_text(secrets.token_urlsafe(32))
        p.chmod(0o600)
    return p.read_text().strip()


def describe_operations() -> list[dict]:
    out = []
    for name in OPERATIONS:
        fn = getattr(service, name)
        sig = inspect.signature(fn)
        params = []
        for p in sig.parameters.values():
            params.append({"name": p.name, "required": p.default is inspect.Parameter.empty,
                           "default": None if p.default is inspect.Parameter.empty else p.default,
                           "annotation": None if p.annotation is inspect.Parameter.empty else str(p.annotation)})
        out.append({"operation": name, "doc": (inspect.getdoc(fn) or "").strip(), "params": params,
                    "people_only": name in service._research.HUMAN_ONLY})
    return out


def _ago(seconds: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).replace(microsecond=0).isoformat()


def _json(obj, status=200):
    return Response(json.dumps(obj, default=str), status_code=status, media_type="application/json")


def create_app() -> FastAPI:
    install_log_redaction()
    app = FastAPI(title="EvidenceDesk", version=__version__, docs_url="/api/docs", openapi_url="/api/openapi.json")
    tok, agent_tok = token(), agent_token()
    doors: dict = {}
    stop = threading.Event()

    def door(name: str | None):
        from . import agent
        name = (name or "rest-agent")[:60]
        if name not in doors:
            doors[name] = agent._Door("rest")
            doors[name].name = name
        return doors[name]

    def _watch():  # searches that repeat; one at a time, only while the page is being served
        from . import discovery
        while not stop.wait(60):
            for w in discovery.due(service.db()):
                try:
                    with ledger.acting("system:watch", "system", None, "watch"), \
                            ledger.event(service.db(), "watch", w["review_id"], {"query": w["query"]}) as box:
                        r = discovery.run_watch(service.db(), w)
                        box["summary"] = f"Repeated a search: {r['new']} new paper{'s' if r['new'] != 1 else ''}"
                except Exception:
                    log.exception("a repeating search failed")

    @app.on_event("startup")
    def _startup():
        engine.resume_interrupted(service.db())
        from .fulltext import reclassify_media
        reclassify_media(service.db())
        if not os.environ.get("EVIDENCEDESK_NO_WATCH"):
            threading.Thread(target=_watch, name="watch", daemon=True).start()

    @app.on_event("shutdown")
    def _shutdown():
        stop.set()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost", "[::1]", "testserver"):
            return JSONResponse({"error": "forbidden host"}, status_code=403)
        if request.url.path.startswith("/api/") and request.url.path not in ("/api/docs", "/api/openapi.json"):
            given = request.headers.get("x-evidencedesk-token") or request.query_params.get("token") or ""
            person, bot = secrets.compare_digest(given, tok), secrets.compare_digest(given, agent_tok)
            if not person and not bot:
                return JSONResponse({"error": "missing or invalid X-EvidenceDesk-Token"}, status_code=401)
            request.state.agent = bot
        return await call_next(request)

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (STATIC / "index.html").read_text().replace("__TOKEN__", tok)

    @app.get("/static/{name:path}")
    def static(name: str):
        p = (STATIC / name).resolve()
        if STATIC.resolve() not in p.parents or not p.exists():
            raise HTTPException(404)
        return FileResponse(p)

    @app.post("/api/agent/{name}")
    async def agent_tool(name: str, request: Request):
        """Lean agent tools (same as the default MCP tools); plain-text responses."""
        from . import agent
        fns = {f.__name__: f for f in agent.AGENT_TOOLS}
        if name not in fns:
            return Response(f"unknown agent tool '{name}'; tools: {', '.join(fns)}", status_code=404, media_type="text/plain")
        body = await request.body()
        args = json.loads(body) if body else {}
        import anyio
        try:
            d = door(request.headers.get("x-evidencedesk-agent"))
            res = await anyio.to_thread.run_sync(lambda: d.call(name, fns[name], args, "rest"))
        except QuerySyntaxError as e:
            return Response("SYNTAX ERROR " + e.message, status_code=400, media_type="text/plain")
        except (ValueError, KeyError, TypeError, SourceError) as e:
            return Response("ERROR " + redact(f"{type(e).__name__}: {e}"), status_code=400, media_type="text/plain")
        return Response(res if isinstance(res, str) else agent.compact(res), media_type="text/plain")

    @app.get("/api/operations")
    def ops():
        return _json(describe_operations())

    @app.post("/api/op/{name}")
    async def op(name: str, request: Request):
        if name not in OPERATIONS:
            return _json({"error": f"unknown operation {name}"}, 404)
        try:
            body = await request.json() if (await request.body()) else {}
        except json.JSONDecodeError:
            return _json({"error": "body must be JSON"}, 400)
        fn = getattr(service, name)
        if request.state.agent and name in service._research.HUMAN_ONLY:
            return _json({"ok": False, "error": f"'{name}' is for people; proposals wait in their queue"}, 403)
        who = unquote(request.headers.get("x-evidencedesk-name") or "") or None

        def run():
            if request.state.agent:
                d = door(request.headers.get("x-evidencedesk-agent"))
                return d.call("op", lambda **_: fn(**body), {"name": name, "review_id": body.get("review_id")}, "rest")
            with ledger.acting(who, "reviewer", None, "page"):
                return fn(**body)
        try:
            import anyio
            res = await anyio.to_thread.run_sync(run)
            if name in ("prisma_s", "grammar"):
                return _json({"markdown": res})
            return _json({"ok": True, "result": res})
        except QuerySyntaxError as e:
            return _json({"ok": False, "error": e.message, "syntax_error": e.to_dict()}, 400)
        except (ValueError, KeyError, TypeError) as e:
            return _json({"ok": False, "error": redact(f"{type(e).__name__}: {e}")}, 400)
        except SourceError as e:
            return _json({"ok": False, "error": str(e), "kind": e.kind}, 502)
        except Exception as e:  # pragma: no cover
            log.exception("operation failed")
            return _json({"ok": False, "error": redact(f"{type(e).__name__}: {e}")}, 500)

    @app.get("/api/reviews/{rid}/prisma.svg")
    def prisma_svg(rid: int):
        return Response(service.prisma_svg(rid), media_type="image/svg+xml")

    @app.post("/api/reviews/{rid}/import")
    async def import_file(rid: int, file: UploadFile = File(...), platform: str = Form(...),
                          native_query: str = Form(""), search_date: str = Form(""), register: bool = Form(False)):
        import base64
        data = await file.read()
        try:
            res = service.import_records(rid, file_name=file.filename, content_b64=base64.b64encode(data).decode(),
                                         platform=platform, native_query=native_query or None,
                                         search_date=search_date or None, register=register)
        except ValueError as e:
            return _json({"ok": False, "error": str(e)}, 400)
        return _json({"ok": True, "result": res})

    @app.post("/api/reports/{rid}/upload")
    async def upload(rid: int, file: UploadFile = File(...), kind: str = Form("fulltext"), actor: str = Form("user")):
        import base64
        rep = service.get_report(rid)
        data = await file.read()
        try:
            res = service.upload_fulltext(rep["review_id"], rid, file.filename, base64.b64encode(data).decode(), kind, actor)
        except ValueError as e:
            return _json({"ok": False, "error": str(e)}, 400)
        return _json({"ok": True, "result": res})

    @app.get("/api/live")
    async def live(request: Request, after: int = -1):
        """What happened since event `after` (-1 = from now on), who is working and how searches are going."""
        import anyio

        def look(last):
            d = service.db()
            if last < 0:
                last = d.one("SELECT COALESCE(MAX(id),0) m FROM events")["m"]
            # an event still running holds the line, so that nothing is skipped when it ends
            busy = d.one("SELECT MIN(id) m FROM events WHERE status='running' AND at>?", (_ago(120),))["m"]
            ev = [e for e in ledger.feed(d, None, last, 200) if not busy or e["id"] < busy]
            ag = service.sessions()
            runs = d.q("SELECT s.run_id, r.review_id, s.source, s.status, s.reported_hits, s.retrieved FROM source_runs s JOIN "
                       "search_runs r ON r.id=s.run_id WHERE r.status='running'")
            return (ev[-1]["id"] if ev else last), ev, ag, runs

        async def stream():
            last, seen, quiet = after, None, 0
            while not await request.is_disconnected():
                last, ev, ag, runs = await anyio.to_thread.run_sync(look, last)
                if ev:
                    yield f"id: {last}\nevent: happened\ndata: {json.dumps(ev, default=str)}\n\n"
                sig = json.dumps([[(a["id"], a["name"], a["doing"], a["review_id"]) for a in ag], runs], default=str)
                if sig != seen:
                    seen = sig
                    yield f"event: working\ndata: {json.dumps({'agents': ag, 'runs': runs}, default=str)}\n\n"
                quiet += 1
                if quiet % 25 == 0:
                    yield ": still here\n\n"
                await anyio.sleep(0.6)
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    def _file(res: dict, name: str | None = None):
        p = Path(res["file"])
        return FileResponse(p, filename=name or p.name)

    def _try(fn):
        try:
            return fn()
        except (ValueError, KeyError, TypeError) as e:
            return _json({"ok": False, "error": redact(str(e))}, 400)

    @app.get("/api/reviews/{rid}/figure/{kind}.{ext}")
    def figure(rid: int, kind: str, ext: str, analysis: str | None = None, theme: str = "paper"):
        from . import plots

        def make():
            svg = service.figure(rid, kind, analysis, theme)
            if ext == "svg":
                return Response(svg, media_type="image/svg+xml")
            if ext not in ("pdf", "png"):
                raise ValueError("svg, pdf or png")
            return Response(plots.to_pdf(svg) if ext == "pdf" else plots.to_png(svg), media_type="application/pdf" if ext == "pdf" else "image/png",
                            headers={"Content-Disposition": f'attachment; filename="{kind}{"-" + analysis if analysis else ""}.{ext}"'})
        return _try(make)

    @app.get("/api/reviews/{rid}/documents/{did}/export")
    def document_file(rid: int, did: int, fmt: str = "docx", anonymous: bool = False):
        return _try(lambda: _file(service.export_document(rid, did, fmt, anonymous)))

    @app.get("/api/reviews/{rid}/evidence.xlsx")
    def tables(rid: int):
        return _try(lambda: _file(service.export_tables_xlsx(rid)))

    @app.get("/api/reviews/{rid}/references.{ext}")
    def refs(rid: int, ext: str, scope: str = "findings"):
        return _try(lambda: Response(service.references(rid, "bibtex" if ext == "bib" else "ris", scope), media_type="text/plain; charset=utf-8",
                                     headers={"Content-Disposition": f'attachment; filename="references.{"bib" if ext == "bib" else "ris"}"'}))

    @app.get("/api/reviews/{rid}/analyses/{aid}/scripts.zip")
    def scripts(rid: int, aid: int):
        def make():
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for n, t in service.analysis_scripts(rid, aid).items():
                    z.writestr(f"ANL-{aid}/{n}", t)
            return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="ANL-{aid}.zip"'})
        return _try(make)

    @app.post("/api/reviews/{rid}/project")
    async def project_file(rid: int, password: str = Form(""), texts: str = Form("open"), anonymous: bool = Form(False)):
        return _try(lambda: _file(service.export_project(rid, None, password or None, texts, anonymous)))

    @app.get("/api/reviews/{rid}/exhibit.zip")
    def exhibit_zip(rid: int, names: bool = False):
        from . import exhibit

        def build():
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for p, b in exhibit.files(rid, names).items():
                    z.writestr(f"exhibit/{p}", b)
            return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="exhibit.zip"'})
        return _try(build)

    @app.post("/api/open")
    async def open_project(request: Request, file: UploadFile = File(...), password: str = Form("")):
        import base64
        if request.state.agent:
            return _json({"ok": False, "error": "opening a project file is for people"}, 403)
        data = base64.b64encode(await file.read()).decode()
        return _try(lambda: _json({"ok": True, "result": service.import_project(content_b64=data, password=password or None)}))

    @app.post("/api/reviews/{rid}/manuscript")
    async def manuscript(rid: int, file: UploadFile = File(...)):
        import base64
        data = base64.b64encode(await file.read()).decode()
        return _try(lambda: _json({"ok": True, "result": service.import_manuscript(rid, file.filename, content_b64=data)}))

    @app.get("/api/files/{fid}")
    def get_file(fid: int):
        f = service.db().one("SELECT * FROM files WHERE id=?", (fid,))
        if not f or not Path(f["path"]).exists():
            raise HTTPException(404)
        return FileResponse(f["path"], media_type=f["mime"], filename=Path(f["path"]).name)

    @app.get("/api/reviews/{rid}/packet.zip")
    def packet_zip(rid: int, scope: str = "full_text_stage", full_text: bool = True):
        res = service.export_evidence_packet(rid, scope=scope, include_full_text=full_text)
        out = Path(res["out_dir"])
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in out.rglob("*"):
                if p.is_file():
                    z.write(p, Path(out.name) / p.relative_to(out))
        buf.seek(0)
        return StreamingResponse(buf, media_type="application/zip",
                                 headers={"Content-Disposition": f'attachment; filename="{out.name}.zip"'})

    @app.get("/api/reviews/{rid}/analysis.zip")
    def analysis_zip(rid: int):
        res = service.export_analysis(rid)
        out = Path(service._export_root(rid) / "analysis")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in out.rglob("*"):
                if p.is_file():
                    z.write(p, Path("analysis") / p.relative_to(out))
        buf.seek(0)
        return StreamingResponse(buf, media_type="application/zip",
                                 headers={"Content-Disposition": 'attachment; filename="analysis.zip"'})

    @app.get("/api/analysis/{rid}/{name}")
    def analysis_file(rid: int, name: str):
        base = (service._export_root(rid) / "analysis").resolve()
        p = (base / name).resolve()
        if base not in p.parents or not p.exists():
            raise HTTPException(404)
        return FileResponse(p)

    return app


app = None


def get_app():
    global app
    if app is None:
        app = create_app()
    return app
