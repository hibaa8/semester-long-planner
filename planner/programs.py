"""Source URLs and verified requirement rules for supported Columbia programs."""

import re

from .major_registry import APPLIED_MATH_MS, MAJORS
from .schema import Citation, Requirement

COLLEGE = "https://bulletin.columbia.edu/columbia-college/departments-instruction"
ENGINEERING = "https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs"
CS_PROGRAM = f"{ENGINEERING}/computer-science/undergraduate-programs/computer-science-bs/"
EEE_PROGRAM = f"{ENGINEERING}/earth-environmental-engineering/undergraduate-programs/earth-environmental-engineering-bs/"
MECE_PROGRAM = f"{ENGINEERING}/mechanical-engineering/undergraduate-programs/mechanical-engineering-bs/"
ENGINEERING_CORE = "https://bulletin.columbia.edu/columbia-engineering/undergraduate-studies/undergraduate-programs/first-year-sophomore-program/"
GS = "https://bulletin.columbia.edu/general-studies"
COLLEGE_PROGRAMS = {
    "CC-CS-BA": f"{COLLEGE}/computer-science/",
    "CC-PSYC-BA": f"{COLLEGE}/psychology/",
    "CC-POLS-BA": f"{COLLEGE}/political-science/",
}
ARTS_PROGRAMS = {
    **COLLEGE_PROGRAMS,
    "GS-CS-BA": f"{GS}/majors-concentrations/computer-science/",
    "GS-PSYC-BA": f"{GS}/majors-concentrations/psychology/",
    "GS-POLS-BA": f"{GS}/majors-concentrations/political-science/",
}
APMA_CODE = "SEAS-APMA-BS"
MODELED_PROGRAMS = {"SEAS-CS-BS", "SEAS-EEE-BS", "SEAS-MECE-BS", APMA_CODE, APPLIED_MATH_MS, *ARTS_PROGRAMS}
PROGRAM_URLS = {code: program.url for code, program in MAJORS.items()}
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
CC_CORE_SEQUENCE = {1: ("literature-humanities", "university-writing", "frontiers-of-science"),
                    2: ("contemporary-civilization",)}
POLITICAL_INTRO = "UN2000 UN2101 UN2201 UN2501 UN2601"
POLITICAL_METHODS = "UN3220 UN3289 UN3704 UN3706 UN3720 UN3768 GU4710 GU4712 GU4716 GU4720 GU4722 GU4724 GU4726 GU4762 GU4764 GU4792"
PSYCHOLOGY_SPECIAL_ELECTIVE = "https://psychology.columbia.edu/content/special-elective"
CS_EQUIVALENTS = (
    {"IEOR E3658", "STAT UN1201", "STAT GU4001"},
    {"MATH UN2015", "MATH UN2010", "APMA E3101", "COMS W3251"},
    {"COMS W4771", "COMS W4721", "STAT GU4241"},
)
CS_BA_EQUIVALENTS = (
    {"IEOR E3658", "STAT UN1201", "MATH UN2015"},
    CS_EQUIVALENTS[1],
    {"COMS W4771", "COMS W4721"},
)
CS_DEPARTMENTS = {"COMS", "CSEE", "CSOR", "CSBM", "CSME", "CSCI"}


# Columbia Engineering lists COMS W4231 and CSOR W4231 as the same course.
# https://bulletin.engineering.columbia.edu/files/seasbulletin/bulletin_06_07.pdf#page=122
COURSE_ALIASES = (
    frozenset({"COMS W4231", "CSOR W4231"}),
    frozenset({"ASTR BC1754", "ASTR UN1404"}),  # Barnard's catalog prohibits credit for both.
)


def completed_course_codes(codes):
    normalized = set()
    for code in codes:
        text = " ".join(code.upper().split())
        match = re.fullmatch(r"([A-Z]{2,5})\s+([A-Z]{1,2})\s*(\d{4})", text) or re.fullmatch(
            r"([A-Z]{2,5}?)(UN|GU|BC|CC|GS|[A-Z])\s*(\d{4})", text,
        )
        normalized.add(f"{match[1]} {match[2]}{match[3]}" if match else text)
    for aliases in COURSE_ALIASES:
        if normalized & aliases:
            normalized.update(aliases)
    return normalized


