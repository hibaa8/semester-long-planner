"""Course Directory refresh and the private Postgres catalog repository."""

import argparse
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from uuid import NAMESPACE_URL, uuid5

import httpx
import psycopg2
from psycopg2.extras import Json, execute_values

from .config import load_settings
from .directory import DEFAULT_BACKUP, directory_rows, registrar_term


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
            settings["sslrootcert"] = certifi.where()
        return psycopg2.connect(self.dsn, **settings)

    def import_term(self, term, rows, source, observed_at):
        codes = registrar_term(term)
        payload = sorted((section_payload(row) for row in rows), key=lambda row: row[5])
        if len({row[5] for row in payload}) != len(payload) or not payload:
            raise ValueError("A catalog import must contain unique, nonempty call numbers.")
        if any(str(row.get("Term")) != codes for row in rows):
            raise ValueError("The data contains sections from another term.")
        digest = sha256(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
        id_ = str(uuid5(NAMESPACE_URL, f"planner-catalog/{codes}/{source}/{digest}"))
        con = self.connect()
        try:
            with con, con.cursor() as cursor:
                cursor.execute("insert into planner_catalog.terms(code) values (%s) on conflict do nothing", (codes,))
                cursor.execute(
                    """insert into planner_catalog.imports
                       (id,term_code,source,observed_at,expected_rows,content_sha256)
                       values (%s,%s,%s,%s,%s,%s) on conflict (id) do nothing""",
                    (id_, codes, source, observed_at, len(payload), digest),
                )
                cursor.execute("select completed_at from planner_catalog.imports where id=%s for update", (id_,))
                if cursor.fetchone()[0] is None:
                    for index in range(0, len(payload), 500):
                        cursor.execute("select planner_catalog.ingest_sections(%s,%s)",
                                       (id_, Json(payload[index:index + 500])))
                    cursor.execute("select count(*) from planner_catalog.sections where import_id=%s", (id_,))
                    if cursor.fetchone()[0] != len(payload):
                        raise RuntimeError("The stored section count did not match the source.")
                    cursor.execute("update planner_catalog.imports set completed_at=now() where id=%s", (id_,))
        finally:
            con.close()
        return {"import_id": id_, "term": term, "source": source, "sections": len(payload)}

    def latest_rows(self, term):
        con = self.connect()
        try:
            with con, con.cursor() as cursor:
                cursor.execute(
                    """select id, observed_at from planner_catalog.imports
                       where term_code=%s and completed_at is not null
                       order by observed_at desc, completed_at desc limit 1""",
                    (registrar_term(term),),
                )
                result = cursor.fetchone()
                if not result:
                    return [], None
                import_id, observed = result
                cursor.execute(
                    """select s.call_number, s.section_code, s.title, c.department_code, c.department_name,
                       s.campus, s.school, s.division, s.subterm, s.section_type, s.approval_code,
                       s.enrollment_status, s.enrolled, s.capacity, s.credits, s.min_credits, s.max_credits,
                       s.instructors, s.meeting_slots, s.exam_meeting, s.exam_date
                       from planner_catalog.sections s join planner_catalog.courses c using (course_key)
                       where s.import_id=%s order by s.call_number""",
                    (import_id,),
                )
                keys = ("CallNumber", "Course", "CourseTitle", "DepartmentCode", "DepartmentName",
                        "CampusCode", "SchoolCode", "DivisionCode", "SubtermCode", "TypeCode", "Approval",
                        "EnrollmentStatus", "NumEnrolled", "MaxSize", "NumFixedUnits", "MinUnits", "MaxUnits")
                rows = []
                for values in cursor:
                    row = dict(zip(keys, values))
                    row["Term"] = registrar_term(term)
                    for key in ("NumFixedUnits", "MinUnits", "MaxUnits"):
                        row[key] = f"{int(row[key] * 10):03d}" if row[key] is not None else ""
                    row.update({f"Instructor{i}Name": value for i, value in enumerate(values[17], 1)})
                    row.update({f"Meets{i}": value for i, value in values[18].items()})
                    row.update(ExamMeet=values[19], ExamDate=values[20])
                    rows.append(row)
                return rows, observed
        finally:
            con.close()

    def store_reviews(self, reviews):
        records = {r.source.id: r for r in reviews if r.provider_instructor_id and r.provider_course_id}
        if not records:
            return 0
        instructors = {r.provider_instructor_id: r.provider_instructor_name for r in records.values()}
        con = self.connect()
        try:
            with con, con.cursor() as cursor:
                execute_values(cursor, """insert into planner_catalog.culpa_instructors(id,display_name) values %s
                               on conflict(id) do update set display_name=excluded.display_name""",
                               sorted(instructors.items()))
                execute_values(cursor, """insert into planner_catalog.culpa_reviews
                               (id,instructor_id,provider_course_id,course_code,rating,workload_class,published_on,source_url)
                               values %s on conflict(id) do update set rating=excluded.rating,
                               workload_class=excluded.workload_class,fetched_at=now()""",
                               [(int(r.source.id.split(":")[1]), r.provider_instructor_id, r.provider_course_id,
                                 r.provider_course_code, None if r.fit is None else round(r.fit * 5, 2),
                                 None if r.heavy is None else "heavy" if r.heavy else "light",
                                 r.provider_published_on, r.source.url) for r in records.values()])
        finally:
            con.close()
        return len(records)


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
