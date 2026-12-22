"""Apply the safe fixes to a copy of a PDF. The original is never changed."""
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pikepdf
from pikepdf import Dictionary, Name, String

from .check import check


class CannotFix(Exception):
    pass


@dataclass
class FixResult:
    output: Path
    changes: list
    remaining: list


def title_from_name(path):
    words = re.sub(r"[-_\s]+", " ", Path(path).stem).strip()
    return words[:1].upper() + words[1:]


def add_tags(source, folder, jar, java="java"):
    """Run a separately installed OpenDataLoader PDF Accessure jar."""
    cmd = [java, "-jar", str(jar), "--format", "tagged-pdf", "-o", str(folder), str(source)]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CannotFix(f"the tagging engine did not run: {exc}") from exc
    result = Path(folder) / f"{Path(source).stem}_tagged.pdf"
    if done.returncode or not result.exists():
        raise CannotFix(f"the tagging engine failed: {done.stderr.strip()[-300:]}")
    return result


def fix(source, output, language=None, title=None, tagger_jar=None, java="java"):
    source, output = Path(source), Path(output)
    if source.resolve() == output.resolve():
        raise CannotFix("the fixed copy must have a different name from the original")
    before = check(source)
    if before.error:
        raise CannotFix(f"the file {before.error}")
    if before.encrypted:
        raise CannotFix("the file has security restrictions; ask its owner for an unlocked copy")
    if before.signed:
        raise CannotFix("the file is digitally signed, and changing it would break the signature")

    changes = []
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        working = source
        if tagger_jar and not before.tagged and not before.scanned:
            working = add_tags(source, tmp, tagger_jar, java)
            changes.append("Added draft tags")
        saved = Path(tmp) / "result.pdf"
        with pikepdf.open(working) as pdf:
            new_title = title or before.title or title_from_name(source)
            if new_title != before.title:
                changes.append(f"Set the title to “{new_title}”")
            pdf.docinfo["/Title"] = String(new_title)
            with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
                meta["dc:title"] = new_title
            if not before.shows_title:
                if "/ViewerPreferences" not in pdf.Root:
                    pdf.Root.ViewerPreferences = Dictionary()
                pdf.Root.ViewerPreferences.DisplayDocTitle = True
                changes.append("Made the title show in the window bar")
            if language and language != before.language:
                pdf.Root.Lang = String(language)
                changes.append(f"Set the language to {language}")
            elif before.language:
                pdf.Root.Lang = String(before.language)
            # Tab order can only follow the tags when tags exist.
            if "/StructTreeRoot" in pdf.Root:
                pages = [p for p in pdf.pages if p.obj.get("/Annots") and p.obj.get("/Tabs") != Name.S]
                for page in pages:
                    page.obj.Tabs = Name.S
                if pages:
                    changes.append(f"Set the tab order on {len(pages)} page(s)")
            pdf.save(saved)
        shutil.copyfile(saved, output)
    return FixResult(output, changes, check(output).problems)
