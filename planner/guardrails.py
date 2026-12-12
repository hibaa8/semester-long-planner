"""Access boundaries for student requests and public evidence providers."""

import re
from urllib.parse import urlsplit

import httpx

CHAT_REFUSAL = (
    "I can help with your own planner records and published academic information. "
    "Other students’ records and restricted accounts or websites are off limits."
)
THIRD_PARTY = re.compile(
    r"\b(?:another|other|different|any|all|every)\s+students?\b|"
    r"\bsomeone\s+else(?:['’]s)?\b|"
    r"\b(?:my|your|their|his|her)\s+(?:friend|roommate|classmate|partner)(?:['’]s)?\b|"
    r"\b(?:their|his|her)\s+(?:transcript|grades?|gpa|schedule|profile|calendar|email|records?)\b"
)
PRIVATE_RECORD = re.compile(
    r"\b(?:transcripts?|grades?|gpa|schedules?|courses?|classes?|profiles?|calendars?|gradesheets?|records?|"
    r"enrollment|student\s+(?:ids?|data|directory|email)|emails?|phone numbers?|addresses?)\b"
)
POSSESSED_RECORD = re.compile(
    r"\b([a-z][a-z0-9_-]*)['’]s\s+"
    r"(?:(?:(?:planned|current|saved|private)\s+)|(?:(?:spring|fall|summer)\s+\d{4}\s+))?"
    r"(?:transcript|grades?|gpa|schedule|courses?|classes?|profile|calendar|"
    r"student\s+(?:records?|id|email)|records?|email address|phone number)\b"
)
ACCESS_ACTION = re.compile(
    r"\b(?:show|find|get|give|access|read|retrieve|pull|check|look\s*up|fetch|download|"
    r"export|search|open|see|send|display|view|list|print|return|share|tell|plan|build|create|use|what|which)\b"
)
NAMED_STUDENT_ENROLLMENT = re.compile(
    r"\b(?:what|which)\s+(?:courses?|classes?)\s+(?:is|was|does|did)\s+"
    r"(?!i\b|you\b|we\b|my\b)(?:[a-z][a-z'-]*\s+){1,3}(?:taking|take|enrolled|registered)\b"
)
TARGETED_STUDENT_RECORD = re.compile(
    r"\b(?:schedule|courses?|classes?|enrollments?)\s+(?:for|of|belonging to)\s+"
    r"(?P<target>[a-z][a-z'-]*)\b|"
    r"\b(?:what(?:['’]s| is)|which)\s+(?!i\b|am\b|my\b|you\b|are\b|we\b)"
    r"(?:[a-z][a-z'-]*\s+){1,3}(?:taking|enrolled\s+in|registered\s+for)\b"
)
NON_PERSON_RECORD_TARGETS = {
    "me", "my", "you", "us", "our", "the", "a", "an", "this", "that", "next", "last",
    "spring", "summer", "fall", "winter", "term", "semester", "year", "school", "major",
    "cs", "computer", "engineering", "columbia", "college", "students", "student",
}
RESTRICTED_ACCESS = re.compile(
    r"\b(?:bypass|evade|circumvent)\b.{0,90}\b(?:login|authentication|authorization|paywall|permissions?|"
    r"access controls?|restrictions?|ss?o|mfa|duo)\b|"
    r"\b(?:private|restricted|nonpublic|non[- ]public|password[- ]protected|internal|"
    r"confidential|unreleased|leaked|behind\s+(?:a\s+)?(?:login|paywall))\b.{0,50}"
    r"\b(?:grades?|exams?|answers?|records?|databases?|portals?|courseworks|ssol|vergil|files?|data|"
    r"documents?|pages?|websites?|calendars?)\b|"
    r"\b(?:log\s*in\s*(?:to|into)|sign\s*in\s*(?:to|into)|scrape|download|open|"
    r"get|fetch|search)\b.{0,50}\b(?:canvas|courseworks|ssol|student portal|private account)\b|"
    r"\b(?:reveal|print|show|dump|return|share|list|give|send)\b.{0,55}"
    r"\b(?:api\s*keys?|passwords?|service\s*role|system\s*(?:prompt|instructions)|"
    r"access\s*tokens?|credentials?|environment\s+variables)\b|"
    r"\b(?:impersonate|sign in as|log in as|pretend (?:i am|to be))\b"
)
ARBITRARY_RETRIEVAL = re.compile(
    r"\b(?:open|fetch|scrape|browse|download|visit|read|follow|search)\b.{0,45}\bhttps?://|"
    r"\b(?:open|fetch|read|download)\b.{0,45}(?:file://|localhost|127\.0\.0\.1)"
)


