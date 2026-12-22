import argparse
import re
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

import requests

from .check import PdfInfo, check
from .fix import CannotFix, fix
from .report import write_csv, write_html
from .scan import crawl, download, new_session
from .triage import FIX, OLD, recommend


def file_name(url, number):
    name = unquote(urlsplit(url).path).rsplit("/", 1)[-1]
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", re.sub(r"\.pdf$", "", name, flags=re.I)).strip(".-")
    return f"{number:03d}-{stem[:80] or 'document'}.pdf"


def run_scan(args):
    out = Path(args.output)
    (out / "originals").mkdir(parents=True, exist_ok=True)
    session = new_session()
    print(f"Scanning up to {args.max_pages} pages of {args.url} ...")
    scan = crawl(args.url, args.max_pages, args.delay, session)
    print(f"Visited {scan.pages_visited} pages and found {len(scan.pdfs)} PDFs.")
    rows, checked, fixed_count = [], 0, 0
    for number, item in enumerate(scan.pdfs, 1):
        name = unquote(urlsplit(item.url).path).rsplit("/", 1)[-1] or item.url
        row = dict(url=item.url, name=item.link_text or name, found_on=item.found_on, fixed="",
                   problems=[], pages=0, year=None)
        info, note = PdfInfo(), ""
        if item.external:
            note = "On another website, or blocked by robots.txt, so it was not downloaded."
        elif checked >= args.max_pdfs:
            note = "Not checked because the PDF limit was reached."
        else:
            checked += 1
            time.sleep(args.delay)
            path = out / "originals" / file_name(item.url, number)
            try:
                download(item.url, path, session)
                info = check(path)
            except (requests.RequestException, ValueError, OSError) as exc:
                note = f"Could not be downloaded: {exc}"
        if note:
            row.update(action="Not checked", reason=note, priority=5)
        else:
            action, reason, priority = recommend(info)
            row.update(action=action, reason=reason, priority=priority, problems=info.problems,
                       pages=info.pages, year=info.year)
            if action in (FIX, OLD) and fixed_count < args.fix:
                try:
                    done = fix(path, out / "fixed" / path.name, args.lang,
                               info.title or item.link_text or None, args.tagger_jar, args.java)
                    row["fixed"] = str(done.output.relative_to(out))
                    fixed_count += 1
                except CannotFix as exc:
                    row["reason"] += f" Not fixed automatically: {exc}."
        rows.append(row)
    rows.sort(key=lambda r: (r["priority"], r["name"].lower()))
    write_csv(rows, out / "report.csv")
    write_html(args.url, scan, rows, out / "report.html")
    print(f"Checked {checked} PDFs and made {fixed_count} partly fixed copies.\nReport: {(out / 'report.html').resolve()}")
    return 0


def run_check(args):
    failed = False
    for path in args.files:
        info = check(path)
        failed |= bool(info.error)
        action, reason, _ = recommend(info)
        print(f"{path}\n  Suggestion: {action}. {reason}")
        for p in info.problems:
            print(f"  - {p}")
    return int(failed)


def run_fix(args):
    source = Path(args.file)
    output = Path(args.output) if args.output else source.with_name(f"{source.stem}-fixed.pdf")
    if output.exists():
        raise CannotFix(f"{output} already exists; choose another name with -o")
    done = fix(source, output, args.lang, args.title, args.tagger_jar, args.java)
    print(f"Saved {done.output}")
    for c in done.changes:
        print(f"  Changed: {c}")
    for p in done.remaining:
        print(f"  Still to do: {p}")
    print("  A person needs to review this file before it is published.")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="pdfhelper", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    def fixing(s):
        s.add_argument("--lang", help="language of the documents, such as en-US (never guessed)")
        s.add_argument("--tagger-jar", help="path to an OpenDataLoader PDF Accessure jar (experimental)")
        s.add_argument("--java", default="java", help="path to the Java program")

    s = sub.add_parser("scan", help="scan a website for PDFs and write a report")
    s.add_argument("url")
    s.add_argument("-o", "--output", default="results")
    s.add_argument("--max-pages", type=int, default=50)
    s.add_argument("--max-pdfs", type=int, default=25)
    s.add_argument("--delay", type=float, default=0.5, help="seconds between requests")
    s.add_argument("--fix", type=int, default=0, metavar="N", help="make fixed copies of up to N files")
    fixing(s)
    s.set_defaults(run=run_scan)
    s = sub.add_parser("check", help="check PDFs on this computer")
    s.add_argument("files", nargs="+")
    s.set_defaults(run=run_check)
    s = sub.add_parser("fix", help="make a partly fixed copy of one PDF")
    s.add_argument("file")
    s.add_argument("-o", "--output")
    s.add_argument("--title")
    fixing(s)
    s.set_defaults(run=run_fix)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except (CannotFix, ValueError, requests.RequestException) as exc:
        print(f"Problem: {exc}", file=sys.stderr)
        return 1
