"""Suggest what to do with each PDF. A person makes the final decision."""
from datetime import date

FINE, FIX, WEB, OLD, SPECIALIST = (
    "No automatic problems found", "Fix", "Turn into a web page",
    "Check if still needed", "Needs a specialist")


def recommend(info, today=None, old_years=5):
    """Return (action, reason, priority). Priority 1 is the most urgent."""
    age = (today or date.today()).year - info.year if info.year else None
    if info.error:
        return SPECIALIST, f"The file {info.error}.", 2
    if info.has_form:
        if info.problems:
            return SPECIALIST, "People fill this in, so field labels and order need testing by hand.", 1
        return FINE, "Still test the form fields with a keyboard and screen reader.", 3
    if not info.problems:
        return FINE, "Automated checks can miss problems, so give it a quick human check.", 4
    if age is not None and age >= old_years:
        # Age alone cannot show that a file is unused, so ask instead of advising deletion.
        return OLD, (f"Last changed about {age} years ago. If people still use it, fix it. If not, consider "
                     "deleting it. If it is kept only as a record, ask whoever handles compliance "
                     "if a legal exception applies."), 2
    if info.scanned:
        return SPECIALIST, "It is a picture of text and needs text recognition or the original file.", 1
    if not info.tagged and info.pages <= 4:
        return WEB, "It is short, and a web page is usually easier to use and maintain.", 2
    return FIX, "It is recent and has problems to fix.", 1 if not info.tagged else 2
