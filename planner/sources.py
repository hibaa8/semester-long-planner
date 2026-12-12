"""Public course catalog and instructor review adapters."""

import asyncio
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from itertools import product
import re
from time import monotonic
from urllib.parse import quote
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
import httpx

from .coursework import catalog_expectations
from .directory import bulletin_index_fingerprint, directory_rows, merge_directory
from .guardrails import public_evidence_get
from .major_registry import APPLIED_MATH_MS, MAJORS
from .preference_evidence import TEACHING_STYLES, catalog_search_terms, interest_program, normalized_name, phrase, same_instructor, supports_style
from .programs import (
    APMA_CODE, ARTS_PROGRAMS, COLLEGE, COLLEGE_SUBJECTS, CORE, CORE_COURSES, CS_DEPARTMENTS,
    CS_PROGRAM, ENGINEERING, ENGINEERING_CORE, GS, MODELED_PROGRAMS, PROGRAM_URLS,
    PSYCHOLOGY_SPECIAL_ELECTIVE, SEAS_CS_SCIENCE, applied_math_ms_rules, applied_math_ms_section, applied_mathematics_rules,
    college_core_rules, college_rules,
    computer_science_subject, engineering_core_rules, engineering_cs_science_rules, environmental_engineering_rules,
    expand_college_science, gs_core_rules, mechanical_engineering_rules,
)
from .schema import Citation, Interval, Requirement, Review, Section, TermSnapshot
from .tracing import span


BULLETIN = ENGINEERING
PROGRAM = CS_PROGRAM
CALENDAR = "https://registrar.columbia.edu/content/academic-calendar"
GLOBAL_CORE = f"{CORE}/global-core-requirement/"
SCIENCE_CORE = f"{CORE}/science-requirement/"
CULPA = "https://culpa.info"
SUBJECTS = ("computer-science", "applied-physics-applied-mathematics",
            "industrial-engineering-operations-research")
TERM_DATES = {
    "2027-spring": (date(2027, 1, 19), date(2027, 5, 3), date(2027, 3, 15), date(2027, 3, 19)),
}
DAYS = {"M": 0, "T": 1, "W": 2, "Th": 3, "R": 3, "F": 4, "Sa": 5, "Su": 6}
REVIEW_PAIR_LIMIT = 16
COURSE = re.compile(r"\b([A-Z]{4})\s*([A-Z]{1,2})\s*(\d{4})\b")
TIME = re.compile(r"^([A-Za-z\s]+?)\s+(\d{1,2}:\d{2}\s*[ap]m)\s*[-–]\s*(\d{1,2}:\d{2}\s*[ap]m)$", re.I)


class SourceUnavailable(Exception):
    pass


def course_code(text: str | None) -> str | None:
    if not text:
        return None
    found = COURSE.search(text.upper())
    return f"{found[1]} {found[2]}{found[3]}" if found else None


def core_list_rules(html, url, term):
    term_label = " ".join(reversed(term.split("-"))).title()
    groups = ({term_label: ("global", "Global Core", 2)} if url == GLOBAL_CORE else {
        "Science B": ("science-b", "Science B", 1), "Science C": ("science-c", "Science C", 1),
    })
    soup = BeautifulSoup(html, "html.parser")
    for heading in soup.select("h2"):
        group = groups.get(heading.get_text(" ", strip=True))
        if not group:
            continue
        codes = set()
        for element in heading.next_siblings:
            if getattr(element, "name", None) == "h2":
                break
            if getattr(element, "name", None) == "table" and "sc_courselist" in element.get("class", []):
                codes = {code for cell in element.select("td.codecol")
                         if (code := course_code(cell.get_text(" ", strip=True)))}
                break
        if codes:
            key, title, count = group
            yield Requirement(source=Citation(id=f"cc-core-{key}", kind="requirement", title=title, url=url),
                              courses=sorted(codes), count=count)


