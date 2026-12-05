"""Course Directory refresh and the private Postgres catalog repository."""

import argparse
import asyncio
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re

import httpx
import psycopg2
from psycopg2.extras import Json, execute_values

from .config import load_settings
from .directory import DEFAULT_BACKUP, directory_rows, registrar_term
from .schema import Candidate, ProfileSettings, ScheduleResult, ScoredCandidate, Section


TERM_PATTERN = r"^20[0-9]{2}-(spring|summer|fall)$"
SEASONS = {"1": "spring", "2": "summer", "3": "fall"}


def clean(row, key):
    value = row.get(key)
    return (str(value).strip() or None) if value is not None else None


def units(row, key):
    value = clean(row, key)
    return int(value) / 10 if value and value.isascii() and value.isdecimal() else None


def count(row, key):
    value = clean(row, key)
    return int(value) if value and value.isascii() and value.isdecimal() else None


def section_payload(row):
    full = clean(row, "Course")
    call = clean(row, "CallNumber")
    if not full or len(full) < 4 or not call or not re.fullmatch(r"[0-9]{5}", call):
        raise ValueError("A Directory row is missing a usable course code or call number.")
    course = full[:-3].strip()
    parts = re.fullmatch(r"([A-Z]{2,5})([0-9]{4})([A-Z]{1,2})", course)
    display_code = f"{parts[1]} {parts[3]}{parts[2]}" if parts else course
    instructors = [value for i in range(1, 5) if (value := clean(row, f"Instructor{i}Name"))]
    meetings = {str(i): value for i in range(1, 7) if (value := clean(row, f"Meets{i}"))}
    return [
        course, display_code, clean(row, "CourseTitle") or display_code,
        clean(row, "DepartmentCode"), clean(row, "DepartmentName"),
        call, full, clean(row, "CampusCode"), clean(row, "SchoolCode"), clean(row, "DivisionCode"),
        clean(row, "SubtermCode"), clean(row, "TypeCode"), clean(row, "Approval"), clean(row, "EnrollmentStatus"),
        count(row, "NumEnrolled"), count(row, "MaxSize"), units(row, "NumFixedUnits"),
        units(row, "MinUnits"), units(row, "MaxUnits"), instructors, meetings,
        clean(row, "ExamMeet"), clean(row, "ExamDate"),
    ]


def load_backup(path):
    with Path(path).open(encoding="utf-8") as stream:
        rows = json.load(stream)
        date = datetime.fromtimestamp(os.fstat(stream.fileno()).st_mtime, timezone.utc)
    if not isinstance(rows, list):
        raise ValueError("Expected a Directory export containing a JSON array.")
    grouped = {}
    for row in rows:
        code = row.get("Term") if isinstance(row, dict) else None
        if not isinstance(code, str) or not re.fullmatch(r"20[0-9]{2}[123]", code):
            raise ValueError("The Directory backup contains an invalid term code.")
        grouped.setdefault(f"{code[:4]}-{SEASONS[code[-1]]}", []).append(row)
    return grouped, date


def filter_rows(rows, query, limit, offset):
    wanted = re.sub(r"[^A-Z0-9]", "", (query or "").upper())
    found = []
    for raw in rows:
        fields = section_payload(raw)
        search = " ".join(str(value or "") for value in (fields[0], fields[1], fields[2], fields[3], fields[5])).upper()
        if not wanted or wanted in re.sub(r"[^A-Z0-9]", "", search):
            found.append({
                "course_code": fields[1], "title": fields[2], "department": fields[3],
                "call_number": fields[5], "section_code": fields[6], "campus": fields[7],
                "school": fields[8], "subterm": fields[10], "type": fields[11],
                "approval": fields[12], "availability": fields[13], "enrolled": fields[14],
                "capacity": fields[15], "credits": fields[16], "min_credits": fields[17],
                "max_credits": fields[18], "instructors": fields[19], "meetings": fields[20],
            })
    return len(found), found[offset:offset + limit]


