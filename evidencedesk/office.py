"""Small writers for Word, PowerPoint and Excel files: only what the exports need, built from the file formats themselves."""
from __future__ import annotations

import io
import re
import struct
import zipfile
from xml.sax.saxutils import escape as _esc

HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006"
EMU = 12700  # one point


def esc(s) -> str:
    return _esc(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(s if s is not None else "")))


def attr(s) -> str:
    return esc(s).replace('"', "&quot;")


def _zip(parts: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in parts.items():
            z.writestr(n, d)
    return b.getvalue()


def _rels(items) -> str:
    return HEAD + f'<Relationships xmlns="{PKG}/relationships">' + "".join(
        f'<Relationship Id="{i}" Type="{t if t.startswith("http") else REL + "/" + t}" Target="{attr(g)}"{" TargetMode=" + chr(34) + "External" + chr(34) if ext else ""}/>' for i, t, g, ext in items) + "</Relationships>"


def _types(over, defaults=()) -> str:
    return HEAD + f'<Types xmlns="{PKG}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' \
        '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>' + "".join(
            f'<Override PartName="{p}" ContentType="{t}"/>' for p, t in over) + "</Types>"


def png_size(d: bytes) -> tuple[int, int]:
    return struct.unpack(">II", d[16:24])


# ------------------------------------------------------------------------------------------------------ Excel
def xlsx(sheets: list[tuple[str, list[list]]]) -> bytes:
    """sheets: [(name, rows)], first row is the heading. Text that looks like a formula stays text."""
    def col(n):
        s = ""
        while n >= 0:
            s, n = chr(65 + n % 26) + s, n // 26 - 1
        return s
    parts, names, used = {}, [], set()
    for i, (name, rows) in enumerate(sheets, 1):
        nm = re.sub(r"[\[\]:*?/\\]", " ", name)[:31] or f"Sheet{i}"
        while nm.lower() in used:
            nm = nm[:28] + f" {i}"
        used.add(nm.lower())
        names.append(nm)
        width = [min(60, max([9] + [len(str(r[c])) + 2 for r in rows[:200] if c < len(r) and r[c] is not None])) for c in range(max(map(len, rows), default=1))]
        x = [HEAD, '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>',
             "".join(f'<col min="{c + 1}" max="{c + 1}" width="{w}" customWidth="1"/>' for c, w in enumerate(width)), "</cols><sheetData>"]
        for r, row in enumerate(rows, 1):
            x.append(f'<row r="{r}">')
            for c, v in enumerate(row):
                if v is None or v == "":
                    continue
                st = 1 if r == 1 else 2
                if isinstance(v, bool):
                    v = "yes" if v else "no"
                if isinstance(v, (int, float)) and v == v and abs(v) != float("inf"):
                    x.append(f'<c r="{col(c)}{r}" s="{st if r == 1 else 0}"><v>{v!r}</v></c>')
                else:
                    x.append(f'<c r="{col(c)}{r}" s="{st}" t="inlineStr"><is><t xml:space="preserve">{esc(str(v)[:32000])}</t></is></c>')
            x.append("</row>")
        x.append("</sheetData></worksheet>")
        parts[f"xl/worksheets/sheet{i}.xml"] = "".join(x)
    n = len(names)
    ss = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    parts |= {
        "[Content_Types].xml": _types([("/xl/workbook.xml", ss + "sheet.main+xml"), ("/xl/styles.xml", ss + "styles+xml")] + [(f"/xl/worksheets/sheet{i}.xml", ss + "worksheet+xml") for i in range(1, n + 1)]),
        "_rels/.rels": _rels([("rId1", "officeDocument", "xl/workbook.xml", False)]),
        "xl/workbook.xml": HEAD + f'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{REL}"><sheets>' + "".join(
            f'<sheet name="{attr(nm)}" sheetId="{i}" r:id="rId{i}"/>' for i, nm in enumerate(names, 1)) + "</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": _rels([(f"rId{i}", "worksheet", f"worksheets/sheet{i}.xml", False) for i in range(1, n + 1)] + [(f"rId{n + 1}", "styles", "styles.xml", False)]),
        "xl/styles.xml": HEAD + '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
        '<cellXfs count="3"><xf/><xf fontId="1" applyFont="1"/><xf applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs></styleSheet>',
    }
    return _zip(parts)


# ------------------------------------------------------------------------------------------------------- Word
def docx(blocks: list[dict], title: str) -> bytes:
    """blocks from documents.render(): h, p, li, quote, fig (png), table, ref."""
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body, media, rels = [], {}, [("rId1", "styles", "styles.xml", False), ("rId2", "numbering", "numbering.xml", False)]

    def link(url):
        for i, _, u, ext in rels:
            if ext and u == url:
                return i
        rels.append((f"rId{len(rels) + 1}", "hyperlink", url, True))
        return rels[-1][0]

    def runs(rs):
        out = []
        for r in rs:
            pr = ("<w:b/>" if r.get("b") else "") + ("<w:i/>" if r.get("i") else "") + ('<w:color w:val="2F6F8F"/>' if r.get("url") else "") + ('<w:vertAlign w:val="superscript"/>' if r.get("sup") else "")
            x = f'<w:r>{"<w:rPr>" + pr + "</w:rPr>" if pr else ""}<w:t xml:space="preserve">{esc(r["t"])}</w:t></w:r>'
            out.append(f'<w:hyperlink r:id="{link(r["url"])}">{x}</w:hyperlink>' if r.get("url") else x)
        return "".join(out)

    def para(rs, style=None, extra=""):
        return f'<w:p><w:pPr>{f"<w:pStyle w:val={chr(34)}{style}{chr(34)}/>" if style else ""}{extra}</w:pPr>{runs(rs)}</w:p>'
    body.append(para([{"t": title}], "Title"))
    for b in blocks:
        k = b["type"]
        if k == "h":
            body.append(para(b["runs"], f"Heading{min(3, b['level'])}"))
        elif k == "p":
            body.append(para(b["runs"]))
        elif k == "quote":
            body.append(para(b["runs"], "Quote"))
        elif k == "li":
            body.append(para(b["runs"], "ListParagraph", '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'))
        elif k == "ref":
            body.append(para(b["runs"], "Reference"))
        elif k == "fig" and b.get("png"):
            n = len(media) + 1
            media[f"word/media/image{n}.png"] = b["png"]
            rels.append((f"rId{len(rels) + 1}", "image", f"media/image{n}.png", False))
            w, h = png_size(b["png"])
            cx = 5943600
            cy = int(cx * h / w)
            if cy > 7600000:
                cx, cy = int(cx * 7600000 / cy), 7600000
            body.append(f'<w:p><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n}" name="Figure {n}" descr="{attr(b["caption"])}"/>'
                        f'<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                        f'<pic:nvPicPr><pic:cNvPr id="{n}" name="image{n}.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="{rels[-1][0]}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')
            body.append(para([{"t": b["caption"]}], "Caption"))
        elif k == "table":
            if b.get("caption"):
                body.append(para([{"t": b["caption"]}], "Caption"))
            nc = max(len(r) for r in [b["head"], *b["rows"]])
            cw = 9360 // nc
            cell = lambda t, hd: f'<w:tc><w:tcPr><w:tcW w:w="{cw}" w:type="dxa"/>{"<w:shd w:val=" + chr(34) + "clear" + chr(34) + " w:fill=" + chr(34) + "EEF2F3" + chr(34) + "/>" if hd else ""}</w:tcPr><w:p><w:pPr><w:pStyle w:val="Cell"/></w:pPr>{runs([{"t": t, "b": hd}])}</w:p></w:tc>'
            row = lambda r, hd=False: f'<w:tr>{"<w:trPr><w:tblHeader/></w:trPr>" if hd else ""}{"".join(cell("" if x is None else str(x), hd) for x in [*r, *[""] * (nc - len(r))])}</w:tr>'
            body.append('<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/><w:tblBorders>' + "".join(f'<w:{s} w:val="single" w:sz="4" w:color="C9D0D6"/>' for s in ("top", "bottom", "insideH")) + "</w:tblBorders></w:tblPr><w:tblGrid>"
                        + f'<w:gridCol w:w="{cw}"/>' * nc + "</w:tblGrid>" + row(b["head"], True) + "".join(row(r) for r in b["rows"]) + "</w:tbl>" + para([{"t": ""}]))
    doc = (HEAD + f'<w:document {W} xmlns:r="{REL}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"><w:body>{"".join(body)}'
           '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>')

    def style(i, name, size, bold=False, before=0, after=120, color=None, italic=False, base="Normal", ind=""):
        return (f'<w:style w:type="paragraph" w:styleId="{i}"{" w:default=" + chr(34) + "1" + chr(34) if i == "Normal" else ""}><w:name w:val="{name}"/>{"" if i == "Normal" else f"<w:basedOn w:val={chr(34)}{base}{chr(34)}/>"}<w:qFormat/>'
                f'<w:pPr>{"<w:keepNext/>" if name.startswith("heading") else ""}<w:spacing w:before="{before}" w:after="{after}"/>{ind}</w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>{"<w:b/>" if bold else ""}{"<w:i/>" if italic else ""}'
                f'{f"<w:color w:val={chr(34)}{color}{chr(34)}/>" if color else ""}<w:sz w:val="{size * 2}"/></w:rPr></w:style>')
    styles = HEAD + f"<w:styles {W}>" + "".join([
        style("Normal", "Normal", 11), style("Title", "Title", 22, True, 0, 240), style("Heading1", "heading 1", 16, True, 320, 100, "2F5F68"), style("Heading2", "heading 2", 13, True, 240, 80, "2F5F68"),
        style("Heading3", "heading 3", 11, True, 160, 60), style("Caption", "caption", 9, False, 60, 200, "5F6B77"), style("Quote", "Quote", 11, italic=True, ind='<w:ind w:left="567"/>'),
        style("ListParagraph", "List Paragraph", 11, after=60, ind='<w:ind w:left="567" w:hanging="283"/>'), style("Reference", "Bibliography", 10, after=60, ind='<w:ind w:left="425" w:hanging="425"/>'), style("Cell", "Table Text", 9, after=20)]) + "</w:styles>"
    num = (HEAD + f'<w:numbering {W}><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:pPr><w:ind w:left="567" w:hanging="283"/></w:pPr></w:lvl></w:abstractNum>'
           '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
    wm = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    return _zip({"[Content_Types].xml": _types([("/word/document.xml", wm + "document.main+xml"), ("/word/styles.xml", wm + "styles+xml"), ("/word/numbering.xml", wm + "numbering+xml")]),
                 "_rels/.rels": _rels([("rId1", "officeDocument", "word/document.xml", False)]), "word/document.xml": doc, "word/styles.xml": styles, "word/numbering.xml": num,
                 "word/_rels/document.xml.rels": _rels(rels), **media})


# ------------------------------------------------------------------------------------------------- PowerPoint
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
TREE = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'


def pptx(slides: list[dict], size=(960, 540)) -> bytes:
    """slides: [{bg?, items: [{kind: text, x,y,w,h, paras: [{runs, size, bold, color, bullet, align}]} | {kind: png, x,y,w,h, data, alt} |
    {kind: box, x,y,w,h, color, r?}]}], measured in points."""
    pm = "application/vnd.openxmlformats-officedocument.presentationml."
    parts, over = {}, [("/ppt/presentation.xml", pm + "presentation.main+xml"), ("/ppt/slideMasters/slideMaster1.xml", pm + "slideMaster+xml"), ("/ppt/slideLayouts/slideLayout1.xml", pm + "slideLayout+xml"),
                       ("/ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml")]
    e = lambda v: int(v * EMU)
    n_media = 0
    for i, s in enumerate(slides, 1):
        rel, shapes = [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml", False)], []
        for n, it in enumerate(s["items"], 2):
            pos = f'<a:off x="{e(it["x"])}" y="{e(it["y"])}"/><a:ext cx="{e(it["w"])}" cy="{e(it["h"])}"/>'
            if it["kind"] == "png":
                n_media += 1
                parts[f"ppt/media/image{n_media}.png"] = it["data"]
                rel.append((f"rId{len(rel) + 1}", "image", f"../media/image{n_media}.png", False))
                shapes.append(f'<p:pic><p:nvPicPr><p:cNvPr id="{n}" name="Picture {n}" descr="{attr(it.get("alt", ""))}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{rel[-1][0]}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                              f'<p:spPr><a:xfrm>{pos}</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
                continue
            fill = f'<a:solidFill><a:srgbClr val="{it["color"]}"/></a:solidFill>' if it["kind"] == "box" else "<a:noFill/>"
            ps = []
            for q in it.get("paras", []) or [{"runs": []}]:
                rs = "".join(f'<a:r><a:rPr lang="en-GB" sz="{int((q.get("size", 18)) * 100)}"{" b=" + chr(34) + "1" + chr(34) if r.get("b") or q.get("bold") else ""}{" i=" + chr(34) + "1" + chr(34) if r.get("i") else ""}{" baseline=" + chr(34) + "30000" + chr(34) if r.get("sup") else ""}>'
                             f'<a:solidFill><a:srgbClr val="{q.get("color", "26323E")}"/></a:solidFill><a:latin typeface="Calibri"/></a:rPr><a:t>{esc(r["t"])}</a:t></a:r>' for r in q["runs"])
                bl = '<a:buFont typeface="Arial"/><a:buChar char="•"/>' if q.get("bullet") else "<a:buNone/>"
                ind = ' marL="228600" indent="-228600"' if q.get("bullet") else ""
                ps.append(f'<a:p><a:pPr algn="{q.get("align", "l")}"{ind}><a:spcAft><a:spcPts val="{int(q.get("after", 6) * 100)}"/></a:spcAft>{bl}</a:pPr>{rs}</a:p>')
            shapes.append(f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="{"Box" if it["kind"] == "box" else "Text"} {n}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm>{pos}</a:xfrm><a:prstGeom prst="{"roundRect" if it.get("r") else "rect"}"><a:avLst/></a:prstGeom>{fill}<a:ln><a:noFill/></a:ln></p:spPr>'
                          f'<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="{it.get("anchor", "t")}"><a:normAutofit/></a:bodyPr><a:lstStyle/>{"".join(ps)}</p:txBody></p:sp>')
        parts[f"ppt/slides/slide{i}.xml"] = HEAD + f'<p:sld {A} {P} xmlns:r="{REL}"><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="{s.get("bg", "FFFFFF")}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree>{TREE}{"".join(shapes)}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
        parts[f"ppt/slides/_rels/slide{i}.xml.rels"] = _rels(rel)
        over.append((f"/ppt/slides/slide{i}.xml", pm + "slide+xml"))
    col = "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in {"dk1": "26323E", "lt1": "FFFFFF", "dk2": "2F5F68", "lt2": "F3F5F6", "accent1": "2F7F88", "accent2": "C9683F", "accent3": "C08A1E", "accent4": "4E9A7B", "accent5": "6B7785", "accent6": "D9A93C", "hlink": "2F6F8F", "folHlink": "6B7785"}.items())
    font = '<a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/>'
    ph = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    ln = f'<a:ln w="6350">{ph}</a:ln>'
    parts |= {
        "[Content_Types].xml": _types(over),
        "_rels/.rels": _rels([("rId1", "officeDocument", "ppt/presentation.xml", False)]),
        "ppt/presentation.xml": HEAD + f'<p:presentation {A} {P} xmlns:r="{REL}"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>' + "".join(f'<p:sldId id="{255 + i}" r:id="rId{i + 1}"/>' for i in range(1, len(slides) + 1))
        + f'</p:sldIdLst><p:sldSz cx="{e(size[0])}" cy="{e(size[1])}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": _rels([("rId1", "slideMaster", "slideMasters/slideMaster1.xml", False)] + [(f"rId{i + 1}", "slide", f"slides/slide{i}.xml", False) for i in range(1, len(slides) + 1)]),
        "ppt/slideMasters/slideMaster1.xml": HEAD + f'<p:sldMaster {A} {P} xmlns:r="{REL}"><p:cSld><p:spTree>{TREE}</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": _rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml", False), ("rId2", "theme", "../theme/theme1.xml", False)]),
        "ppt/slideLayouts/slideLayout1.xml": HEAD + f'<p:sldLayout {A} {P} xmlns:r="{REL}" type="blank"><p:cSld name="Blank"><p:spTree>{TREE}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>',
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": _rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml", False)]),
        "ppt/theme/theme1.xml": HEAD + f'<a:theme {A} name="EvidenceDesk"><a:themeElements><a:clrScheme name="EvidenceDesk">{col}</a:clrScheme><a:fontScheme name="EvidenceDesk"><a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme>'
        f'<a:fmtScheme name="EvidenceDesk"><a:fillStyleLst>{ph * 3}</a:fillStyleLst><a:lnStyleLst>{ln * 3}</a:lnStyleLst><a:effectStyleLst>{"<a:effectStyle><a:effectLst/></a:effectStyle>" * 3}</a:effectStyleLst><a:bgFillStyleLst>{ph * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>',
    }
    return _zip(parts)