def prerequisites(block, code):
    if corequisite := block.select_one(".coreq"):
        prerequisite = block.select_one(".prereq")
        if (code == "ASTR BC1754" and prerequisite
                and "recommended preparation" in prerequisite.get_text(" ", strip=True).casefold()
                and "suggested parallel laboratory" in corequisite.get_text(" ", strip=True).casefold()):
            return []
        return None
    if code == "COMS W4721":
        # DSI's course description requires linear algebra plus probability/statistics.
        # SEAS lists MATH UN2015 as satisfying both areas.
        return [["MATH UN2015"]] + [
            [linear, probability]
            for linear in ("MATH UN2010", "MATH UN2020", "COMS W3251", "APMA E2101", "APMA E3101")
            for probability in ("STAT UN1201", "STAT GU4001", "IEOR E3658")
        ]
    prerequisite = block.select_one(".prereq")
    values = []
    if prerequisite:
        sentence = prerequisite.get_text(" ", strip=True)
        values = list(dict.fromkeys(course_code(link.get_text(" ", strip=True))
                                    for link in prerequisite.select("a.bubblelink")))
        values = [value for value in values if value]
    else:
        description = block.select_one(".courseblockdesc")
        text = description.get_text(" ", strip=True) if description else ""
        sibling = description.find_next_sibling() if description else None
        prose = sibling.get_text(" ", strip=True) if sibling and "closed" in sibling.get("class", []) else ""
        inline = re.search(r"\b(prerequisites?|corequisites?)\s*:\s*(.*)", f"{text} {prose}".strip(), re.I)
        if inline:
            if inline[1].casefold().startswith("co"):
                return None
            sentence = re.split(r"\.\s", inline[2], maxsplit=1)[0].strip()
            if re.match(r"none\b", sentence, re.I):
                return []
            if code == "PSYC BC2129" and set(COURSE.findall(sentence)) == {("PSYC", "BC", "1001"), ("COGS", "UN", "1001")}:
                # Both the Barnard and Columbia Bulletins name these two prerequisite options.
                return [["PSYC BC1001"], ["COGS UN1001"]]
            if code == "STAT UN1201" and sentence.casefold() == "one semester of calculus":
                return [["MATH UN1101"], ["MATH UN1102"], ["APMA E2000"]]
            if code == "EESC UN2100" and sentence.casefold() == "high school algebra":
                return [["MATH UN1101"], ["MATH UN1102"], ["APMA E2000"]]
        elif re.search(r"\b(?:prerequisites? (?:vary|differ)|corequisites?)\b", text, re.I):
            return None
        elif text or re.search(r"\b(?:assumes no prior programming background|no prerequisites)\.", prose, re.I):
            return []
        else:
            return None
    if code == "ASTR UN3105" and "one year of calculus-based physics" in sentence.casefold():
        # The introductory two-semester Engineering sequences satisfy the published preparation.
        return [list(pair) for pair in zip(SEAS_CS_SCIENCE[0][1], SEAS_CS_SCIENCE[1][1])]
    if code in {"COMS W3203", "CSEE W3827"} and "introductory" in sentence.lower() and "programming" in sentence.lower():
        # Sufficient known courses, rather than a claim that other introductions do not qualify.
        return [["COMS W1004"], ["COMS W1007"], ["ENGI E1006"]]
    if code == "COMS W3134" and values == ["COMS W1004"] and "Knowledge of Java" in sentence:
        return [values]
    if code == "COMS W3157" and set(values) == {"COMS W3134", "COMS W3137"}:
        return [[value] for value in values]
    if code == "MECE E3430" and values == ["MECE E3420"]:
        return [values]
    if code == "COMS W4701" and "any course on probability" in sentence.casefold() and set(values) == {
        "COMS W3134", "COMS W3136", "COMS W3137"
    }:
        return [[structures, probability] for structures in values
                for probability in ("MATH UN2015", "STAT UN1201", "STAT GU4001", "IEOR E3658")]
    if code == "COMS W4232" and any(value in " ".join(sentence.split()) for value in ("COMS W4231", "CSOR W4231")):
        # The degree catalog names Analysis of Algorithms as the prerequisite.
        return [["COMS W4231"]]
    if code == "COMS W4261" and set(values) >= {"COMS W3261", "CSOR W4231"} and "discrete math and probability" in sentence.casefold():
        return [[theory, "COMS W3203", probability] for theory in ("COMS W3261", "CSOR W4231")
                for probability in ("MATH UN2015", "IEOR E3658", "STAT UN1201", "STAT GU4001")]
    if code == "COMS W3770" and "familiarity with mathematical proof writing" in sentence.casefold():
        sentence = re.split(r"familiarity with mathematical proof writing", sentence, maxsplit=1, flags=re.I)[0].strip()
        # Discrete Mathematics covers the proof-writing preparation named in the Bulletin.
        sentence += " and (COMS W3203)"
    if code == "COMS W4774" and "COMS W4771" in " ".join(sentence.split()) and "multivariate calculus" in sentence.casefold():
        # A conservative documented path through the background listed in the Bulletin.
        return [list(dict.fromkeys(("COMS W4771", "COMS W3134", "CSOR W4231", calculus, linear, probability)))
                for calculus in ("MATH UN1201", "MATH UN1205", "APMA E2000")
                for linear in ("MATH UN2010", "MATH UN2015", "APMA E3101", "COMS W3251")
                for probability in ("MATH UN2015", "IEOR E3658", "STAT UN1201", "STAT GU4001")]
    if code in {"COMS W4170", "COMS W4705"} and set(values) == {
        "COMS W3134", "COMS W3136", "COMS W3137"
    }:
        return [[value] for value in values]
    if code in {"CSOR W4231", "CSOR E4231"} and "COMS W3136COMS W3137" in " ".join(sentence.split()):
        # The printed alternative has two course codes run together. Use the
        # clear Data Structures and Discrete Math path through the requirement.
        return [["COMS W3134", "COMS W3203"]]
    # These Bulletin entries duplicate current course codes with legacy designators.
    # Require the listed modern coursework and leave adviser-approved equivalents unresolved.
    math_requirements = {
        "MATH GU4007": [["MATH UN3007"]],
        "MATH GU4041": [["MATH UN1102", "MATH UN1202", "MATH UN2010"]],
        "MATH GU4042": [["MATH UN1102", "MATH UN1202", "MATH UN2010"]],
        "MATH GU4043": [["MATH GU4041", "MATH GU4042"]],
        "MATH GU4045": [["MATH GU4041", "MATH GU4042", "MATH UN3007"]],
        "MATH GU4155": [["MATH GU4061"], ["MATH UN3007"]],
        "APMA E4008": [["APMA E3101", "APMA E4007"]],
        "APPH E6102": [["APPH E6101"]],
    }.get(code)
    if math_requirements:
        current = {f"{subject} {designation}{number}" for subject, designation, number in COURSE.findall(sentence)
                   if designation in {"UN", "GU", "E"}}
        if current == {value for group in math_requirements for value in group}:
            return math_requirements
    if code == "APMA E4200" and "course in ordinary differential equations" in sentence.casefold():
        return [["MATH UN2030"]]
    if code == "STAT GU4001" and "calculus through multiple integration and infinite sums" in sentence.casefold():
        return [["MATH UN1102", course] for course in ("MATH UN1202", "MATH UN1205", "APMA E2000")]
    expression = re.sub(r"^prerequisites?:\s*", "", sentence, flags=re.I)
    expression = re.sub(r"[;., ]+or (?:instructor['’]s permission|permission of the instructor|(?:the )?equivalents?)[. ]*$", "", expression,
                        flags=re.I).strip(" .")
    # Only accept unambiguous OR lists or ANDs of parenthesized OR lists.
    groups = re.split(r"(?<=\))\s+and\s+(?=\()", expression, flags=re.I)
    options = []
    for group in groups:
        group = group.strip().removeprefix("(").removesuffix(")").strip()
        # Parentheses between alternatives are display wrappers, not precedence
        # when the only operator in the group is OR.
        residual = " ".join(COURSE.sub(" COURSE ", group.upper()).replace("(", " ").replace(")", " ").split())
        codes = [f"{match[1]} {match[2]}{match[3]}" for match in COURSE.finditer(group.upper())]
        if re.fullmatch(r"COURSE(?: OR COURSE)*", residual):
            options.append([(value,) for value in dict.fromkeys(codes)])
        elif len(groups) == 1 and re.fullmatch(r"COURSE(?: AND COURSE)+", residual):
            return [list(dict.fromkeys(codes))]
        else:
            return None
    return [list(dict.fromkeys(course for choice in path for course in choice)) for path in product(*options)]


