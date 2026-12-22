"""Write the results as an accessible web page and a spreadsheet file."""
import csv
from collections import Counter
from html import escape

CSS = """body{font:1rem/1.5 system-ui,sans-serif;margin:2rem auto;max-width:75rem;padding:0 1rem;color:#1b1b1b;background:#fff}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%}caption{text-align:left;font-weight:700;margin:.5rem 0}
th,td{border:1px solid #767676;padding:.5rem;text-align:left;vertical-align:top}thead th{background:#eef1f5}
tbody th{font-weight:600;overflow-wrap:anywhere;min-width:14rem}a{color:#0b4f9e}ul{margin:0;padding-left:1.2rem}
:focus-visible{outline:3px solid #0b4f9e;outline-offset:2px}"""


def _safe(value):
    """Stop a spreadsheet from running text taken from a website as a formula."""
    text = str(value)
    return "'" + text if text.lstrip()[:1] in ("=", "+", "-", "@") else text


def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        out = csv.writer(f)
        out.writerow(["Priority", "PDF", "Suggestion", "Why", "Problems", "Pages", "Year", "Linked from", "Fixed copy"])
        for r in rows:
            out.writerow([_safe(v) for v in (
                r["priority"], r["url"], r["action"], r["reason"], "; ".join(r["problems"]),
                r["pages"], r["year"] or "", " ".join(r["found_on"]), r["fixed"])])


def write_html(site, scan, rows, path):
    counts = Counter(r["action"] for r in rows)
    summary = "".join(f"<li>{escape(a)}: {n}</li>" for a, n in counts.most_common())
    body = []
    for r in rows:
        problems = "".join(f"<li>{escape(p)}</li>" for p in r["problems"])
        problems = f"<ul>{problems}</ul>" if problems else "None found"
        fixed = f"<br>Partly fixed copy, needs review: {escape(r['fixed'])}" if r["fixed"] else ""
        body.append(f"<tr><th scope=\"row\"><a href=\"{escape(r['url'])}\">{escape(r['name'])}</a></th>"
                    f"<td>{r['priority']}</td><td><strong>{escape(r['action'])}</strong><br>{escape(r['reason'])}{fixed}</td>"
                    f"<td>{problems}</td><td>{r['pages'] or 'Unknown'}</td><td>{r['year'] or 'Unknown'}</td></tr>")
    limit = "<p><strong>The scan stopped at its page limit, so there may be more PDFs.</strong></p>" if scan.hit_limit else ""
    errors = "".join(f"<li>{escape(e)}</li>" for e in scan.errors)
    errors = f"<h2>Could not be checked</h2><ul>{errors}</ul>" if errors else ""
    path.write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PDF accessibility report for {escape(site)}</title><style>{CSS}</style></head><body><main>
<h1>PDF accessibility report</h1><p>Site: {escape(site)}. Pages scanned: {scan.pages_visited}. PDFs found: {len(rows)}.</p>
{limit}<p>These are suggestions from automated checks. They do not show that a file is accessible or meets any law.
A person needs to review every file.</p>
<h2>Summary</h2><ul>{summary or '<li>No PDFs found</li>'}</ul>
<h2>PDFs, most urgent first</h2><div class="wrap" tabindex="0" role="region" aria-label="PDF results"><table>
<caption>Priority 1 is the most urgent</caption><thead><tr><th scope="col">PDF</th><th scope="col">Priority</th>
<th scope="col">Suggestion</th><th scope="col">Problems</th><th scope="col">Pages</th><th scope="col">Year</th></tr></thead>
<tbody>{''.join(body)}</tbody></table></div>{errors}</main></body></html>
""", encoding="utf-8")
