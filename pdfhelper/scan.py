"""Find the PDFs linked from one website, politely."""
import time
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

USER_AGENT = "pdf-accessibility-helper/0.1"
MAX_HTML = 5 * 1024 * 1024
MAX_PDF = 50 * 1024 * 1024


@dataclass
class FoundPdf:
    url: str
    link_text: str = ""
    found_on: list = field(default_factory=list)
    external: bool = False


@dataclass
class ScanResult:
    pdfs: list
    pages_visited: int
    hit_limit: bool
    errors: list


def new_session():
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    return session


def is_pdf_url(url):
    return urlsplit(url).path.lower().endswith(".pdf")


def load_robots(session, root):
    robots = RobotFileParser()
    try:
        r = session.get(urljoin(root, "/robots.txt"), timeout=15)
    except requests.RequestException:
        robots.disallow_all = True
        return robots
    if r.status_code in (401, 403) or r.status_code >= 500:
        robots.disallow_all = True
    elif r.status_code >= 400:
        robots.allow_all = True
    else:
        robots.parse(r.text.splitlines())
    return robots


def read_limited(response, limit):
    data = bytearray()
    for chunk in response.iter_content(65536):
        data += chunk
        if len(data) > limit:
            raise ValueError(f"larger than {limit // 1024 // 1024} MB")
    return bytes(data)


def crawl(start_url, max_pages=50, delay=0.5, session=None):
    if urlsplit(start_url).scheme not in ("http", "https"):
        raise ValueError("The address must start with http:// or https://")
    session = session or new_session()
    first = session.get(start_url, timeout=20, stream=True)
    first.raise_for_status()
    start = urldefrag(first.url)[0]  # follow e.g. example.org -> www.example.org
    first.close()
    host = urlsplit(start).netloc
    robots = load_robots(session, start)
    delay = max(delay, float(robots.crawl_delay(USER_AGENT) or 0))

    queue, seen, pdfs, errors, visited = deque([start]), {start}, {}, [], 0
    if not robots.can_fetch(USER_AGENT, start):
        return ScanResult([], 0, False, [f"{start}: robots.txt does not allow scanning"])

    while queue and visited < max_pages:
        url = queue.popleft()
        if visited:
            time.sleep(delay)
        visited += 1
        try:
            with session.get(url, timeout=20, stream=True) as r:
                r.raise_for_status()
                if urlsplit(r.url).netloc != host:
                    continue
                kind = r.headers.get("Content-Type", "").lower()
                if "application/pdf" in kind:
                    pdfs.setdefault(url, FoundPdf(url))
                    continue
                if "html" not in kind:
                    continue
                base = r.url
                soup = BeautifulSoup(read_limited(r, MAX_HTML), "html.parser")
        except (requests.RequestException, ValueError) as exc:
            errors.append(f"{url}: {exc}")
            continue
        for a in soup.find_all("a", href=True):
            try:
                link = urldefrag(urljoin(base, a["href"].strip()))[0]
                parts = urlsplit(link)
            except ValueError:
                continue
            if parts.scheme not in ("http", "https"):
                continue
            if is_pdf_url(link):
                item = pdfs.setdefault(link, FoundPdf(link, external=parts.netloc != host))
                item.link_text = item.link_text or a.get_text(" ", strip=True)
                if base not in item.found_on:
                    item.found_on.append(base)
            elif parts.netloc == host and link not in seen:
                seen.add(link)
                if robots.can_fetch(USER_AGENT, link):
                    queue.append(link)

    for item in pdfs.values():
        if not item.external and not robots.can_fetch(USER_AGENT, item.url):
            errors.append(f"{item.url}: robots.txt does not allow downloading")
            item.external = True
    return ScanResult(list(pdfs.values()), visited, bool(queue), errors)


def download(url, dest, session=None):
    session = session or new_session()
    with session.get(url, timeout=30, stream=True) as r:
        r.raise_for_status()
        data = read_limited(r, MAX_PDF)
    if b"%PDF-" not in data[:1024]:
        raise ValueError("the link did not return a PDF")
    dest.write_bytes(data)
    return dest