def meetings_for(texts, term):
    start, end, recess_start, recess_end = TERM_DATES[term]
    zone = ZoneInfo("America/New_York")
    results = []
    for text in texts:
        match = TIME.fullmatch(" ".join(text.split()))
        if not match:
            if ":" in text and re.search(r"\d{1,2}:\d{2}", text):
                return None
            continue
        day_tokens = re.findall(r"Th|Sa|Su|[MTWRF]", match[1])
        if "".join(day_tokens) != "".join(match[1].split()):
            return None
        local_start, local_end = (datetime.strptime(t.replace(" ", "").upper(), "%I:%M%p").time()
                                  for t in match.groups()[1:])
        if local_start >= local_end:
            return None
        for day in day_tokens:
            current = start + timedelta(days=(DAYS[day] - start.weekday()) % 7)
            while current <= end:
                if not recess_start <= current <= recess_end:
                    results.append(Interval(start=datetime.combine(current, local_start, zone),
                                            end=datetime.combine(current, local_end, zone)))
                current += timedelta(days=7)
    return results or None


def bulletin_sections(html: str, url: str, term: str, *, course_templates=None, with_sections=True):
    term_label = " ".join(reversed(term.split("-"))).title()
    for block in BeautifulSoup(html, "html.parser").select(".courseblock"):
        title_tag = block.select_one(".courseblocktitle")
        if not title_tag:
            continue
        raw_title = title_tag.get_text(" ", strip=True)
        code = course_code(raw_title)
        if not code:
            continue
        title = COURSE.sub("", raw_title, count=1).strip().lstrip(".").strip()
        catalog_credit = re.search(r"\.\s+(\d+(?:\.\d+)?)\s+(?:points?|credits?)", title, flags=re.I)
        title = title[:catalog_credit.start()] if catalog_credit else title
        prereqs = prerequisites(block, code)
        description = block.select_one(".courseblockdesc")
        # Exclude prerequisite mentions from interest matching.
        if description:
            for note in description.select(".prereq, .coreq"):
                note.decompose()
        description_text = description.get_text(" ", strip=True) if description else ""
        sibling = description.find_next_sibling() if description else None
        if sibling and sibling.name == "p" and "closed" in sibling.get("class", []):
            description_text = " ".join(filter(None, (description_text, sibling.get_text(" ", strip=True))))
        template = Section(
            id=code, course_id=code, title=title, credits=float(catalog_credit[1]) if catalog_credit else 0, status="unknown",
            meetings=None, prerequisites=prereqs,
            topics=sorted(set(re.findall(r"[a-z]{3,}", title.casefold()))),
            description=description_text, catalog_terms=catalog_search_terms(description_text),
            catalog_expectations=catalog_expectations(description_text),
            source=Citation(id=code, kind="section", title=code, url=url),
        )
        if course_templates is not None:
            course_templates.setdefault(code, template)
        if not with_sections:
            continue
        for table in block.select("table.scheduletbl"):
            current = False
            for row in table.select("tr"):
                heading = row.select_one(".desc_sched_header")
                if heading:
                    current = " ".join(heading.get_text(" ", strip=True).split()).startswith(f"{term_label}:")
                cells = row.find_all("td", recursive=False)
                if not current or len(cells) != 6:
                    continue
                texts = [cell.get_text(" ", strip=True) for cell in cells]
                section = re.fullmatch(r"(\d{3})/(\d{5})", texts[1])
                if not section or not re.fullmatch(r"\d+(?:\.\d+)?", texts[4]):
                    continue
                capacity = re.fullmatch(r"(\d+)\s*/\s*(\d+)", texts[5])
                status = ("open" if int(capacity[1]) < int(capacity[2]) else "closed") if capacity else "unknown"
                credits = float(texts[4])
                if credits == 0:
                    # Optional or linked zero-credit components need explicit section-link metadata.
                    continue
                id_ = f"{term}:{section[2]}"
                try:
                    meeting_text = list(cells[2].stripped_strings)
                    times = meetings_for(meeting_text, term)
                    if times and len(meeting_text) > 1 and not any(
                        TIME.fullmatch(" ".join(text.split())) for text in meeting_text[1:]
                    ):
                        location = " ".join(meeting_text[1:]).strip()
                        times = [meeting.model_copy(update={"location": location}) for meeting in times]
                except ValueError:
                    times = None
                yield template.model_copy(update={
                    "id": id_, "credits": credits, "status": status, "meetings": times, "instructor": texts[3] or None,
                    "enrolled": int(capacity[1]) if capacity and int(capacity[2]) else None,
                    "capacity": int(capacity[2]) if capacity and int(capacity[2]) else None,
                    "source": Citation(id=id_, kind="section", title=f"{code} section {section[1]}", url=url),
                })


