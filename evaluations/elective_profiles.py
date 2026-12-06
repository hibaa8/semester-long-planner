"""Fresh synthetic Spring 2027 profiles for the elective-coverage benchmark."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

from planner.schema import Interval, PlanInput, Profile


CC_CORE = ("HUMA CC1001 HUMA CC1002 COCI CC1101 COCI CC1102 ENGL CC1010 SCNC CC1000 "
           "HUMA UN1121 HUMA UN1123")
CS = ("COMS W1004 COMS W3134 COMS W3157 COMS W3203 MATH UN2015 CSEE W3827 COMS W3261 "
      "COMS W4701 MATH UN1101 MATH UN1102 ENGI E1006")
PSYC = "PSYC UN1001 PSYC UN1610 PSYC UN1420 PSYC UN2235 PSYC UN2450 PSYC UN2630"
POLS = "POLS UN2201 POLS UN2501 POLS UN3250 POLS UN3615 POLS UN3706 STAT UN1101"
MECE = ("MATH UN1101 MATH UN1102 APMA E2000 APMA E2101 PHYS UN1401 PHYS UN1402 CHEM UN1403 "
        "ENGI E1006 MECE E3100 MECE E3113 MECE E3201 MECE E3301 MECE E3401 MECE E3411 MECE E3420")
EEE = ("MATH UN1101 MATH UN1102 APMA E2000 CHEM UN1403 PHYS UN1401 PHYS UN1402 ENGI E1006 "
       "EAEE E1100 EAEE E2100 EAEE E3101 EAEE E3200 EAEE E3255")

# These 12 cases cover sparse upper-year courses, two competing interests,
# open requirements, a range of class loads, and saved availability.
CASES = (
    ("SEAS-CS-BS", 4, CS + " COMS W4771 COMS W4731", ("computer security", "public policy"), "balanced", 4),
    ("CC-CS-BA", 3, CS + " " + CC_CORE, ("cognition", "interface design"), "challenging", 4),
    ("GS-CS-BA", 4, CS + " COMS W4170 ENGL GS1010", ("natural language processing", "linguistics"), "balanced", 4),
    ("CC-PSYC-BA", 4, PSYC + " " + CC_CORE, ("mental health", "public health"), "light", 4),
    ("CC-PSYC-BA", 3, PSYC + " " + CC_CORE, ("cognitive science", "linguistics"), "balanced", 5),
    ("GS-PSYC-BA", 4, PSYC + " PSYC UN2210 ENGL GS1010", ("psychopathology", "health policy"), "balanced", 4),
    ("CC-POLS-BA", 4, POLS + " " + CC_CORE, ("climate policy", "environmental justice"), "balanced", 4),
    ("CC-POLS-BA", 3, POLS + " " + CC_CORE, ("urban planning", "political economy"), "challenging", 5),
    ("GS-POLS-BA", 4, POLS + " ENGL GS1010 HUMA UN1121", ("human rights", "migration"), "light", 4),
    ("SEAS-MECE-BS", 4, MECE, ("robotics", "energy systems"), "challenging", 4),
    ("SEAS-MECE-BS", 3, MECE.replace(" MECE E3420", ""), ("biomaterials", "biomedical engineering"), "balanced", 5),
    ("SEAS-EEE-BS", 3, EEE, ("renewable energy", "environmental policy"), "balanced", 5),
)


def elective_profiles(term):
    for index, (major, year, history, interests, workload, count) in enumerate(CASES):
        start = datetime(2027, 2, 8 + index % 5, 11 + index % 4, tzinfo=ZoneInfo("America/New_York"))
        courses = history.split()
        yield PlanInput(term=term, busy_blocks=[Interval(start=start, end=start.replace(minute=45))], profile=Profile(
            major=major, year=year, graduation_term=f"{2031 - year}-spring",
            completed_courses=[f"{subject} {code}" for subject, code in zip(courses[::2], courses[1::2], strict=True)],
            interests=list(interests), preferred_workload=workload, course_count=count,
            min_credits=12 if count == 4 else 14, max_credits=17 if count == 4 else 18,
            earliest_start=time(10) if index in {2, 4, 8} else None,
            latest_end=time(18) if index in {1, 3, 10} else None,
            avoid_weekdays=[5, 6],
        ))


def student_needs_profiles(term):
    """Profiles with commitments and preferences absent from the 12-case replay."""
    cases = (
        ("SEAS-CS-BS", 3, CS, ("computational linguistics", "human computer interaction"),
         {"preferred_instructors": ["Lydia Chilton"], "avoid_weekdays": [4], "course_count": 4}),
        ("CC-PSYC-BA", 4, PSYC + " " + CC_CORE, ("health equity", "migration"),
         {"preferred_teaching_styles": ["discussion based"], "earliest_start": time(10), "course_count": 4}),
        ("GS-CS-BA", 3, "COMS W1004 COMS W3134 COMS W3203 MATH UN1101 MATH UN2015 ENGL GS1010",
         ("speech recognition", "public policy"), {"latest_end": time(17, 30), "course_count": 4}),
        ("CC-POLS-BA", 3, POLS + " " + CC_CORE, ("human rights", "transportation planning"),
         {"preferred_teaching_styles": ["hands on"], "avoid_weekdays": [1], "course_count": 4}),
        ("SEAS-MECE-BS", 4, MECE + " MECE E3408", ("manufacturing", "energy conversion"),
         {"preferred_courses": ["MECE E3430"], "course_count": 4}),
        ("SEAS-EEE-BS", 4, EEE + " EACE E3255 EESC UN2100", ("water treatment", "environmental justice"),
         {"excluded_courses": ["SDEV UN2300"], "course_count": 5, "latest_end": time(19)}),
    )
    for index, (major, year, history, interests, preferences) in enumerate(cases):
        courses = history.split()
        start = datetime(2027, 2, 15 + index % 5, 12, tzinfo=ZoneInfo("America/New_York"))
        yield PlanInput(term=term, busy_blocks=[Interval(start=start, end=start.replace(hour=13, minute=30))], profile=Profile(
            major=major, year=year, graduation_term=f"{2031 - year}-spring",
            completed_courses=[f"{subject} {code}" for subject, code in zip(courses[::2], courses[1::2], strict=True)],
            interests=list(interests), preferred_workload="light" if index % 2 else "balanced",
            min_credits=12, max_credits=18, **preferences,
        ))
