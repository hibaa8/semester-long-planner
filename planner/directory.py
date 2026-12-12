"""Read Columbia Directory of Classes data without treating stale seats as live."""

from datetime import datetime, timezone
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re

import httpx

from .guardrails import public_evidence_get
from .schema import Citation, Section
from .tracing import span


DIRECTORY_URL = "https://academic.cuit.columbia.edu/opendataservice/doc/json"
DEFAULT_BACKUP = ".planner/course-directory-backup.json"
DIRECTORY_COURSE = re.compile(r"([A-Z]{2,5})([0-9]{4})([A-Z]{1,2})([A-Z0-9]{3})")
DAY_PATTERN = re.compile(r"^\s*([MTWRFSU ]+?)\s+(\d{1,2}:\d{2}[AP])\s*-\s*(\d{1,2}:\d{2}[AP])", re.ASCII)
BULLETIN_INDEX_PATH = Path(__file__).with_name("resources") / "columbia-bulletin-index.json"


def registrar_term(term: str) -> str:
    year, season = term.split("-")
    return f"{year}{dict(spring=1, summer=2, fall=3)[season]}"


def matching_rows(data, term):
    code = registrar_term(term)
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict) and str(row.get("Term")) == code]


async def directory_rows(client: httpx.AsyncClient, term, *, source="auto", stored=None):
    if source in {"auto", "live"}:
        with span("tool", "Fetch Columbia Course Directory API", term=term) as trace:
            try:
                response = await public_evidence_get(client, DIRECTORY_URL, params={"Term": registrar_term(term)})
                trace["http_status"] = response.status_code
                if response.is_success and "json" in response.headers.get("content-type", "").lower():
                    rows = matching_rows(response.json(), term)
                    trace["matching_rows"] = len(rows)
                    if rows:
                        return rows, "live_api", datetime.now(timezone.utc)
                elif response.is_redirect:
                    trace["outcome"] = "authentication_or_redirect"
                else:
                    trace["outcome"] = "non_json_response"
            except (httpx.HTTPError, ValueError):
                trace["outcome"] = "unavailable"
    if source == "live":
        return [], "unavailable", None

    if source in {"auto", "stored"} and stored is not None:
        with span("tool", "Read stored Directory snapshot", term=term) as trace:
            rows, observed_at = await stored(term)
            trace["matching_rows"] = len(rows)
            if rows:
                return rows, "postgres_snapshot", observed_at
    if source == "stored":
        return [], "unavailable", None

    with span("tool", "Read local Columbia Directory backup", term=term) as trace:
        path = Path(os.getenv("PLANNER_DIRECTORY_BACKUP", DEFAULT_BACKUP)).expanduser()
        try:
            with path.open(encoding="utf-8") as stream:
                data = json.load(stream)
                as_of = datetime.fromtimestamp(os.fstat(stream.fileno()).st_mtime, timezone.utc)
            rows = matching_rows(data, term)
        except (OSError, ValueError):
            rows, as_of = [], None
        trace["matching_rows"] = len(rows)
        return (rows, "local_backup", as_of) if rows else ([], "bulletin", None)


@lru_cache(maxsize=1)
def bulletin_index():
    if not BULLETIN_INDEX_PATH.is_file():
        return {}
    return json.loads(BULLETIN_INDEX_PATH.read_text(encoding="utf-8"))["courses"]


@lru_cache(maxsize=1)
def bulletin_index_fingerprint():
    return sha256(BULLETIN_INDEX_PATH.read_bytes()).hexdigest() if BULLETIN_INDEX_PATH.is_file() else ""