def program_rule(id_, title, courses, count=1):
    return Requirement(source=Citation(id=f"seas-cs-{id_}", kind="requirement", title=title, url=PROGRAM),
                       courses=courses, count=count)


def program_requirements(html: str) -> list[Requirement]:
    soup = BeautifulSoup(html, "html.parser")
    headings = {"Computer Science Core": "core", "Area Foundation Courses": "foundation"}
    results = []
    for header in soup.find_all("h3"):
        title = header.get_text(" ", strip=True)
        if title == "Prerequisite to the CS Major":
            paragraph = header.find_next_sibling("p")
            if paragraph and course_code(paragraph.get_text(" ", strip=True)) == "ENGI E1006":
                results.append(program_rule("programming", title, ["ENGI E1006"]))
        if title == "Mathematics Requirements":
            table = header.find_next_sibling("table")
            if table:
                math_groups = defaultdict(list)
                current = None
                for row in table.select("tr"):
                    label = row.select_one(".areaheader")
                    if label:
                        current = label.get_text(" ", strip=True)
                    entry = row.select_one(".codecol")
                    code = course_code(entry.get_text(" ", strip=True)) if entry else None
                    if current and code:
                        math_groups[current].append(code)
                for index, (label, courses) in enumerate(math_groups.items(), 1):
                    if label == "Calculus Requirement":
                        for i, course in enumerate(courses, 1):
                            results.append(program_rule(f"calculus-{i}", label, [course]))
                    else:
                        results.append(program_rule(f"math-{index}", label, courses))
        if title not in headings:
            continue
        table = header.find_next_sibling("table")
        if table is None:
            continue
        groups = []
        for cell in table.select("td.codecol"):
            text = cell.get_text(" ", strip=True)
            code = course_code(text)
            if not code:
                continue
            if text.lower().startswith("or") and groups:
                groups[-1].append(code)
            else:
                groups.append([code])
        if title == "Area Foundation Courses":
            groups = [[code for group in groups for code in group]] if groups else []
        for i, group in enumerate(groups):
            results.append(Requirement(
                source=Citation(id=f"seas-cs-{headings[title]}-{i + 1}", kind="requirement", title=title, url=PROGRAM),
                courses=group, count=4 if title == "Area Foundation Courses" else 1,
            ))
    if not any(item.source.id.startswith("seas-cs-core") for item in results):
        raise SourceUnavailable("Could not extract the Computer Science Core requirements.")
    return results


def arts_cs_requirements(html, major):
    soup = BeautifulSoup(html, "html.parser")
    header = next((header for header in soup.find_all("h3")
                   if header.get_text(" ", strip=True) == "Major in Computer Science"), None)
    if header is None:
        raise SourceUnavailable("Could not locate the Computer Science BA program.")
    prefix = f"{major[:2].lower()}-cs"

    def rule(key, title, courses, count=1):
        return Requirement(source=Citation(id=f"{prefix}-{key}", kind="requirement",
                                           title=title, url=PROGRAM_URLS[major]), courses=courses, count=count)

    results = []
    area = ""
    for element in header.find_next_siblings():
        if element.name in {"h2", "h3"}:
            break
        if element.name == "h4":
            area = element.get_text(" ", strip=True)
        if element.name != "table":
            continue
        cells = [(cell.get_text(" ", strip=True)) for cell in element.select("td.codecol")]
        codes = [code for cell in cells if (code := course_code(cell))]
        if area.startswith("Mathematics Requirement") and codes:
            name = element.select_one(".areaheader")
            label = name.get_text(" ", strip=True).split(":")[0] if name else "Mathematics Requirement"
            results.append(rule(f"math-{len(results) + 1}", label, codes))
        elif area.startswith("Computer Science Core"):
            groups = []
            for cell in cells:
                if not (code := course_code(cell)):
                    continue
                if groups and cell.lower().startswith("or"):
                    groups[-1].append(code)
                else:
                    groups.append([code])
            results.extend(rule(f"core-{i}", "Computer Science Core", group) for i, group in enumerate(groups, 1))
        elif area.startswith("Area Foundation Courses") and codes:
            results.append(rule("foundation-1", "Area Foundation Courses", codes, 3))
    if sum("-math-" in r.source.id for r in results) != 3 or sum("-core-" in r.source.id for r in results) != 6 or not any(
        "-foundation-" in r.source.id for r in results
    ):
        raise SourceUnavailable("Could not verify the Computer Science BA core and mathematics groups.")
    return results


GTE_PREFIXES = CS_DEPARTMENTS | {
    "APMA", "APPH", "BMEN", "CHEN", "CIEN", "EAEE", "ELEN", "ENGI", "IEOR", "MECE",
    "MSEE", "MSAE", "ASTR", "BINF", "BIOL", "CHEM", "EESC", "EEEB", "MATH", "PHYS",
    "PSYC", "STAT", "ECON",
}
REVIEW_REQUIRED_ELECTIVES = {"COMS W3902", "COMS W3998", "COMS W3999", "COMS W4901", "COMS E6901"}