class CatalogDatabase:
    def __init__(self, dsn, *, sslmode="verify-full"):
        self.dsn = dsn
        self.sslmode = sslmode

    def connect(self):
        # The local isolated SQL test opts into a Unix socket without TLS.
        settings = {"sslmode": self.sslmode, "connect_timeout": 5}
        if self.sslmode == "verify-full":
            import certifi
            configured = os.getenv("PLANNER_CATALOG_SSLROOTCERT")
            hostname = psycopg2.extensions.parse_dsn(self.dsn).get("host", "")
            supabase_host = hostname.endswith((".supabase.co", ".pooler.supabase.com"))
            if supabase_host and (not configured or (os.getenv("VERCEL") == "1" and not Path(configured).is_file())):
                configured = str(Path(__file__).with_name("resources") / "supabase-root-2021.pem")
            settings["sslrootcert"] = configured or certifi.where()
        return psycopg2.connect(self.dsn, **settings)

    def save_preferences(self, owner, profile, *, connection=None):
        with self._write_cursor(connection) as cur:
            cur.execute("INSERT INTO planner.users (id) VALUES (%s) ON CONFLICT DO NOTHING", (str(owner),))
            cur.execute("""
                INSERT INTO planner.preferences
                    (user_id, school, major, class_year, target_term_code, graduation_term_code,
                     max_credits, interests, completed_course_codes, preferred_workflow, preferred_workload)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    school = EXCLUDED.school, major = EXCLUDED.major, class_year = EXCLUDED.class_year,
                    target_term_code = EXCLUDED.target_term_code,
                    graduation_term_code = EXCLUDED.graduation_term_code, max_credits = EXCLUDED.max_credits,
                    interests = EXCLUDED.interests, completed_course_codes = EXCLUDED.completed_course_codes,
                    preferred_workflow = EXCLUDED.preferred_workflow, preferred_workload = EXCLUDED.preferred_workload,
                    updated_at = now()
                """, (str(owner), profile.school, profile.major, profile.year, registrar_term(profile.term),
                      registrar_term(profile.graduation_term), profile.max_credits, profile.interests,
                      profile.completed_course_codes, profile.preferred_workflow, profile.preferred_workload))

    @contextmanager
    def _write_cursor(self, connection=None):
        if connection is not None:
            with connection.cursor() as cursor:
                yield cursor
        else:
            with closing(self.connect()) as conn, conn, conn.cursor() as cursor:
                yield cursor

    def save_schedule(self, owner, inputs, result, *, selected=False, connection=None):
        owner, plan = str(owner), str(result.plan_id)
        term = registrar_term(inputs.term)
        status = "selected" if selected else "draft"
        sections = result.recommended.candidate.sections
        details = []
        for position, section in enumerate(sections):
            section_term, _, call = section.id.partition(":")
            if section_term != inputs.term or not re.fullmatch(r"\d{5}", call):
                # A verified snapshot can have sections absent from the relational catalog mirror.
                # Its full schedule remains in the owner-scoped operational store.
                return
            details.append((plan, owner, term, call, position, Json(section.model_dump(mode="json"))))
        with self._write_cursor(connection) as cur:
            cur.execute("SELECT call_number FROM planner.classes WHERE term_code = %s AND call_number = ANY(%s)",
                        (term, [detail[3] for detail in details]))
            if len(cur.fetchall()) != len(details):
                return
            cur.execute("INSERT INTO planner.users (id) VALUES (%s) ON CONFLICT DO NOTHING", (owner,))
            cur.execute("SELECT id FROM planner.users WHERE id = %s FOR UPDATE", (owner,))
            if selected:
                cur.execute("""
                    UPDATE planner.schedules SET status = 'archived'
                    WHERE user_id = %s AND term_code = %s AND status = 'selected' AND id <> %s
                    """, (owner, term, plan))
            cur.execute("""
                INSERT INTO planner.schedules (id, user_id, term_code, status, score, selected_at)
                VALUES (%s, %s, %s, %s, %s, CASE WHEN %s THEN now() END)
                ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status, score = EXCLUDED.score,
                    selected_at = EXCLUDED.selected_at
                WHERE planner.schedules.user_id = EXCLUDED.user_id
                    AND planner.schedules.term_code = EXCLUDED.term_code
                RETURNING id
                """, (plan, owner, term, status, result.recommended.score, selected))
            if not cur.fetchone():
                raise ValueError("Schedule does not belong to this student and term.")
            cur.execute("DELETE FROM planner.schedule_classes WHERE schedule_id = %s AND user_id = %s", (plan, owner))
            execute_values(cur, """
                INSERT INTO planner.schedule_classes
                    (schedule_id, user_id, term_code, call_number, position, class_details)
                VALUES %s
                """, details)

    def load_preferences(self, owner):
        with closing(self.connect()) as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT school, major, class_year, target_term_code, graduation_term_code,
                       max_credits, interests, completed_course_codes, preferred_workflow, preferred_workload
                FROM planner.preferences WHERE user_id = %s
                """, (str(owner),))
            row = cur.fetchone()
        if row is None:
            return None
        school, major, year, target, graduation, credits, interests, completed, workflow, workload = row
        return ProfileSettings(school=school, major=major, year=year,
                               term=f"{target[:4]}-{SEASONS[target[-1]]}",
                               graduation_term=f"{graduation[:4]}-{SEASONS[graduation[-1]]}",
                               max_credits=credits, interests=interests, completed_course_codes=completed,
                               preferred_workflow=workflow, preferred_workload=workload)

    def latest_selected_schedule(self, owner):
        with closing(self.connect()) as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT s.id, s.created_at, s.score, jsonb_agg(sc.class_details ORDER BY sc.position)
                FROM (
                    SELECT id, created_at, score FROM planner.schedules
                    WHERE user_id = %s AND status = 'selected' ORDER BY selected_at DESC LIMIT 1
                ) s JOIN planner.schedule_classes sc ON sc.schedule_id = s.id
                GROUP BY s.id, s.created_at, s.score
                """, (str(owner),))
            row = cur.fetchone()
        if row is None:
            return None
        plan_id, created_at, score, saved_classes = row
        sections = [Section.model_validate(saved) for saved in saved_classes]
        candidate = Candidate(id=str(plan_id), sections=sections, credits=sum(s.credits for s in sections))
        recommendation = ScoredCandidate(
            candidate=candidate, instructor_context=[], score=float(score or 0), components={},
            citations=list({s.source.id: s.source for s in sections}.values()),
            rationale=["The selected classes were restored from the saved schedule. The original run trace has the ranking details."],
            instructor_coverage=0,
        )
        return ScheduleResult(plan_id=plan_id, snapshot_id="saved-selected-schedule", source_as_of=created_at,
                              demo=False, recommended=recommendation, generated_count=1,
                              validated_count=1, search_limited=False)

    def import_term(self, term, rows, source, observed_at):
        code = registrar_term(term)
        payload = sorted((section_payload(row) for row in rows), key=lambda row: row[5])
        if not payload or len({row[5] for row in payload}) != len(payload):
            raise ValueError("A catalog refresh must contain unique, nonempty call numbers.")
        if any(str(row.get("Term")) != code for row in rows):
            raise ValueError("The data contains sections from another term.")
        courses = {row[0]: tuple(row[:5]) for row in reversed(payload)}
        classes = [(code, row[5], row[0], row[6], row[2], *row[7:19], Json(row[19]), Json(row[20]),
                    *row[21:], source, observed_at) for row in payload]
        con = self.connect()
        try:
            with con, con.cursor() as cursor:
                # Serialize refreshes of the same term without a permanent imports table.
                cursor.execute("select pg_advisory_xact_lock(522817, %s)", (int(code),))
                cursor.execute("""select observed_at, source from planner.classes where term_code=%s
                                  order by observed_at desc, source limit 1""", (code,))
                previous = cursor.fetchone()
                if previous and (previous[0] > observed_at or (
                    previous[0] == observed_at and previous[1] == "live_api" and source == "local_backup"
                )):
                    return {"term": term, "source": source, "sections": 0, "skipped": "newer catalog present"}
                execute_values(cursor, """insert into planner.courses
                               (course_key,course_code,title,department_code,department_name) values %s
                               on conflict (course_key) do nothing""",
                               list(courses.values()), page_size=500)
                # Retain rows referenced by saved schedules if a section disappears from the feed.
                cursor.execute("update planner.classes set listed=false where term_code=%s and listed", (code,))
                execute_values(cursor, """insert into planner.classes
                    (term_code,call_number,course_key,section_code,title,campus,school,division,subterm,section_type,
                     approval_code,enrollment_status,enrolled,capacity,credits,min_credits,max_credits,instructors,
                     meeting_slots,exam_meeting,exam_date,source,observed_at)
                    values %s on conflict (term_code,call_number) do update set
                    course_key=excluded.course_key,section_code=excluded.section_code,title=excluded.title,
                    campus=excluded.campus,school=excluded.school,division=excluded.division,subterm=excluded.subterm,
                    section_type=excluded.section_type,approval_code=excluded.approval_code,
                    enrollment_status=excluded.enrollment_status,enrolled=excluded.enrolled,capacity=excluded.capacity,
                    credits=excluded.credits,min_credits=excluded.min_credits,max_credits=excluded.max_credits,
                    instructors=excluded.instructors,meeting_slots=excluded.meeting_slots,exam_meeting=excluded.exam_meeting,
                    exam_date=excluded.exam_date,source=excluded.source,observed_at=excluded.observed_at,listed=true""",
                               classes, page_size=500)
                cursor.execute("select count(*) from planner.classes where term_code=%s and listed", (code,))
                if cursor.fetchone()[0] != len(payload):
                    raise RuntimeError("The stored class count did not match the source.")
        finally:
            con.close()
        return {"term": term, "source": source, "sections": len(payload)}

    def latest_rows(self, term):
        code = registrar_term(term)
        con = self.connect()
        try:
            with con, con.cursor() as cursor:
                cursor.execute(
                    """select s.call_number, s.section_code, s.title, c.department_code, c.department_name,
                       s.campus, s.school, s.division, s.subterm, s.section_type, s.approval_code,
                       s.enrollment_status, s.enrolled, s.capacity, s.credits, s.min_credits, s.max_credits,
                       s.instructors, s.meeting_slots, s.exam_meeting, s.exam_date, s.observed_at
                       from planner.classes s join planner.courses c using (course_key)
                       where s.term_code=%s and s.listed order by s.call_number""",
                    (code,),
                )
                keys = ("CallNumber", "Course", "CourseTitle", "DepartmentCode", "DepartmentName",
                        "CampusCode", "SchoolCode", "DivisionCode", "SubtermCode", "TypeCode", "Approval",
                        "EnrollmentStatus", "NumEnrolled", "MaxSize", "NumFixedUnits", "MinUnits", "MaxUnits")
                rows, observed_at = [], None
                for values in cursor:
                    row = dict(zip(keys, values))
                    row["Term"] = code
                    for key in ("NumFixedUnits", "MinUnits", "MaxUnits"):
                        row[key] = f"{int(row[key] * 10):03d}" if row[key] is not None else ""
                    row.update({f"Instructor{i}Name": value for i, value in enumerate(values[17], 1)})
                    row.update({f"Meets{i}": value for i, value in values[18].items()})
                    row.update(ExamMeet=values[19], ExamDate=values[20])
                    observed_at = max(observed_at, values[21]) if observed_at else values[21]
                    rows.append(row)
                return rows, observed_at
        finally:
            con.close()


