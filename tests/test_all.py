import csv
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name, String
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from pdfhelper import fix as fix_module
from pdfhelper.check import PdfInfo, check
from pdfhelper.cli import main
from pdfhelper.fix import CannotFix, fix
from pdfhelper.report import _safe
from pdfhelper.scan import crawl
from pdfhelper.triage import FINE, FIX, OLD, SPECIALIST, WEB, recommend


def make_pdf(path, pages=6, text=True):
    c = canvas.Canvas(str(path))
    c.setTitle("")
    for n in range(pages):
        if text:
            c.drawString(72, 720, f"Page {n + 1}")
        else:
            c.drawImage(ImageReader(Image.new("RGB", (20, 20), "gray")), 72, 600)
        c.showPage()
    c.save()
    return path


def make_tagged(path, alt=None):
    make_pdf(path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        fig = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure))
        if alt:
            fig.Alt = String(alt)
        pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=Array([fig])))
        fig.P = pdf.Root.StructTreeRoot
        fig.K = Array([fig])  # a loop, which must not hang the checker
        pdf.Root.MarkInfo = Dictionary(Marked=True)
        pdf.save(path)
    return path


def test_untagged_text(tmp_path):
    i = check(make_pdf(tmp_path / "a.pdf"))
    assert (i.pages, i.has_text, i.tagged, i.scanned, i.error) == (6, True, False, False, "")
    assert len(i.problems) == 3


def test_scan_detected(tmp_path):
    assert check(make_pdf(tmp_path / "a.pdf", text=False)).scanned


@pytest.mark.parametrize("alt,missing", [(None, 1), ("A map", 0)])
def test_alt_text(tmp_path, alt, missing):
    i = check(make_tagged(tmp_path / "a.pdf", alt))
    assert i.tagged and i.figures == 1 and i.figures_without_alt == missing


def test_bad_file(tmp_path):
    p = tmp_path / "bad.pdf"
    p.write_bytes(b"not a pdf")
    assert check(p).error
    with pytest.raises(CannotFix):
        fix(p, tmp_path / "out.pdf")


def test_fix_is_honest_and_keeps_original(tmp_path):
    src = make_pdf(tmp_path / "town_budget-2026.pdf")
    before = src.read_bytes()
    r = fix(src, tmp_path / "out.pdf", language="en-US")
    i = check(r.output)
    assert (i.title, i.language, i.shows_title) == ("Town budget 2026", "en-US", True)
    assert not i.tagged and len(r.remaining) == 1 and "No tags" in r.remaining[0]
    assert src.read_bytes() == before


def test_language_never_guessed(tmp_path):
    r = fix(make_pdf(tmp_path / "a.pdf"), tmp_path / "b.pdf")
    assert "No document language" in r.remaining


def test_fix_refuses_same_file_encrypted_and_signed(tmp_path):
    src = make_pdf(tmp_path / "a.pdf")
    with pytest.raises(CannotFix):
        fix(src, src)
    with pikepdf.open(src) as pdf:
        pdf.save(tmp_path / "enc.pdf", encryption=pikepdf.Encryption(owner="x", user=""))
        pdf.Root.AcroForm = Dictionary(SigFlags=3, Fields=Array([]))
        pdf.save(tmp_path / "signed.pdf")
    for name in ("enc.pdf", "signed.pdf"):
        with pytest.raises(CannotFix):
            fix(tmp_path / name, tmp_path / "out.pdf")


def test_tagger_command(tmp_path, monkeypatch):
    src = make_pdf(tmp_path / "a.pdf")

    def fake(cmd, **kw):
        make_tagged(__import__("pathlib").Path(cmd[cmd.index("-o") + 1]) / "a_tagged.pdf")
        return __import__("subprocess").CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(fix_module.subprocess, "run", fake)
    r = fix(src, tmp_path / "out.pdf", tagger_jar="engine.jar")
    assert check(r.output).tagged and "Added draft tags" in r.changes


@pytest.mark.parametrize("kw,expected", [
    (dict(pages=2), WEB), (dict(pages=9), FIX), (dict(pages=9, year=2019), OLD),
    (dict(pages=9, year=2010), OLD), (dict(pages=9, year=2010, has_form=True), SPECIALIST),
    (dict(pages=9, has_images=True), SPECIALIST), (dict(error="broken"), SPECIALIST),
    (dict(problems=[]), FINE)])
def test_triage(kw, expected):
    info = PdfInfo(**{"problems": ["x"], **kw})
    if not kw.get("has_images"):
        info.has_text = True
    assert recommend(info, date(2026, 12, 22))[0] == expected


def test_spreadsheet_formula_is_disarmed():
    assert _safe("=HYPERLINK(1)").startswith("'") and _safe("Budget") == "Budget"


@pytest.fixture
def site(tmp_path):
    pdf = make_pdf(tmp_path / "s.pdf").read_bytes()
    hits = []
    pages = {
        "/": b'<a href="/two">2</a><a href="/private/x">p</a><a href="/budget.pdf#page=2">=Budget &lt;b&gt;</a>'
             b'<a href="https://elsewhere.invalid/x.pdf">other</a><a href="mailto:a@b.c">m</a>',
        "/two": b'<a href="/budget.pdf">again</a><a href="/">home</a><a href="/download">d</a><a href="/fake.pdf">f</a>',
        "/robots.txt": b"User-agent: *\nDisallow: /private/\n", "/fake.pdf": b"<html>"}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            is_pdf = self.path in ("/budget.pdf", "/download")
            body = pdf if is_pdf else pages.get(self.path)
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "application/pdf" if is_pdf else "text/html")
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/", hits
    server.shutdown()


def test_crawl(site):
    url, hits = site
    r = crawl(url, delay=0)
    assert sorted(p.url.rsplit("/", 1)[-1] for p in r.pdfs) == ["budget.pdf", "download", "fake.pdf", "x.pdf"]
    budget = next(p for p in r.pdfs if p.url.endswith("budget.pdf"))
    assert len(budget.found_on) == 2
    assert "/private/x" not in hits and not r.hit_limit
    assert crawl(url, max_pages=1, delay=0).hit_limit


def test_scan_command(site, tmp_path):
    out = tmp_path / "results"
    assert main(["scan", site[0], "-o", str(out), "--delay", "0", "--fix", "1", "--lang", "en"]) == 0
    html = (out / "report.html").read_text()
    assert "=Budget &lt;b&gt;" in html and "<b>" not in html
    assert len(list((out / "fixed").glob("*.pdf"))) == 1
    with open(out / "report.csv", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 4 and sum(r["Suggestion"] == "Not checked" for r in rows) == 2
