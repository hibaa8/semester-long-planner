"""Columbia College major rules covered by the Spring 2027 planner."""

from .schema import Citation, Requirement

COLLEGE = "https://bulletin.columbia.edu/columbia-college/departments-instruction"
COLLEGE_PROGRAMS = {
    "CC-PSYC-BA": f"{COLLEGE}/psychology/",
    "CC-POLS-BA": f"{COLLEGE}/political-science/",
}
COLLEGE_SUBJECTS = ("statistics", "sociology", "philosophy", "anthropology", "economics",
                    "mathematics", "psychology", "political-science")
CORE = "https://bulletin.columbia.edu/columbia-college/core-curriculum"
CORE_COURSES = {
    "literature-humanities": ("Literature Humanities", ("HUMA CC1001", "HUMA CC1002")),
    "contemporary-civilization": ("Contemporary Civilization", ("COCI CC1101", "COCI CC1102")),
    "art-humanities": ("Art Humanities", ("HUMA UN1121",)),
    "music-humanities": ("Music Humanities", ("HUMA UN1123",)),
    "university-writing": ("University Writing", ("ENGL CC1010",)),
    "frontiers-of-science": ("Frontiers of Science", ("SCNC CC1000",)),
}
CORE_PREREQUISITES = {
    "HUMA CC1002": ("HUMA CC1001",),
    "COCI CC1101": ("HUMA CC1001", "HUMA CC1002"),
    "COCI CC1102": ("HUMA CC1001", "HUMA CC1002", "COCI CC1101"),
}
POLITICAL_INTRO = "UN2000 UN2101 UN2201 UN2501 UN2601"
POLITICAL_METHODS = "UN3220 UN3289 UN3704 UN3706 UN3720 UN3768 GU4710 GU4712 GU4716 GU4720 GU4722 GU4724 GU4726 GU4762 GU4764 GU4792"
PSYCHOLOGY_SPECIAL_ELECTIVE = "https://psychology.columbia.edu/content/special-elective"


def college_rules(major, sections, *, special_electives=()):
    url = COLLEGE_PROGRAMS[major]

    def rule(key, title, courses, count=1, *, source_url=url):
        return Requirement(source=Citation(id=f"{major.lower()}-{key}", kind="requirement",
                                            title=title, url=source_url), courses=sorted(set(courses)), count=count)

    def codes(prefix, numbers):
        return [f"{prefix} {number}" for number in numbers.split()]

    if major == "CC-POLS-BA":
        intros = codes("POLS", POLITICAL_INTRO)
        methods = codes("POLS", POLITICAL_METHODS) + ["PSAM UN3707"]
        seminars = codes("POLS", "UN3911 UN3921 UN3951 UN3952 UN3961 UN3962")
        electives = {
            s.course_id for s in sections if s.credits >= 3
            and s.course_id.startswith(("POLS UN", "POLS GU"))
            and s.course_id[-4:].isdigit()
            and s.course_id[-4:-3] in {"2", "3", "4"}
            and s.course_id[-3:-2] in ("12458" if " GU" in s.course_id else "1256")
            and s.course_id not in seminars
        }
        return [
            rule("intro", "Two Columbia Political Science introductions", intros, 2),
            rule("methods", "Approved Political Science research methods", methods),
            rule("seminar", "Two permission-based Political Science seminars, one in the primary subfield", seminars, 2),
            rule("elective", "Political Science elective", electives | set(intros)),
        ]

    courses = {s.course_id for s in sections if s.credits >= 3 and s.course_id.startswith(("PSYC UN", "PSYC GU"))}
    return [
        rule("intro", "Introductory Psychology", codes("PSYC", "UN1001 UN1021")),
        rule("stats", "Psychology statistics requirement", codes("PSYC", "UN1610 UN1660")
             + codes("STAT", "UN1001 UN1101 UN1201")),
        rule("methods", "Psychology research methods", codes("PSYC", "UN1420 UN1450 UN1455 UN1490")),
        rule("group1", "Psychology Group I · perception and cognition",
             [code for code in courses if code[7:9] in {"22", "32", "42"}]),
        rule("group2", "Psychology Group II · psychobiology and neuroscience",
             [code for code in courses if code[7:9] in {"24", "34", "44"}]),
        rule("group3", "Psychology Group III · social, personality and abnormal",
             [code for code in courses if code[7:9] in {"26", "36", "46"}]),
        rule("seminar", "Psychology seminar",
             [code for code in courses if code[7:9] in {"32", "34", "36", "42", "44", "46"}]),
        rule("special", "Psychology Special Elective", special_electives, source_url=PSYCHOLOGY_SPECIAL_ELECTIVE),
        rule("elective", "Psychology electives toward the 11-course major",
             [code for code in courses if code[7:9] in {"22", "23", "24", "25", "26", "32", "34", "36", "42", "44", "46"}], 3),
    ]


def college_core_rules():
    return [
        Requirement(source=Citation(id=f"cc-core-{page}-{code}", kind="requirement",
                                    title=title, url=f"{CORE}/{page}/"), courses=[code], count=1)
        for page, (title, courses) in CORE_COURSES.items() for code in courses
    ]


def needs_college_seminar_permission(course_code):
    """Published approval requirements for the two covered College majors."""
    if course_code in {"POLS UN3911", "POLS UN3921", "POLS UN3951", "POLS UN3952", "POLS UN3961", "POLS UN3962"}:
        return True
    return (course_code.startswith("PSYC ")
            and course_code.split()[-1][-4:-2] in {"32", "34", "36", "42", "44", "46"})