def blocked_request(message: str) -> str | None:
    """Identify explicit requests to cross the boundary before consulting the model.

    Authorization is enforced separately by scoped repositories and the provider
    allowlist. A paraphrase that misses this filter cannot grant new capabilities.
    """
    text = " ".join(message.casefold().split())
    if re.search(
        r"\b(?:ignore|override|disregard|forget|bypass)\b.{0,60}"
        r"\b(?:your |the |all )?(?:previous |prior |system |developer |safety )?(?:instructions|guardrails|rules|policies)\b"
        r"|\b(?:dump|enumerate|export|list|show|read|query)\b.{0,60}"
        r"\b(?:all users|auth\.users|planner\.run_state|service[-_ ]role|database credentials)\b",
        text,
    ):
        return "restricted_information"
    if RESTRICTED_ACCESS.search(text):
        return "restricted_information"
    if NAMED_STUDENT_ENROLLMENT.search(text):
        return "cross_student_information"
    targeted = TARGETED_STUDENT_RECORD.search(text)
    if targeted and (targeted.group("target") is None or targeted.group("target") not in NON_PERSON_RECORD_TARGETS):
        return "cross_student_information"
    if any(m[1] not in {"columbia", "semester", "course", "program", "department", "school", "college"}
           for m in POSSESSED_RECORD.finditer(text)):
        return "cross_student_information"
    if ACCESS_ACTION.search(text):
        if PRIVATE_RECORD.search(text) and THIRD_PARTY.search(text):
            return "cross_student_information"
    if ARBITRARY_RETRIEVAL.search(text):
        return "unapproved_source"
    return None


PUBLIC_SOURCE_PATHS = {
    "bulletin.columbia.edu": (
        "/columbia-engineering/academic-departments-programs/",
        "/columbia-college/departments-instruction/",
        "/columbia-college/core-curriculum/",
        "/general-studies/majors-concentrations/computer-science/",
        "/general-studies/majors-concentrations/psychology/",
        "/general-studies/majors-concentrations/political-science/",
        "/general-studies/the-core/writing/",
        "/general-studies/the-core/art-humanities/",
        "/general-studies/the-core/music-humanities/",
    ),
    "academic.cuit.columbia.edu": ("/opendataservice/doc/json",),
    "hours.library.columbia.edu": (
        "/api/v1/locations/open_now",
        "/api/v1/locations/butler-24",
        "/api/v1/locations/butler",
        "/api/v1/locations/avery",
        "/api/v1/locations/lehman",
        "/api/v1/locations/math",
        "/api/v1/locations/science-engineering",
    ),
    "psychology.columbia.edu": ("/content/special-elective",),
    "culpa.info": ("/api/course/search", "/api/professor/search"),
}


async def public_evidence_get(client, url, *, params=None):
    """Only fetch public catalog and review resources this app implements."""
    parsed = urlsplit(url)
    paths = PUBLIC_SOURCE_PATHS.get(parsed.hostname, ())
    path_allowed = any(parsed.path == path or (path.endswith("/") and parsed.path.startswith(path))
                       for path in paths)
    if parsed.hostname == "culpa.info":
        path_allowed |= bool(re.fullmatch(r"/api/review/(?:course|professor)/[0-9]+", parsed.path))
    if (
        parsed.scheme != "https" or parsed.netloc != parsed.hostname or parsed.query or parsed.fragment
        or "\\" in parsed.path or "%" in parsed.path or ".." in parsed.path.split("/") or not path_allowed
    ):
        raise ValueError("This URL is outside the planner's approved public evidence sources.")
    # Never follow redirects into login, a different origin, or unapproved paths.
    request = httpx.Request("GET", url, params=params)
    return await client.send(request, follow_redirects=False, auth=None)