def elective_rules(sections, major="SEAS-CS-BS"):
    eligible = {}
    for section in sections:
        code = section.course_id
        match = COURSE.fullmatch(code)
        if match and section.credits >= 3 and int(match[3]) >= 3000 and code not in REVIEW_REQUIRED_ELECTIVES:
            eligible[code] = match[1]
    cs_courses = sorted(code for code, prefix in eligible.items() if computer_science_subject(prefix))
    if major != "SEAS-CS-BS":
        return [Requirement(
            source=Citation(id=f"{major[:2].lower()}-cs-electives", kind="requirement",
                            title="Computer Science Electives", url=PROGRAM_URLS[major]),
            courses=cs_courses, count=3,
        )]
    return [
        program_rule("cs-electives", "Computer Science Electives",
                     cs_courses, 4),
        program_rule("technical-electives", "General Technical Electives",
                     sorted(code for code, prefix in eligible.items() if prefix in GTE_PREFIXES), 4),
    ]


async def fetch_snapshot(client: httpx.AsyncClient, term: str, major: str, policies, *, stored=None, interest_urls=()) -> TermSnapshot:
    if major not in PROGRAM_URLS:
        raise SourceUnavailable("The Columbia Bulletin program could not be matched for this school and major.")
    if term not in TERM_DATES:
        if not re.fullmatch(r"20\d{2}-(spring|summer|fall)", term):
            raise SourceUnavailable("Specify a term such as Spring 2027.")
        try:
            rows, _, _ = await directory_rows(client, term, stored=stored)
        except (httpx.HTTPError, ValueError):
            rows = []
        detail = "Section data was found, but verified instructional dates are missing." if rows else "No verified section data and instructional dates were available."
        raise SourceUnavailable(f"Cannot build a verified schedule for {term}. {detail}")
    program_url = PROGRAM_URLS[major]
    program = MAJORS[major]
    is_engineering = major.startswith("SEAS-")
    is_gs = major.startswith("GS-")
    has_major_rules = major in MODELED_PROGRAMS
    core_pages = [f"{CORE}/{page}/" for page in CORE_COURSES]
    if major == APPLIED_MATH_MS:
        urls = [program_url, program.catalog_url, *(f"{COLLEGE}/{subject}/" for subject in ("mathematics", "statistics", "physics")),
                *(f"{BULLETIN}/{subject}/" for subject in (*SUBJECTS, "electrical-engineering", "biomedical-engineering"))]
        core_rules = []
    elif not is_engineering:
        urls = [program_url]
        if major in ARTS_PROGRAMS:
            urls.extend(f"{COLLEGE}/{subject}/" for subject in COLLEGE_SUBJECTS)
        elif program.catalog_url:
            urls.append(program.catalog_url)
        urls.extend(core_pages)
        core_rules = gs_core_rules() if is_gs else college_core_rules()
        if is_gs:
            urls.extend(rule.source.url for rule in core_rules)
            urls.extend((f"{COLLEGE}/english/", f"{COLLEGE}/art-history-archaeology/"))
        else:
            urls.extend((GLOBAL_CORE, SCIENCE_CORE))
        if major.endswith("-PSYC-BA"):
            urls.append(PSYCHOLOGY_SPECIAL_ELECTIVE)
        if major.endswith("-CS-BA"):
            urls.extend(f"{BULLETIN}/{subject}/" for subject in SUBJECTS)
    elif major not in {"SEAS-CS-BS", "SEAS-EEE-BS", "SEAS-MECE-BS"}:
        urls = [program_url, program.catalog_url, f"{COLLEGE}/economics/"]
        urls += [f"{CORE}/{page}/" for page in ("university-writing", "art-humanities", "music-humanities")]
        if major == APMA_CODE:
            urls.extend((f"{COLLEGE}/mathematics/", f"{COLLEGE}/statistics/"))
        core_rules = engineering_core_rules(ENGINEERING_CORE)
    else:
        subjects = SUBJECTS if major == "SEAS-CS-BS" else (
            "earth-environmental-engineering", "applied-physics-applied-mathematics", "chemical-engineering",
        )
        related = ("mathematics", "statistics", "economics")
        if major == "SEAS-CS-BS":
            related += ("physics", "chemistry", "ecology-evolution-environmental-biology")
        if major == "SEAS-MECE-BS":
            subjects = ("mechanical-engineering", "applied-physics-applied-mathematics", "civil-engineering-engineering-mechanics",
                        "electrical-engineering", "industrial-engineering-operations-research", "computer-science")
            related += ("chemistry", "physics")
        if major == "SEAS-EEE-BS":
            related += ("earth-environmental-sciences", "chemistry", "physics", "biological-sciences")
        urls = [program_url, *(f"{BULLETIN}/{subject}/" for subject in subjects),
                *(f"{COLLEGE}/{subject}/" for subject in related),
                f"{CORE}/university-writing/", f"{CORE}/art-humanities/", f"{CORE}/music-humanities/"]
        core_rules = engineering_core_rules(ENGINEERING_CORE)
    urls = list(dict.fromkeys(url for url in (*urls, *interest_urls) if url))

    async def fetch(url):
        with span("tool", "Fetch Columbia Bulletin", source=url) as details:
            response = await public_evidence_get(client, url)
            details["http_status"] = response.status_code
            response.raise_for_status()
            return response.text

    results = await asyncio.gather(*(fetch(url) for url in urls), directory_rows(client, term, stored=stored),
                                   return_exceptions=True)
    directory = results.pop()
    rows, method, directory_date = directory if isinstance(directory, tuple) else ([], "bulletin", None)
    if major in {"SEAS-CS-BS", "SEAS-EEE-BS", "SEAS-MECE-BS", *ARTS_PROGRAMS} and any(
        isinstance(result, BaseException) for result in results[:2]
    ):
        raise SourceUnavailable("The Columbia Bulletin could not be reached. Try again or configure a verified snapshot.")
    requirements = []
    if major == "SEAS-CS-BS":
        requirements = [*program_requirements(results[0]), *engineering_cs_science_rules()]
    elif major.endswith("-CS-BA"):
        requirements = arts_cs_requirements(results[0], major)
    templates, sections = {}, {}
    special_electives = set()
    for url, html in zip(urls, results):
        if isinstance(html, str):
            if url in {GLOBAL_CORE, SCIENCE_CORE}:
                core_rules.extend(core_list_rules(html, url, term))
                continue
            if url == PSYCHOLOGY_SPECIAL_ELECTIVE:
                special_electives = {
                    code for cell in BeautifulSoup(html, "html.parser").select("main article dd, main article td")
                    if (code := course_code(cell.get_text(" ", strip=True)))
                }
                continue
            for section in bulletin_sections(html, url, term, course_templates=templates):
                sections.setdefault(section.id, section)
    section_records = (merge_directory(sections.values(), rows, term, meetings_for, templates=templates,
                                       live=method == "live_api") if rows else list(sections.values()))
    # These section designations belong to different undergraduate schools.
    other_school = {"CC", "GS"} - ({"GS"} if major.startswith("GS-") else {"CC"})
    section_records = [section for section in section_records if section.course_id.split()[1][:2] not in other_school]
    if major == APPLIED_MATH_MS:
        section_records = [section for section in section_records if applied_math_ms_section(section)]
    if not section_records:
        raise SourceUnavailable("Columbia Bulletin returned no section records for this term.")
    coverage = (f"Checked all {len(rows):,} Directory listings. Matched {len(section_records):,} section records "
                "to published course information for this school before checking eligibility.") if rows else None
    if major.endswith(("-CS-BS", "-CS-BA")):
        requirements.extend(elective_rules([*templates.values(), *section_records], major))
    elif major == "SEAS-EEE-BS":
        requirements.extend(environmental_engineering_rules())
    elif major == "SEAS-MECE-BS":
        requirements.extend(mechanical_engineering_rules())
    elif major == APMA_CODE:
        requirements.extend(applied_mathematics_rules())
    elif major == APPLIED_MATH_MS:
        requirements.extend(applied_math_ms_rules([*templates.values(), *section_records]))
    elif major in ARTS_PROGRAMS:
        requirements.extend(college_rules(major, [*templates.values(), *section_records],
                                          special_electives=special_electives))
    requirements.extend(core_rules)
    requirements = expand_college_science(requirements, [*templates.values(), *section_records])
    directory_warning = {
        "live_api": "Course Directory API data was retrieved during this refresh.",
        "postgres_snapshot": f"Using the most recent stored Directory snapshot, dated {directory_date.date() if directory_date else 'unknown'}. Verify current availability in Vergil.",
        "local_backup": "The live Course Directory API was unavailable. Using your local export dated "
                        f"{directory_date.astimezone(ZoneInfo('America/New_York')).date() if directory_date else 'unknown'}. "
                        "Verify current section availability in Vergil.",
        "bulletin": "The Course Directory API and local backup were unavailable. Using public Bulletin observations.",
    }[method]
    as_of = datetime.now(timezone.utc)
    digest = sha256((major + method + bulletin_index_fingerprint() + "".join(
        value for value in results if isinstance(value, str)) + str(rows)).encode()).hexdigest()[:14]
    return TermSnapshot(id=f"columbia-{term}-{digest}", term=term, major=major, as_of=as_of,
                        demo=False, sections=section_records, requirements=requirements,
                        policies=[policy for policy in policies if policy.source.url],
                        warnings=[
                            directory_warning,
                            *([coverage] if coverage else []),
                            "Published enrollment and capacity may change before you register.",
                            "Degree progress estimates use the catalog rules and course credits available in this snapshot. Transfer, grading, exceptions and other school requirements still need confirmation.",
                            *(["Global Core course matches use the published list for the target term. Confirm any earlier approvals in Stellic."]
                              if any(rule.source.id == "cc-core-global" for rule in core_rules) else []),
                            *(
                                ["General Studies Core coverage currently includes University Writing, Art Humanities and Music Humanities."]
                                if major.startswith("GS-") else []
                            ),
                            *(
                                ["Earth and Environmental Engineering coverage includes published named courses and selected choices. Check lab sequences and adviser-approved elective requirements separately."]
                                if major == "SEAS-EEE-BS" else []
                            ),
                            *(["Mechanical Engineering uses named Standard Track courses. Confirm track, entry-year rules, technical elective credits, and Core choices in Stellic."]
                              if major == "SEAS-MECE-BS" else []),
                            *([f"For {program.name}, the planner uses published subject areas and school Core rules. "
                                "Check which courses count toward your major in the Bulletin or Stellic."]
                              if not has_major_rules else []),
                            *(["Applied Mathematics planning includes named courses and published substitutions. "
                               "Confirm the required APMA E2001 recitation and any adviser-approved choices in Vergil or Stellic."]
                              if major == APMA_CODE else []),
                            *(["The MS requires APMA E6100 Research Seminar separately from the 30 degree credits. "
                               "Confirm its registration and any department-approved electives with APAM."]
                              if major == APPLIED_MATH_MS else []),
                            f"Standard weekly meetings follow the term calendar at {CALENDAR}. Verify section-specific exceptions in Vergil.",
                            *["An additional Bulletin subject page was unavailable." for item in results
                              if isinstance(item, BaseException)],
                        ])


