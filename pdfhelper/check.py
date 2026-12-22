"""Look inside a PDF for accessibility problems a program can detect."""
import re
from dataclasses import dataclass, field

import pikepdf
from pikepdf import Name

TEXT_OPS = {"Tj", "TJ", "'", '"'}
SAMPLE_PAGES = 20


@dataclass
class PdfInfo:
    pages: int = 0
    tagged: bool = False
    title: str = ""
    language: str = ""
    shows_title: bool = False
    has_text: bool = False
    has_images: bool = False
    has_form: bool = False
    figures: int = 0
    figures_without_alt: int = 0
    tables: int = 0
    encrypted: bool = False
    signed: bool = False
    year: int | None = None
    error: str = ""
    problems: list = field(default_factory=list)

    @property
    def scanned(self):
        return self.has_images and not self.has_text


def _content(obj, seen, depth=0):
    """Return (has text, has images) for a page or form XObject."""
    text = image = False
    try:
        text = any(str(i.operator) in TEXT_OPS for i in pikepdf.parse_content_stream(obj))
    except pikepdf.PdfError:
        pass
    raw = getattr(obj, "obj", obj)
    resources = raw.get("/Resources") if depth else obj.resources
    for x in ((resources or {}).get("/XObject") or {}).values():
        if x.objgen in seen:
            continue
        seen.add(x.objgen)
        if x.get("/Subtype") == Name.Image:
            image = True
        elif x.get("/Subtype") == Name.Form and depth < 5:
            t, i = _content(x, seen, depth + 1)
            text, image = text or t, image or i
    return text, image


def structure_elements(pdf):
    root = pdf.Root.get("/StructTreeRoot")
    if root is None:
        return
    stack, seen = [root.get("/K")], set()
    while stack:
        node = stack.pop()
        if isinstance(node, pikepdf.Array):
            stack.extend(node)
        elif isinstance(node, pikepdf.Dictionary):
            if node.is_indirect:
                if node.objgen in seen:
                    continue
                seen.add(node.objgen)
            if "/S" in node:
                yield node
            stack.append(node.get("/K"))


def check(path):
    info = PdfInfo()
    try:
        with pikepdf.open(path) as pdf:
            _inspect(pdf, info)
    except pikepdf.PasswordError:
        info.encrypted, info.error = True, "needs a password to open"
    except (pikepdf.PdfError, OSError, ValueError, TypeError, AttributeError) as exc:
        info.error = f"could not be read ({type(exc).__name__})"
    info.problems = [info.error] if info.error else find_problems(info)
    return info


def _inspect(pdf, info):
    root = pdf.Root
    info.pages, info.encrypted = len(pdf.pages), pdf.is_encrypted
    elements = list(structure_elements(pdf))
    mark = root.get("/MarkInfo") or {}
    info.tagged = bool(mark.get("/Marked", False)) and bool(elements)
    for e in elements:
        if e.S == Name.Figure:
            info.figures += 1
            if not str(e.get("/Alt", "")).strip() and not str(e.get("/ActualText", "")).strip():
                info.figures_without_alt += 1
        elif e.S == Name.Table:
            info.tables += 1
    info.title = str(pdf.docinfo.get("/Title", "")).strip()
    if not info.title:
        with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as meta:
            info.title = str(meta.get("dc:title") or "").strip()
    info.language = str(root.get("/Lang", "")).strip()
    info.shows_title = bool((root.get("/ViewerPreferences") or {}).get("/DisplayDocTitle", False))
    form = root.get("/AcroForm")
    if form is not None:
        info.has_form = len(form.get("/Fields") or []) > 0
        info.signed = bool(int(form.get("/SigFlags", 0)) & 1)
    seen = set()
    for page in list(pdf.pages)[:SAMPLE_PAGES]:
        text, image = _content(page, seen)
        info.has_text |= text
        info.has_images |= image
    for key in ("/ModDate", "/CreationDate"):
        found = re.match(r"D?:?((?:19|20)\d\d)", str(pdf.docinfo.get(key, "")))
        if found:
            info.year = int(found[1])
            break


def find_problems(i):
    out = []
    if i.scanned:
        out.append("Looks like a scan: no real text for a screen reader")
    if not i.tagged:
        out.append("No tags: headings, lists and reading order are missing")
    if not i.title:
        out.append("No document title")
    elif not i.shows_title:
        out.append("Title is not shown in the window bar")
    if not i.language:
        out.append("No document language")
    if i.figures_without_alt:
        out.append(f"{i.figures_without_alt} of {i.figures} tagged images have no description")
    return out
