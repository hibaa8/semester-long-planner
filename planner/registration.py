"""Published registration dates. A student's Vergil appointment controls access."""

from datetime import date

from .schema import Citation, Message, PolicyRecord
from .course_load import load_guidance


CALENDAR_URL = "https://registrar.columbia.edu/content/academic-calendar"
APPOINTMENT_URL = "https://registrar.columbia.edu/content/class-registration-students"
PROGRAM_URL = ("https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/"
               "computer-science/undergraduate-programs/computer-science-bs/")
REGISTRATION = {
    "2027-spring": {
        "term": "2027-spring",
        "advance_registration_start": "2026-11-16",
        "advance_registration_end": "2026-11-25",
        "first_day_of_classes": "2027-01-19",
        "change_of_program_deadline": "2027-01-29",
        "calendar_url": CALENDAR_URL,
        "appointment_url": APPOINTMENT_URL,
        "note": "Published university dates. Check your assigned appointment and school-specific rules in Vergil.",
    },
    "2027-fall": {
        "term": "2027-fall",
        "advance_registration_start": "2027-04-12",
        "advance_registration_end": "2027-04-16",
        "first_day_of_classes": "2027-09-07",
        "change_of_program_deadline": "2027-09-17",
        "calendar_url": CALENDAR_URL,
        "appointment_url": APPOINTMENT_URL,
        "note": "Published university dates. Check your assigned appointment and school-specific rules in Vergil.",
    },
}


def registration_answer(term):
    sources = [Citation(id="columbia-registration-calendar", kind="policy", title="Columbia academic calendar", url=CALENDAR_URL),
               Citation(id="columbia-registration-appointments", kind="policy", title="Registration and Vergil appointments", url=APPOINTMENT_URL)]
    year, season = term.split("-", 1) if "-" in term else (term, "")
    label = f"{season.title()} {year}".strip()
    dates = REGISTRATION.get(term)
    if not dates:
        return Message(message=f"I don’t have verified registration dates for {label}. Check the Registrar’s academic calendar and your Vergil appointment.",
                       citations=sources)
    start = date.fromisoformat(dates["advance_registration_start"])
    end = date.fromisoformat(dates["advance_registration_end"])
    add = date.fromisoformat(dates["change_of_program_deadline"])
    return Message(message=(f"The published {label} advance registration window is {start:%B} {start.day}, {start.year} "
                            f"through {end:%B} {end.day}, {end.year}. "
                            f"The published last day to add a class is {add:%B} {add.day}, {add.year}. "
                            "Check Vergil for your assigned registration appointment and any school-specific deadlines."),
                   citations=sources)


POLICY_RECORDS = [
    PolicyRecord(
        source=Citation(id="columbia-spring-2027-registration", kind="policy",
                        title="Spring 2027 registration", url=CALENDAR_URL),
        topics=["registration", "register", "add deadline", "change of program", "add/drop", "add drop"],
        text=(
            "Columbia's published Spring 2027 advance registration window was November 16–25, 2026. "
            "Classes begin January 19, 2027. The Change of Program deadline and last day to add classes "
            "is January 29, 2027. Your personal appointments and any school-specific rules are listed in Vergil."
        ),
    ),
    PolicyRecord(
        source=Citation(id="columbia-seas-cs-degree-rules", kind="policy",
                        title="Columbia Engineering Computer Science BS requirements", url=PROGRAM_URL),
        topics=["degree requirements", "cs major", "technical electives", "graduation requirements", "degree rules"],
        text=(
            "The major requires at least 62 points including ENGI E1006. The catalog lists mathematics and core "
            "courses, four area foundations, four CS electives, and four general technical electives. "
            "Both elective categories require qualifying courses at level 3000 or above worth at least three points. "
            "MATH UN2015 can satisfy both linear algebra and probability/statistics, with the credits counted once. "
            "Major courses use letter grades. At most one course of up to four points with a grade of D may count "
            "toward the major. Check the catalog for restricted course combinations, special credit and transfer rules."
        ),
    ),
]

for major in ("SEAS-CS-BS", "CC-CS-BA"):
    guidance = load_guidance(major)
    POLICY_RECORDS.append(PolicyRecord(
        source=Citation(id=f"{major.lower()}-course-load", kind="policy",
                        title=f"{guidance['school']} course-load guidance", url=guidance["source"]),
        topics=["credits per semester", "courses per semester", "classes per semester", "credit limit"],
        text=guidance["description"],
    ))