def computer_science_subject(subject):
    return subject != "CSER" and (subject in CS_DEPARTMENTS or subject.startswith("CS") or subject.endswith("CS"))


def major_course_codes(major, sections, requirements):
    if major.endswith(("-CS-BS", "-CS-BA")):
        department_match = computer_science_subject
        # The Bulletin also names specific cross-department area foundations.
        foundations = {course for rule in requirements if "-cs-foundation-" in rule.source.id for course in rule.courses}
    else:
        program = MAJORS.get(major)
        departments = set(program.subjects) if program else set()
        department_match = departments.__contains__
        foundations = set()
    return foundations | {
        section.course_id for section in sections if department_match(section.course_id.split()[0])
    }



def applied_mathematics_rules():
    """Named courses and unconditional choices from the Applied Mathematics degree track."""
    url = PROGRAM_URLS[APMA_CODE]
    groups = (
        ("Multivariable Calculus for Engineering and Applied Science", ["APMA E2000"]),
        ("Ordinary Differential Equations", ["MATH UN2030"]),
        ("Linear Algebra", ["APMA E3101", "MATH UN2010", "COMS W3561"]),
        ("Functions of a Complex Variable", ["APMA E4204", "MATH UN3007"]),
        ("Computational Mathematics: Introduction to Numerical Methods", ["APMA E4300"]),
        ("Applied Mathematics II: Partial Differential Equations", ["APMA E3102", "MATH UN3028", "APMA E4200"]),
        ("Introduction to Dynamical Systems", ["APMA E4101"]),
        ("Modern Analysis", ["MATH GU4061", "MATH UN2500"]),
        ("Applied Mathematics Seminar", ["APMA E4903"]),
        ("Undergraduate Research", ["APMA E3900"]),
        ("Probability", ["IEOR E3658", "IEOR E4150", "STAT GU4203", "MATH GU4155"]),
        ("Applied Probability and Statistics", ["IEOR E3106", "IEOR E4106", "STAT GU4204", "STAT GU4207", "COMS W4771"]),
    )
    return [
        Requirement(source=Citation(id=f"seas-apma-{index}", kind="requirement", title=title, url=url),
                    courses=courses, count=1)
        for index, (title, courses) in enumerate(groups, 1)
    ]




# The Applied Mathematics BS Bulletin allows 3000+ science, math, and
# engineering electives, subject to adviser approval and its entrepreneurship exclusion.
APMA_TECHNICAL_SUBJECTS = frozenset(
    "APMA APPH ASTR BCHM BIOL BMEN CBMF CHEM CHEN CIEN COMS CSEE CSOR EAEE EESC EECS ELEN ENGI ENME IEOR MATH MECE MSAE PHYS STAT".split()
)


def applied_math_bs_technical(section):
    subject, _, number = section.course_id.partition(" ")
    return (subject in APMA_TECHNICAL_SUBJECTS and number[-4:].isdigit()
            and 3000 <= int(number[-4:]) < 5000 and section.credits > 0
            and not re.search(r"entrepreneur|internship|fieldwork", section.title, re.I))


def applied_math_bs_technical_codes(major, sections):
    if major != APMA_CODE:
        return set()
    return {section.course_id for section in sections if applied_math_bs_technical(section)}


# Named electives in the Columbia Engineering Applied Mathematics MS Bulletin.
# Other departmental electives need individual confirmation.
APPLIED_MATH_MS_ELECTIVES = frozenset("""
COMS W4232,COMS W4236,COMS W4241,COMS W4252,COMS W4281,COMS W4701,COMS W4705,COMS W4771,
IEOR E4003,IEOR E4004,IEOR E4007,IEOR E4106,IEOR E4150,IEOR E4403,IEOR E4407,IEOR E4700,
APPH E4100,CHAP E4120,APPH E4200,APPH E4210,APPH E4300,APPH E6101,APPH E6102,
PHYS GU4003,PHYS GU4019,EESC GU4008,EESC GU4040,EESC GU4925,EESC GR6928,STAT GU4001,
BINF GU4001,BMEN E4420,ELEN E4815,ELEN E4810,EEME E4600,NBHV GU4359,STAT GU4606
""".replace("\n", "").split(","))


def applied_math_ms_core(code):
    return (bool(re.fullmatch(r"APMA [A-Z]{1,2}[4-9]\d{3}", code))
            and code not in {"APMA E4901", "APMA E4903", "APMA E6100"})


