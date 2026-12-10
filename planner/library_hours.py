"""Answer campus study-hour questions from Columbia Libraries' public feed."""

from datetime import date, datetime, time, timedelta
import re
from zoneinfo import ZoneInfo

import httpx

from .guardrails import public_evidence_get
from .schema import Citation, Message
from .tracing import span


HOURS_SITE = "https://hours.library.columbia.edu"
NEW_YORK = ZoneInfo("America/New_York")
LIBRARIES = {
    "butler-24": "Butler Library building",
    "butler": "Butler Library circulation desk",
    "avery": "Avery Library",
    "lehman": "Lehman Library",
    "math": "Mathematics Library",
    "science-engineering": "Science & Engineering Library",
}
LIBRARY_NAMES = (
    ("butler", r"\bbutler\b.*\bcirculation\b"),
    ("butler-24", r"\bbutler\b"),
    ("avery", r"\bavery\b"),
    ("lehman", r"\blehman\b"),
    ("math", r"\b(?:math|mathematics) library\b"),
    ("science-engineering", r"\bscience (?:and|&) engineering\b"),
)
OPEN_NOW = re.compile(r"\b(?:right now|now|currently)\b", re.I)
HOURS = re.compile(r"\b(?:hours?|open|opens|closed?|closes|closing)\b", re.I)
DATED = re.compile(r"\b(?:today|tomorrow|\d{4}-\d{2}-\d{2})\b", re.I)
OTHER_DATE = re.compile(
    r"\b(?:yesterday|tonight|later|next|weekends?|monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday|on (?!campus\b)|(?:[01]?\d|2[0-3])\s*(?:a\.?m\.?|p\.?m\.?)\b)", re.I,
)
NOTICE = "Check the library’s published access rules before visiting."
DEFAULT_CITATION = Citation(id="columbia-library-hours", kind="policy", title="Columbia University Libraries hours",
                            url=f"{HOURS_SITE}/locations/")


def library_hours_question(question):
    """Keep routing limited to explicit library-hours questions."""
    if re.search(r"\b(?:courses?|classes|enrollment|register)\b", question, re.I):
        return False
    return bool(HOURS.search(question) and (
        re.search(r"\blibrar(?:y|ies)\b", question, re.I)
        or any(re.search(pattern, question, re.I) for _, pattern in LIBRARY_NAMES)
    ))


def hours_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("Unrecognized hours")
    return time.fromisoformat(value)


async def library_hours_answer(question, *, today=None, transport=None):
    today = datetime.now(NEW_YORK).date() if today is None else today
    codes = [slug for slug, pattern in LIBRARY_NAMES if re.search(pattern, question, re.I)]
    if "butler" in codes:
        codes.remove("butler-24")
    when = DATED.search(question)
    date_text = when[0].casefold() if when else ""
    now = bool(OPEN_NOW.search(question))
    if len(codes) > 1:
        return Message(message="Which one library should I check? You can also ask which libraries are open right now.",
                       citations=[DEFAULT_CITATION])
    undated_text = re.sub(r"\bon (?:today|tomorrow|\d{4}-\d{2}-\d{2})\b", "", question, flags=re.I)
    if OTHER_DATE.search(undated_text) or (date_text and now) or (not codes and not now):
        return Message(message="Ask which libraries are open right now, or name a library and ask for today, tomorrow, or a date in YYYY-MM-DD format.",
                       citations=[DEFAULT_CITATION])
    try:
        requested = (today + timedelta(days=date_text == "tomorrow") if date_text in {"", "today", "tomorrow"}
                     else date.fromisoformat(date_text))
    except ValueError:
        return Message(message="That date is invalid. Use a date in YYYY-MM-DD format.", citations=[DEFAULT_CITATION])
    slug = codes[0] if codes else None
    citation = (Citation(id=f"columbia-library-hours:{slug}", kind="policy", title=f"{LIBRARIES[slug]} hours",
                         url=f"{HOURS_SITE}/locations/{slug}") if slug else DEFAULT_CITATION)
    try:
        with span("tool", "Read published Columbia Libraries hours") as details:
            async with httpx.AsyncClient(timeout=5, transport=transport) as client:
                suffix = "open_now" if now else slug
                reply = await public_evidence_get(client, f"{HOURS_SITE}/api/v1/locations/{suffix}",
                                                  params=None if now else {"date": requested.isoformat()})
                details["http_status"] = reply.status_code
                reply.raise_for_status()
                if reply.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
                    raise ValueError("Expected JSON")
                data = reply.json()["data"]
            if not isinstance(data, dict):
                raise ValueError("Expected location data")
            if now:
                for code in LIBRARIES.keys() & data.keys():
                    row = data[code]
                    if not isinstance(row, dict):
                        raise ValueError("Expected open location hours")
                    hours_time(row.get("open_time"))
                    hours_time(row.get("close_time"))
                if slug:
                    wording = ("is listed as open right now" if slug in data else "is not listed as open right now")
                    message = f"{LIBRARIES[slug]} {wording}. {NOTICE}"
                else:
                    names = [name for code, name in LIBRARIES.items() if code in data]
                    message = ("Columbia currently lists these locations as open:\n\n"
                               + "\n".join(f"- {name}" for name in names) + f"\n\n{NOTICE}" if names else
                               "The live feed lists none of the locations I check as open right now.")
            else:
                rows = data.get(slug)
                if not isinstance(rows, list):
                    raise ValueError("Expected dated hours")
                row, = [row for row in rows if isinstance(row, dict) and row.get("date") == requested.isoformat()]
                if row.get("tbd") is not False or not isinstance(row.get("closed"), bool):
                    raise ValueError("Hours are unconfirmed")
                label = f"{LIBRARIES[slug]} on {requested:%A, %b %-d, %Y}"
                if row["closed"]:
                    message = f"{label} is listed as closed."
                else:
                    start, end = hours_time(row.get("open_time")), hours_time(row.get("close_time"))
                    if start == end and slug != "butler-24":
                        raise ValueError("Unclear daily hours")
                    if start == end:
                        message = f"{label} is listed as open for 24 hours beginning at {start:%-I:%M %p} ET."
                    else:
                        after_midnight = " the next day" if end < start else ""
                        message = f"{label} is open from {start:%-I:%M %p} to {end:%-I:%M %p}{after_midnight} ET."
                    message += f" {NOTICE}"
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        message = "I couldn’t verify those library hours from the live feed. Check Columbia Libraries’ hours page."
    return Message(message=message, citations=[citation])
