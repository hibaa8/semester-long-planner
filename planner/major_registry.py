"""Undergraduate programs listed by the Columbia Bulletin for each school."""

import json
import re
from dataclasses import dataclass
from importlib.resources import files


@dataclass(frozen=True)
class Major:
    name: str
    url: str
    subjects: tuple[str, ...]
    catalog_url: str | None = None


# Engineering degree listings, CC departmental program pages, and the GS Majors directory.
MAJORS = {
    code: Major(row["name"], row["url"], tuple(row["subjects"]), row.get("catalog_url"))
    for code, row in json.loads(files("planner").joinpath("resources", "columbia-majors.json").read_text()).items()
}

SCHOOL_NAMES = {"SEAS": "Columbia Engineering", "CC": "Columbia College", "GS": "General Studies"}
SCHOOL_ALIASES = {
    "SEAS": ("SEAS", "Columbia Engineering", "Engineering", "C's", "School of Engineering and Applied Science",
             "Fu Foundation School of Engineering and Applied Science"),
    "CC": ("CC", "Columbia College"),
    "GS": ("GS", "General Studies", "School of General Studies", "Columbia General Studies"),
}
COMMON_ALIASES = {
    "CS": "Computer Science", "psych": "Psychology", "PSYC": "Psychology",
    "poli sci": "Political Science", "POLS": "Political Science", "Econ": "Economics",
    "Stats": "Statistics", "Biology": "Biological Sciences", "Film Studies": "Film and Media Studies",
    "African-American Studies": "African American and African Diaspora Studies",
    "Women's and Gender Studies": "Women’s, Gender, and Sexuality Studies",
}
ENGINEERING_ALIASES = {
    "Math": "Applied Mathematics", "Mathematics": "Applied Mathematics", "Applied Math": "Applied Mathematics",
    "APMA": "Applied Mathematics", "APHY": "Applied Physics", "BME": "Biomedical Engineering",
    "ChemE": "Chemical Engineering", "EE": "Electrical Engineering", "MECE": "Mechanical Engineering",
    "MechE": "Mechanical Engineering", "EEE": "Earth and Environmental Engineering",
    "Earth Environmental Engineering": "Earth and Environmental Engineering",
    "MSAE": "Materials Science", "Materials Science and Engineering": "Materials Science",
    "OR": "Operations Research", "QFFT": "Quantitative Finance and Financial Technology",
}
ARTS_ALIASES = {"Math": "Mathematics", "Applied Math": "Applied Mathematics", "APMA": "Applied Mathematics"}


def _words(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold().replace("\u200b", "").replace("&", " and ")))


def _major_key(value: str) -> str:
    key = _words(value)
    key = re.sub(r"\s+(?:b a|b s|ba|bs)$", "", key)
    return key.replace(" ", "")


SCHOOLS_BY_ALIAS = {_words(alias): school for school, aliases in SCHOOL_ALIASES.items() for alias in aliases}
NAMES_BY_SCHOOL = {
    school: {_major_key(major.name): code for code, major in MAJORS.items() if code.startswith(school + "-")}
    for school in SCHOOL_NAMES
}


def resolve_major(school: str, major: str) -> str | None:
    school_code = SCHOOLS_BY_ALIAS.get(_words(school))
    if not school_code:
        return None
    code = major.strip().upper()
    if code in MAJORS:
        return code if code.startswith(school_code + "-") else None
    key = _major_key(major)
    aliases = ENGINEERING_ALIASES if school_code == "SEAS" else ARTS_ALIASES
    for alias, name in (*aliases.items(), *COMMON_ALIASES.items()):
        if key == _major_key(alias):
            key = _major_key(name)
            break
    return NAMES_BY_SCHOOL[school_code].get(key)


def mentioned_major(message: str) -> str | None:
    """Resolve majors in planning intake when the model is unavailable."""
    query = f" {_words(message)} "
    school = next((code for alias, code in sorted(SCHOOLS_BY_ALIAS.items(), key=lambda item: -len(item[0]))
                   if alias != "engineering" and f" {alias} " in query), None)
    declared = re.search(r"\b(?:major is|major in|majoring in|studying) ", query)
    if declared:
        subject = query[declared.end():]
        candidates = (name for name in _MENTION_NAMES if subject.startswith(name + " "))
    else:
        candidates = (name for name in _MENTION_NAMES if f" {name} " in query)
    for candidate in candidates:
        if school:
            return resolve_major(school, candidate)
        default = "SEAS" if _major_key(candidate) in {"cs", "computerscience"} else "CC"
        return resolve_major(default, candidate) or resolve_major("SEAS", candidate) or resolve_major("GS", candidate)
    return None


_MENTION_NAMES = sorted(
    {_words(major.name) for major in MAJORS.values()} |
    {_words(alias) for aliases in (COMMON_ALIASES, ENGINEERING_ALIASES, ARTS_ALIASES)
     for alias in aliases if alias not in {"OR", "EE", "C's"}},
    key=lambda name: (-len(name), name),
)