def applied_math_ms_section(section):
    code = section.course_id
    return (applied_math_ms_core(code) or code in APPLIED_MATH_MS_ELECTIVES
            or (bool(re.fullmatch(r"MATH (?:GU|GR|G)[4-9]\d{3}", code))
                and "seminar" not in section.title.casefold()))


def applied_math_ms_rules(sections):
    published = {section.course_id for section in sections if applied_math_ms_section(section)}
    core = {code for code in published if applied_math_ms_core(code)}
    url = PROGRAM_URLS[APPLIED_MATH_MS]
    return [
        Requirement(source=Citation(id="seas-apma-ms-core", kind="requirement",
                                    title="Applied Mathematics MS graduate core", url=url),
                    courses=sorted(core), count=5),
        Requirement(source=Citation(id="seas-apma-ms-electives", kind="requirement",
                                    title="Applied Mathematics MS approved electives", url=url),
                    courses=sorted(published | APPLIED_MATH_MS_ELECTIVES), count=5),
    ]


def requirement_priority(rule):
    """Prioritize named requirements over large elective pools."""
    key = rule.source.id
    if key == "seas-cs-technical-electives":
        return 1
    if key.startswith(("cc-core-", "gs-core-", "seas-core-")):
        return 2
    if "-cs-foundation-" in key or key.endswith(("-cs-electives", "-elective", "-electives")):
        return 3
    return 4


def college_rules(major, sections, *, special_electives=()):
    url = ARTS_PROGRAMS[major]

    def rule(key, title, courses, count=1, *, source_url=url):
        return Requirement(source=Citation(id=f"{major.lower()}-{key}", kind="requirement",
                                            title=title, url=source_url), courses=sorted(set(courses)), count=count)

    def codes(prefix, numbers):
        return [f"{prefix} {number}" for number in numbers.split()]

    if major.endswith("-POLS-BA"):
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


def expand_college_science(requirements, sections):
    """Include catalog-verified Psychology courses approved by number range."""
    science_ids = {"cc-core-science-b", "cc-core-science-c"}
    if not any(rule.source.id in science_ids for rule in requirements):
        return requirements
    # The Science tables explicitly allow Columbia Psychology's 2200 and 2400 series.
    # Barnard, transfer credit and courses needing individual approval have separate rules.
    approved = {s.course_id for s in sections if s.credits >= 3
                and s.course_id.startswith(("PSYC UN22", "PSYC UN24"))}
    approved.update(course for rule in requirements for course in rule.courses
                    if rule.source.id.startswith("cc-psyc-ba-group") and course.startswith(("PSYC UN22", "PSYC UN24")))
    return [rule.model_copy(update={"courses": sorted(set(rule.courses) | approved)})
            if rule.source.id in science_ids else rule for rule in requirements]


def gs_core_rules():
    # Fixed course options only. GS applies transfer and distribution rules separately.
    return [
        Requirement(source=Citation(id=f"gs-core-{page}", kind="requirement", title=title,
                                    url=f"{GS}/the-core/{page}/"), courses=courses, count=1)
        for page, title, courses in (
            ("writing", "GS University Writing", ["ENGL GS1010", "ENGL GS1014"]),
            ("art-humanities", "GS Art Humanities", ["HUMA UN1121", "AHUM UN2604", "AHUM UN2901", "AHUM UN2800"]),
            ("music-humanities", "GS Music Humanities", ["HUMA UN1123", "AHMM UN3320"]),
        )
    ]


def engineering_core_rules(url):
    return [
        Requirement(source=Citation(id=f"seas-core-{key}", kind="requirement", title=title, url=url),
                    courses=courses, count=1)
        for key, title, courses in (
            ("writing", "Engineering University Writing", ["ENGL CC1010"]),
            ("economics", "Engineering economics", ["ECON UN1105"]),
            ("arts", "Engineering Art or Music Humanities", ["HUMA UN1121", "HUMA UN1123"]),
            ("design", "The Art of Engineering", ["ENGI E1102"]),
        )
    ]