def workload_rating(text, *, dedicated=False) -> bool | None:
    if not isinstance(text, str):
        return None
    text = " ".join(text.casefold().replace("-", " ").split())
    modifier = r"(?:(?:particularly|very|pretty|fairly|quite|generally|relatively|surprisingly) )?"
    light_pattern = (rf"\b(?:not {modifier}(?:heavy|time consuming)|light workload|minimal workload|"
                     rf"little work|manageable workload|moderate workload|workload (?:is |was )?{modifier}"
                     r"(?:light|manageable|moderate))\b")
    heavy_pattern = (rf"\b(?:heavy workload|workload (?:is |was )?{modifier}heavy|very time consuming|"
                     r"extremely time consuming|a lot of work|takes? a lot of time)\b")
    if dedicated:
        # This field specifically describes workload. The same words in the
        # general review may describe a professor, exam or unrelated topic.
        light_pattern += r"|\b(?:manageable|moderate|not (?:too )?bad|very light)\b"
        heavy_pattern += r"|\b(?:demanding|heavy|intense|time intensive|time consuming|overwhelming)\b"
    light = bool(re.search(light_pattern, text))
    heavy = bool(re.search(heavy_pattern, re.sub(light_pattern, "", text)))
    return heavy if light != heavy else None


def plan_review_sections(candidates, focus=None):
    sections = {section.id: section for candidate in candidates for section in candidate.sections}
    counts = Counter((section.course_id, section.instructor) for candidate in candidates for section in candidate.sections)
    return sorted(sections.values(), key=lambda section: (
        -focus.section_priority(section) if focus else 0,
        -counts[(section.course_id, section.instructor)],
    ))