def merge_directory(sections, rows, term, expand_meetings, *, templates=None, live=True):
    """Enrich or add sections using term and call number plus a verified course rule."""
    result = {section.id: section for section in sections}
    by_course = {**(templates or {}), **{section.course_id: section for section in result.values()}}
    course_evidence = bulletin_index()
    by_number = defaultdict(list)
    for code in by_course.keys() | course_evidence.keys():
        subject, number = code.split()
        by_number[subject, number[-4:]].append(code)
    for row in matching_rows(rows, term):
        course = DIRECTORY_COURSE.fullmatch(str(row.get("Course", "")))
        call = str(row.get("CallNumber", ""))
        if not course or not re.fullmatch(r"\d{5}", call):
            continue
        id_ = f"{term}:{call}"
        previous = result.get(id_)
        code = previous.course_id if previous else f"{course[1]} {course[3]}{course[2]}"
        if not previous and code != "COMS W4995" and code not in by_course and code not in course_evidence:
            options = by_number[course[1], course[2]]
            division = row.get("DivisionCode")
            if division in {"CC", "GS", "BC"}:
                options = [code for code in options if code.split()[1].startswith(division)]
            else:
                options = [code for code in options if not code.split()[1].startswith(("CC", "GS", "BC"))]
            if len(options) == 1:
                code = options[0]
        template = previous or by_course.get(code)
        evidence = course_evidence.get(code)
        if not template and evidence:
            url, credits, prerequisites = evidence[:3]
            template = Section(
                id=code, course_id=code, title=(evidence[3] if len(evidence) >= 5 else str(row.get("CourseTitle") or code)).strip(),
                credits=credits, status="unknown", meetings=None, prerequisites=prerequisites,
                source=Citation(id=code, kind="section", title=code, url=url),
            )
        if not template:
            continue
        status = {"O": "open", "F": "closed", "C": "closed", "B": "closed"}.get(
            row.get("EnrollmentStatus"), "unknown"
        )
        enrolled, capacity = (str(row.get(key, "")).strip() for key in ("NumEnrolled", "MaxSize"))
        size = int(capacity) if re.fullmatch(r"[0-9]{1,6}", capacity) else 0
        count = int(enrolled) if re.fullmatch(r"[0-9]{1,6}", enrolled) else None
        if size and count is not None and size <= count:
            status = "closed"
        if not live and previous and previous.status == "closed":
            status = "closed"
        invalid_metadata = (row.get("Approval") or row.get("SubtermCode")
                            or row.get("TypeCode") not in ({"LC", "SM", "CL", "LB"} if code.startswith("MECE ") else {"LC", "SM", "CL"}))
        fixed = str(row.get("NumFixedUnits", ""))
        credits = int(fixed) / 10 if re.fullmatch(r"\d{3}", fixed) else None
        if not credits or invalid_metadata:
            status = "unknown" if status == "open" else status
        meeting_times = {}
        for index in range(1, 7):
            text = str(row.get(f"Meets{index}", "")).strip()
            if not text:
                continue
            match = DAY_PATTERN.match(text)
            if not match or row.get("SubtermCode"):
                meeting_times.clear()
                break
            days = match[1].replace("R", "Th").replace("S", "Sa").replace("U", "Su")
            expanded = expand_meetings([f"{days} {match[2]}m - {match[3]}m"], term)
            if not expanded:
                meeting_times.clear()
                break
            location = text[match.end():].strip()
            for meeting in expanded:
                key = (meeting.start, meeting.end)
                _, locations = meeting_times.setdefault(key, (meeting, set()))
                if location and not re.search(r"\b[BR]?(?:TBA|TBD)\b", location, re.I):
                    locations.add(location)
        # Duplicate slots are sometimes published with both a temporary and a final room.
        meetings = [meeting.model_copy(update={"location": next(iter(locations)) if len(locations) == 1 else None})
                    for meeting, locations in meeting_times.values()]
        instructor = str(row.get("Instructor1Name") or "").strip()
        if previous and row.get("Instructor2Name"):
            instructor = previous.instructor
        subtitle = str(row.get("CourseSubtitle") or "").strip()
        topic_title = subtitle if code == "COMS W4995" and subtitle else template.title
        result[id_] = template.model_copy(update={
            "id": id_, "status": status, "credits": credits or template.credits, "title": topic_title,
            "catalog_terms": template.catalog_terms or (evidence[4] if evidence and len(evidence) >= 5 else []),
            "catalog_expectations": template.catalog_expectations or (evidence[5] if evidence and len(evidence) >= 6 else []),
            "instructor": instructor or template.instructor,
            "enrolled": count, "capacity": size or None,
            "meetings": meetings or None,
            "source": Citation(
                id=id_, kind="section", title=f"{code} section {course[4]}",
                url="https://vergil.columbia.edu/vergil/class/" + registrar_term(term) + "/" + call,
            ),
        })
    return list(result.values())