SEAS_CS_SCIENCE = (
    ("Physics I", ("PHYS UN1401", "PHYS UN1601", "PHYS UN2801")),
    ("Physics II", ("PHYS UN1402", "PHYS UN1602", "PHYS UN2802")),
    ("Chemistry or biology", ("CHEM UN1403", "CHEM UN1404", "CHEM UN1604", "CHEM UN2045", "EEEB UN2001")),
    ("Physics or chemistry lab", ("PHYS UN1494", "PHYS UN3081", "CHEM UN1500", "CHEM UN1507", "CHEM UN3085")),
)


def engineering_cs_science_rules():
    """Named first- and second-year science options from the Engineering CS degree track."""
    return [
        Requirement(source=Citation(id=f"seas-core-cs-science-{index}", kind="requirement",
                                    title=title, url=CS_PROGRAM), courses=list(courses), count=1)
        for index, (title, courses) in enumerate(SEAS_CS_SCIENCE, 1)
    ]


def cs_physics_sequence_matches(course, completed):
    first, second = SEAS_CS_SCIENCE[0][1], SEAS_CS_SCIENCE[1][1]
    return course not in second or first[second.index(course)] in completed


def environmental_engineering_rules():
    # Fixed courses and unambiguous choices from the published sample sequence.
    # Paired chemistry/lab sequences and adviser-dependent electives need separate verification.
    groups = (
        ("Calculus I or Honors Mathematics A", ["MATH UN1101", "MATH UN1207"]),
        ("Calculus II or Honors Mathematics B", ["MATH UN1102", "MATH UN1208"]),
        ("Introductory computing", ["ENGI E1006"]),
        ("Multivariable calculus", ["APMA E2000"]),
        ("Second-year science", ["CHEM UN2443", "PHYS UN1403", "PHYS UN2601", "BIOL UN2005"]),
        ("Earth environmental systems", ["EESC UN2100", "EESC UN2200"]),
        ("Earth and Environmental Engineering design", ["EAEE E2100"]),
        ("Second-year mathematics", ["APMA E2101", "MATH UN2030"]),
        ("Probability and statistics for Earth and Environmental Engineering", ["STAT GU4001"]),
        ("Foundations of Environmental Engineering", ["EACE E4252"]),
        ("Energy, minerals and material systems", ["EAEE E3103"]),
        ("Transport and chemical rate phenomena", ["EAEE E3200"]),
        ("Chemical engineering thermodynamics", ["CHEE E3010"]),
        ("Aquatic chemistry", ["EAEE E4003"]),
        ("Hydrosystems engineering", ["EACE E3250"]),
        ("Earth and environmental engineering lab", ["EAEE E3800"]),
        ("Environmental microbiology", ["EAEE E3901"]),
        ("Undergraduate design project I", ["EAEE E3998"]),
        ("Solid and hazardous waste management", ["EAEE E4160"]),
        ("Environmental control and pollution reduction", ["EACE E3255"]),
        ("Undergraduate design project II", ["EAEE E3999"]),
    )
    return [
        Requirement(source=Citation(id=f"seas-eee-{index}", kind="requirement", title=title, url=EEE_PROGRAM),
                    courses=courses, count=1)
        for index, (title, courses) in enumerate(groups, start=1)
    ]


# Columbia Engineering Bulletin, Mechanical Engineering BS Standard Track.
MECE_SEQUENCE = (
    ("MATH UN1101", "ENGI E1102"),
    ("MATH UN1102",),
    ("APMA E2000",),
    ("ENME E3105",),
    ("MECE E3018", "MECE E3100", "MECE E3301", "MECE E3408", "MECE E3414", "MECE E1008"),
    ("MECE E3028", "ENME E3106", "MECE E3311", "MECE E3610", "ELEN E1201"),
    ("MECE E3409", "MECE E3420", "EEME E3601"),
    ("MECE E3430",),
)