def review_course_matches(query, code, title):
    wanted = phrase(query)
    if wanted in {"ai", "a i"}:
        wanted = "artificial intelligence"
    if wanted == phrase(title):
        return True
    if not code:
        return False
    subject, _, number = code.partition(" ")
    return wanted == phrase(f"{subject} {number[-4:]}") or wanted.replace(" ", "") == phrase(code).replace(" ", "")


async def culpa_json(client, path, params=None):
    with span("tool", "Fetch CULPA evidence", endpoint=path) as details:
        response = await public_evidence_get(client, f"{CULPA}/api/{path}", params=params)
        details["http_status"] = response.status_code
        response.raise_for_status()
        return response.json()


def culpa_review(row, code, section_id):
    review_id = row["review_id"]
    course_id = row["course_header"]["course_id"]
    rating = row.get("rating")
    content = " ".join(str(row.get("content") or "").split())
    workload = " ".join(str(row.get("workload") or "").split())
    reported_load = workload_rating(workload, dedicated=True)
    person = row["professor_header"]
    name = f"{person['first_name']} {person['last_name']}"
    source = Citation(id=f"culpa-review:{review_id}", kind="review", title=f"CULPA review · {name} · {code}",
                      url=f"{CULPA}/course/{quote(str(course_id))}")
    submitted = str(row.get("submission_date") or "")
    try:
        published = date.fromisoformat(submitted[:10])
    except ValueError:
        published = None
    return Review(source=source, section_id=section_id, provider_instructor_id=person["professor_id"],
                  provider_instructor_name=name, provider_course_id=course_id, provider_course_code=code,
                  provider_published_on=published,
                  fit=rating / 5 if isinstance(rating, (int, float)) and 1 <= rating <= 5 else None,
                  summary=content[:140],
                  teaching_styles=[style[0] for style in TEACHING_STYLES if supports_style(content, style[0])],
                  heavy=reported_load if reported_load is not None else workload_rating(content),
                  workload=workload[:180] or None)


async def fetch_instructor_history(client, instructor, course_query=None):
    """Read course-specific reviews for an instructor already verified in a Columbia listing."""
    names = normalized_name(instructor).split()
    people = await culpa_json(client, "professor/search",
                              {"queryString": f"{names[0]} {names[-1]}", "maxResults": 10})
    ids = {row["professor_id"] for result in people
           if (row := result.get("professor_header")) and
           same_instructor(instructor, f"{row['first_name']} {row['last_name']}")}
    if len(ids) != 1:
        return {}
    instructor_id = ids.pop()
    if course_query:
        term = "Artificial Intelligence" if phrase(course_query) in {"ai", "a i"} else course_query
        courses = await culpa_json(client, "course/search", {"queryString": term, "maxResults": 10})
        course_ids = list(dict.fromkeys(header["course_id"] for result in courses
                                        if (header := result.get("course_header")) and
                                        review_course_matches(term, header.get("course_code"), header.get("course_name", ""))))[:3]
        pages = await asyncio.gather(*(culpa_json(client, f"review/course/{course_id}",
                                                {"page": 1, "professor_filter": instructor_id})
                                       for course_id in course_ids))
    else:
        course_ids = []
        pages = [await culpa_json(client, f"review/professor/{instructor_id}", {"page": 1})]
    matches = {}
    seen = set()
    for page in pages:
        for row in page.get("reviews", []):
            header = row["course_header"]
            code, title = header.get("course_code"), header.get("course_name")
            if not code or not title or row["professor_header"]["professor_id"] != instructor_id:
                continue
            if course_query and (header["course_id"] not in course_ids or not review_course_matches(term, code, title)):
                continue
            if row["review_id"] in seen:
                continue
            seen.add(row["review_id"])
            _, reviews = matches.setdefault(code, (title, []))
            reviews.append(culpa_review(row, code, f"culpa-course:{header['course_id']}"))
    return matches