def main():
    parser = argparse.ArgumentParser(description="Load Course Directory snapshots into the private Postgres catalog.")
    parser.add_argument("--backup", default=os.getenv("PLANNER_DIRECTORY_BACKUP", DEFAULT_BACKUP))
    parser.add_argument("--term")
    parser.add_argument("--live", action="store_true", help="Require live JSON for one term.")
    args = parser.parse_args()
    load_settings()
    dsn = os.getenv("PLANNER_CATALOG_DATABASE_URL") or os.getenv("SUPABASE_CONNECTION")
    if not dsn:
        parser.error("Set PLANNER_CATALOG_DATABASE_URL or SUPABASE_CONNECTION in the server environment.")
    database = CatalogDatabase(dsn)
    try:
        if args.live:
            if not args.term or not re.fullmatch(TERM_PATTERN, args.term):
                parser.error("--live requires a term such as 2027-spring.")

            async def fetch():
                async with httpx.AsyncClient(timeout=12) as client:
                    return await directory_rows(client, args.term, source="live")

            rows, source, observed = asyncio.run(fetch())
            if source != "live_api":
                raise ValueError("The upstream Course Directory did not return live JSON.")
            print(json.dumps(database.import_term(args.term, rows, source, observed)))
        else:
            grouped, observed = load_backup(args.backup)
            terms = [args.term] if args.term else sorted(grouped)
            for term in terms:
                print(json.dumps(database.import_term(term, grouped[term], "local_backup", observed)))
    except (psycopg2.Error, OSError, ValueError, KeyError) as exc:
        message = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError) else "Catalog import could not complete."
        parser.exit(1, message + "\n")


if __name__ == "__main__":
    main()