def mechanical_engineering_rules():
    # Named requirements only. Track-specific alternatives and elective-credit
    # allocation vary and require the student's degree audit.
    fixed = [
        Requirement(source=Citation(id=f"seas-mece-{course.replace(' ', '-').lower()}",
                                    kind="requirement", title=f"Mechanical Engineering standard track · {course}",
                                    url=MECE_PROGRAM), courses=[course], count=1)
        for semester in MECE_SEQUENCE for course in semester if course != "ENGI E1102"
    ]
    choices = (
        ("Introductory computing", ["COMS W1004", "COMS W1005", "ENGI E1006"]),
        ("Chemistry lecture", ["CHEM UN1403", "CHEM UN1404", "CHEM UN2045", "CHEM UN1604"]),
        ("Physics I", ["PHYS UN1401", "PHYS UN1601", "PHYS UN2801"]),
        ("Physics II", ["PHYS UN1402", "PHYS UN1602", "PHYS UN2802"]),
    )
    return fixed + [
        Requirement(source=Citation(id=f"seas-mece-choice-{index}", kind="requirement",
                                    title=f"Mechanical Engineering · {label}", url=MECE_PROGRAM),
                    courses=courses, count=1)
        for index, (label, courses) in enumerate(choices)
    ]


SEAS_CS_SEQUENCE = {
    1: {"ENGI E1006", "COMS W1004", "COMS W1007", "MATH UN1101", "MATH UN1102"},
    2: {"COMS W3134", "COMS W3137", "COMS W3203", "COMS W3157", "MATH UN2015"},
    3: {"CSEE W3827", "COMS W3261"},
}


SEAS_CS_SCHOOL_SEQUENCE = {
    1: {"ENGL CC1010", "ENGI E1102"} | {course for _, courses in SEAS_CS_SCIENCE[:3] for course in courses},
    2: {"ECON UN1105", "HUMA UN1121", "HUMA UN1123", "APMA E2000"} | set(SEAS_CS_SCIENCE[3][1]),
}


def engineering_cs_year_courses(profile):
    if profile.major != "SEAS-CS-BS":
        return set()
    return SEAS_CS_SEQUENCE.get(profile.year, set()) | SEAS_CS_SCHOOL_SEQUENCE.get(profile.year, set())


def sequence_courses(profile, rules, term=None):
    year, major = profile.year, profile.major
    major_sequence = major_sequence_courses(profile, rules, term)
    if major == "SEAS-CS-BS":
        school_sequence = set().union(*(courses for start, courses in SEAS_CS_SCHOOL_SEQUENCE.items() if start <= year))
        return major_sequence | school_sequence
    if not major.startswith("CC-"):
        return major_sequence
    core_sequence = {code for start, requirements in CC_CORE_SEQUENCE.items() if start <= year
                     for group in requirements for code in CORE_COURSES[group][1]}
    return major_sequence | core_sequence


def major_sequence_courses(profile, rules, term):
    year, major = profile.year, profile.major
    if major.endswith(("-CS-BS", "-CS-BA")):
        courses = set().union(*(courses for start, courses in SEAS_CS_SEQUENCE.items() if start <= year))
        return courses if major == "SEAS-CS-BS" else courses - {"ENGI E1006", "MATH UN1101", "MATH UN1102"}
    if major == APMA_CODE:
        due = {"APMA E2000", "MATH UN2030"}
        if year >= 3:
            due.update(("APMA E3101", "APMA E4204", "APMA E4300", "APMA E3102", "APMA E4101", "IEOR E3658"))
        if year >= 4:
            due.update(("MATH GU4061", "APMA E4903", "APMA E3900", "IEOR E3106"))
        return {course for rule in rules if rule.source.id.startswith("seas-apma-") and due.intersection(rule.courses)
                for course in rule.courses}
    if major == "SEAS-MECE-BS":
        semester = min(8, 2 * year - int(bool(term and term.endswith("-fall"))))
        return {course for courses in MECE_SEQUENCE[:semester] for course in courses}
    if major == "SEAS-EEE-BS":
        last = {1: 3, 2: 10, 3: 17}.get(year, 21)
        return {course for rule in rules[:last] for course in rule.courses}
    wanted = ("-intro", "-stats") if major.endswith("-PSYC-BA") else ("-intro",)
    if year >= 2:
        wanted = (*wanted, "-methods")
    return {course for rule in rules if rule.source.id.endswith(wanted) for course in rule.courses}


def needs_college_seminar_permission(course_code):
    """Published approval requirements for the two covered College majors."""
    if course_code in {"POLS UN3911", "POLS UN3921", "POLS UN3951", "POLS UN3952", "POLS UN3961", "POLS UN3962"}:
        return True
    return (course_code.startswith("PSYC ")
            and course_code.split()[-1][-4:-2] in {"32", "34", "36", "42", "44", "46"})