async def fetch_reviews(client: httpx.AsyncClient, sections, *, per_pair_limit=4) -> tuple[list[Review], list[str]]:
    unique = defaultdict(list)
    for section in sections:
        if section.instructor:
            unique[(section.course_id, section.instructor)].append(section.id)
    selected = list(unique.items())[:REVIEW_PAIR_LIMIT]
    errors = 0
    limiter = asyncio.Semaphore(5)
    searches = {}

    async def get(path, params=None):
        async with limiter:
            return await culpa_json(client, path, params)

    async def search(kind, query):
        key = (kind, query)
        if key not in searches:
            searches[key] = asyncio.create_task(get(f"{kind}/search", {"queryString": query, "maxResults": 10}))
        return await searches[key]

    async def match(pair, section_ids):
        nonlocal errors
        code, instructor = pair
        try:
            name = normalized_name(instructor).split()
            if len(name) < 2:
                return []
            query = f"{name[0]} {name[-1]}"
            courses, people = await asyncio.gather(search("course", code), search("professor", query))
            names = [person["professor_header"] for person in people if "professor_header" in person]
            people_ids = {p["professor_id"] for p in names
                          if same_instructor(instructor, f"{p['first_name']} {p['last_name']}")}
            course_ids = list(dict.fromkeys(row["course_header"]["course_id"] for row in courses
                                           if "course_header" in row and
                                           course_code(row["course_header"]["course_code"]) == code))[:3]
            if len(people_ids) != 1:
                return []
            instructor_id = next(iter(people_ids))
            pages = await asyncio.gather(*(get(f"review/course/{id_}", {"page": 1, "professor_filter": instructor_id})
                                           for id_ in course_ids))
            reviews = {}
            for page in pages:
                for row in page["reviews"]:
                    if row["professor_header"]["professor_id"] == instructor_id and course_code(
                        row["course_header"]["course_code"]
                    ) == code:
                        reviews[row["review_id"]] = row
            latest = sorted(reviews.values(), key=lambda review: str(review.get("submission_date") or ""), reverse=True)
            return [culpa_review(review, code, sid) for review in latest[:per_pair_limit] for sid in section_ids]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            errors += 1
            return []

    layers = await asyncio.gather(*(match(pair, ids) for pair, ids in selected))
    warnings = []
    if errors:
        warnings.append("CULPA could not supply evidence for some instructors. Missing scores are shown as unavailable.")
    if len(selected) < len(unique):
        warnings.append(f"Instructor evidence lookup was capped at {REVIEW_PAIR_LIMIT} course and instructor pairs.")
    return [review for layer in layers for review in layer], warnings


class LivePlanner:
    def __init__(self, workflow, policies, transport=None, *, stored=None):
        self.workflow = workflow
        self.policies = policies
        self.transport = transport
        self.stored = stored
        self.snapshots = {}

    async def load_snapshot(self, request):
        term, major = request.term, request.profile.major
        interest_urls = tuple(sorted({program.catalog_url or program.url for interest in (*request.profile.interests, request.profile.minor or "")
                                      if (program := interest_program(interest))}))
        key = term, major, interest_urls
        with span("skill", "Load term sections and program rules", term=term) as details:
            cached = self.snapshots.get(key)
            if cached and monotonic() < cached[0]:
                snapshot = cached[1]
                details["cache_hit"] = True
            else:
                async with httpx.AsyncClient(timeout=httpx.Timeout(8, connect=4), follow_redirects=True,
                                             transport=self.transport) as client:
                    snapshot = await fetch_snapshot(client, term, major, self.policies, stored=self.stored,
                                                    interest_urls=interest_urls)
                self.snapshots[key] = (monotonic() + 300, snapshot)
                details["cache_hit"] = False
            details.update(section_count=len(snapshot.sections), snapshot_id=snapshot.id)
            details["summary"] = snapshot.warnings[0] if snapshot.warnings else "Used the verified term snapshot."
            return snapshot

    async def plan(self, request, snapshot=None, previous=(), *, focus=None):
        from .schema import Blocked

        if snapshot is None:
            try:
                snapshot = await self.load_snapshot(request)
            except SourceUnavailable as exc:
                return Blocked(codes=["LIVE_CATALOG_UNAVAILABLE"], message=str(exc)), None
        async with httpx.AsyncClient(timeout=httpx.Timeout(8, connect=4), follow_redirects=True,
                                     transport=self.transport) as client:
            prepared = self.workflow.prepare(request, snapshot, previous, focus=focus)
            if isinstance(prepared, Blocked):
                return prepared, snapshot
            with span("agent", "Teacher Agent · live lookup") as agent:
                sections = plan_review_sections(prepared[1], focus)
                try:
                    async with asyncio.timeout(12):
                        reviews, warnings = await fetch_reviews(client, sections)
                except TimeoutError:
                    reviews, warnings = [], ["CULPA lookup timed out. Missing instructor scores are shown as unavailable."]
                with span("skill", "Normalize matched reviews") as details:
                    details["attached_review_count"] = len(reviews)
                agent["summary"] = (
                    f"Queried CULPA for {len(sections)} section records using the course code and listed professor. "
                    f"Matched {len(reviews)} reviews across {len({r.section_id for r in reviews})} sections. "
                    f"Review records: {', '.join(dict.fromkeys(r.source.id for r in reviews)) or 'none'}."
                )
                snapshot = snapshot.model_copy(update={
                    "reviews": reviews,
                    "warnings": [*snapshot.warnings, *warnings],
                })
            return self.workflow.finish(request, snapshot, prepared, previous, focus=focus), snapshot
