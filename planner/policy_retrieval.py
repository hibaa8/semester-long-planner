"""Retrieve reviewed Columbia policy passages and compose a cited answer."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
import re
from zoneinfo import ZoneInfo

from .chat import requested_term
from .registration import CALENDAR_URL
from .schema import Citation, Message, StrictModel
from .tracing import span


Topic = Literal["drop", "pass-fail", "double-count", "cross-registration", "core-registration"]
School = Literal["CC", "GS", "SEAS", "other"]
SCHOOLS = {"CC": "Columbia College", "GS": "General Studies", "SEAS": "Columbia Engineering"}
SCHOOL_NAMES = {
    "CC": r"columbia college|cc", "GS": r"(?:school of )?general studies|gs",
    "SEAS": r"columbia engineering|school of engineering(?: and applied science)?|seas|engineering (?:students?|undergrads?|undergraduates?)",
    "other": r"barnard|sipa|teachers college|business school|mailman|school of professional studies|postbac premed",
}
TOPICS = {
    "cross-registration": r"\bcross[- ]?regist\w*\b|\b(?:take|enroll|register)\b.{0,55}\b(?:another school|other schools?|business school|teachers college|outside my school)\b",
    "pass-fail": r"\b(?:pass\s*(?:/|and|or|-)?\s*(?:d\s*/\s*)?fail|p\s*/\s*d\s*/\s*f|p\s*/\s*f|uncover (?:my |a |the )?(?:pass|grade))\b",
    "double-count": r"\bdouble[- ]?count\w*\b|\b(?:counts?|fulfil\w*|satisf\w*)\b.{0,65}\b(?:both|two requirements|two majors)\b|\bboth\b.{0,60}\b(?:core|major|minor)\b",
    "core-registration": r"\bcore\b.{0,40}\b(?:petition|wait\s*list)|\b(?:petition|wait\s*list)\b.{0,40}\bcore\b",
    "drop": r"\b(?:drop(?:ping)?|withdraw\w*|add/drop)\b|\b(?:get|receive|show|recorded as)\s+(?:a\s+)?[‘'\"“]?w\b",
}
QUESTION = re.compile(r"^\s*(?:please\s+)?(?:what|when|how|can i|could i|should i|do i|does|is|will|would|if|"
                      r"explain|tell me|show me|look up|search|find|compare|check)\b", re.I)
SCOPE_FOLLOW_UP = re.compile(r"^\s*(?:what about(?: for| at| in)?|and(?: for| at| in)?|for|at|in|i(?:['’]m| am) (?:in|at))\s+", re.I)
DEADLINE = re.compile(r"\b(?:deadline|last (?:day|date)|when|how late|by what date)\b", re.I)
CURRENT_TERM = re.compile(r"\b(?:today|right now|now|this term|this semester)\b", re.I)
PERSONAL_DROP = re.compile(r"\b(?:can i|should i|could i|if i|will i|would i|today|now|tomorrow|transcript|a w)\b", re.I)
ENTIRE_TERM = re.compile(r"\b(?:all (?:my |the )?(?:classes|courses)|entire (?:term|semester|course load)|"
                         r"withdraw\w* from (?:the |this |my )?(?:term|semester|school|columbia)|leave of absence)\b", re.I)
CORE = re.compile(r"\b(?:core|lit\s*hum|literature humanities|contemporary civilization|frontiers of science|"
                  r"art humanities|music humanities|university writing)\b", re.I)
CC_BULLETIN = "https://bulletin.columbia.edu/columbia-college"
GS_BULLETIN = "https://bulletin.columbia.edu/general-studies"
SEAS_STANDARDS = "https://bulletin.columbia.edu/columbia-engineering/university-school-policies-procedures-regulations/academic-procedures-standards/"
REGISTRAR_DROP = "https://registrar.columbia.edu/content/add-or-drop-class"
REGISTRAR_CROSS = "https://registrar.columbia.edu/content/cross-registration"
GS_CALENDAR = "https://www.gs.columbia.edu/content/academic-calendar"


class PolicyQuery(StrictModel):
    topic: Topic
    schools: tuple[School, ...] = ()
    term: str | None = None
    deadline: bool = False
    personal_drop: bool = False
    entire_term: bool = False
    core: bool = False
    host: Literal["business", "teachers"] | None = None
    program_overlap: bool = False


@dataclass(frozen=True)
class Passage:
    id: str
    topic: Topic
    title: str
    url: str
    summary: str
    school: School | None = None
    term: str | None = None
    section: str = "general"

    def citation(self):
        return Citation(id=self.id, kind="policy", title=self.title, url=self.url)


# Reviewed against public sources on December 6, 2026. Each summary represents
# one section of a source. Exact dates have separate, explicit term scope.
PASSAGES = (
    Passage("policy-registrar-add-drop", "drop", "Registrar · Add or drop a class", REGISTRAR_DROP,
            "Use Vergil for official registration changes during Change of Program. Later adjustments depend on the school and course session. Emailing the instructor or stopping attendance does not drop a course."),
    Passage("policy-cc-course-withdrawal", "drop", "Columbia College · Individual course withdrawal", f"{CC_BULLETIN}/registration/",
            "An individual course withdrawal approved after the drop deadline and by the withdrawal deadline appears as a W. The course earns neither a letter grade nor credit. Speak with your advising dean before withdrawing.", "CC"),
    Passage("policy-cc-core-drop", "drop", "Columbia College · Core drop deadline", f"{CC_BULLETIN}/academic-calendar/",
            "The College calendar lists a separate earlier deadline for dropping Core classes at the end of Change of Program.", "CC", section="core"),
    Passage("policy-gs-course-withdrawal", "drop", "General Studies · Late drop and withdrawal", f"{GS_BULLETIN}/academic-policies/dropping-courses/",
            "A GS late drop completed by the late drop deadline stays off the transcript. An approved withdrawal after that deadline and by the final withdrawal deadline appears as a permanent, GPA-neutral W. Contact your GS adviser about approvals.", "GS"),
    Passage("policy-gs-core-drop", "drop", "General Studies · Core drop deadline", f"{GS_BULLETIN}/the-core/core-registration-and-petitions/",
            "GS lists the Friday of the second week of classes as the deadline to drop a Core course. Use the GS academic calendar to verify the date for your term.", "GS", section="core"),
    Passage("policy-seas-course-withdrawal", "drop", "Columbia Engineering · Changes in registration", SEAS_STANDARDS,
            "Undergraduates need their CSA advising dean’s approval after Change of Program and department approval for a major course. An approved individual withdrawal after the drop deadline carries a W. Dropping after the deadline requires a petition to the Committee on Academic Standing.", "SEAS"),
    Passage("policy-seas-core-drop", "drop", "Columbia Engineering · Core drop deadline", SEAS_STANDARDS,
            "Engineering lists the end of Change of Program as the Core course drop deadline.", "SEAS", section="core"),
    Passage("policy-gs-term-withdrawal", "drop", "General Studies · Withdrawal from a term", f"{GS_BULLETIN}/academic-policies/leaves-absence-withdrawals/",
            "Leaving an entire term is a semester withdrawal with its own rules and approvals. Start with your GS adviser to confirm how timing affects your transcript and enrollment.", "GS", section="entire-term"),
    Passage("policy-cc-term-withdrawal", "drop", "Columbia College · Leaves and term withdrawal", f"{CC_BULLETIN}/regulations/",
            "Leaving an entire semester is handled through the College’s leave or withdrawal procedures. Consult your advising dean about the appropriate process and transcript consequences.", "CC", section="entire-term"),
    Passage("policy-seas-term-withdrawal", "drop", "Columbia Engineering · Withdrawal", "https://bulletin.columbia.edu/columbia-engineering/university-school-policies-procedures-regulations/enrollment-adjustments/",
            "Engineering handles withdrawal from the program separately from dropping one class. Consult your adviser before withdrawing. The Bulletin distinguishes semester coursework removed before the drop deadline from W grades after it.", "SEAS", section="entire-term"),
    Passage("policy-cc-pass-fail", "pass-fail", "Columbia College · Pass/D/Fail", f"{CC_BULLETIN}/regulations/",
            "Columbia College generally allows Pass/D/Fail for electives. Courses used for the Core are ineligible, and most major, minor and special-program requirements must use a letter grade. Check the department for any introductory-course exception.", "CC"),
    Passage("policy-gs-pass-fail", "pass-fail", "General Studies · Pass/D/Fail", f"{GS_BULLETIN}/academic-policies/grades/",
            "GS undergraduates generally may elect Pass/D/Fail for one course per term. The GS Bulletin lists separate applicability rules for requirements, host schools, Postbac Premed, and exceptional terms. Confirm how the course would be applied with your GS adviser.", "GS"),
    Passage("policy-seas-pass-fail", "pass-fail", "Columbia Engineering · Pass/Fail degree credit", SEAS_STANDARDS,
            "A grade of P generally earns no credit toward the Engineering degree. The Bulletin lists exceptions for Physical Education and up to two eligible nontechnical electives at the 3000 level or higher.", "SEAS"),
    Passage("policy-cc-core-overlap", "double-count", "Columbia College · Double-counting with the Core", f"{CC_BULLETIN}/requirements-degree-bachelor-arts/",
            "An eligible Global Core, Science or Language distribution course can also count toward a major or minor. The shared Core courses, including Literature Humanities and Frontiers of Science, are excluded from that overlap.", "CC"),
    Passage("policy-cc-program-overlap", "double-count", "Columbia College · Overlap between programs of study", f"{CC_BULLETIN}/requirements-degree-bachelor-arts/",
            "The College has separate rules for overlapping coursework between declared programs, including specified foundational courses and up to two additional courses approved for both programs.", "CC", section="programs"),
    Passage("policy-registrar-cross-registration", "cross-registration", "Registrar · Cross-registration and approvals", REGISTRAR_CROSS,
            "Host-school registration deadlines and policies apply to cross-registration. Check the offering school’s rules and submit the applicable request for approval. Eligibility can depend on the host, your home school and the class."),
    Passage("policy-business-cross-registration", "cross-registration", "Columbia Business School · Enrollment and waitlists",
            "https://students.business.columbia.edu/records-registration/faculty-resources/enrollment-waitlists",
            "Columbia Business School controls which sections are available to cross-registrants and publishes eligibility and enrollment instructions. Check the section and your registration access before relying on it.", section="business"),
    Passage("policy-tc-cross-registration", "cross-registration", "Registrar · Columbia students taking Teachers College courses", REGISTRAR_CROSS,
            "For Teachers College classes, obtain written instructor approval, follow your home school’s approval process, and attach the required approval in the Vergil request. Use Teachers College’s academic calendar for its deadlines.", section="teachers"),
    Passage("policy-gs-core-petition", "core-registration", "General Studies · Core petitions", f"{GS_BULLETIN}/the-core/core-registration-and-petitions/",
            "GS publishes a petition process for students unable to get a section of Art Humanities, Contemporary Civilization, Frontiers of Science, Literature Humanities or Music Humanities. Check the published petition window for the term.", "GS"),
    Passage("policy-cc-spring-27-dates-drop", "drop", "Columbia College · Spring 2027 drop and withdrawal dates", f"{CC_BULLETIN}/academic-calendar/",
            "For Spring 2027, the Columbia College calendar lists February 23, 2027 as the course drop deadline and April 26, 2027 as the last day to withdraw from an individual course with a W.", "CC", "2027-spring", "deadline"),
    Passage("policy-cc-spring-27-dates-core", "drop", "Columbia College · Spring 2027 Core drop date", f"{CC_BULLETIN}/academic-calendar/",
            "For Spring 2027, the Columbia College calendar lists January 29, 2027 as the last day to drop a Core course.", "CC", "2027-spring", "core-deadline"),
    Passage("policy-cc-spring-27-dates-pass-fail", "pass-fail", "Columbia College · Spring 2027 Pass/D/Fail deadline", f"{CC_BULLETIN}/academic-calendar/",
            "The Columbia College calendar lists May 3, 2027 as the last day to change the grading option for an eligible Spring 2027 course.", "CC", "2027-spring", "deadline"),
    Passage("policy-gs-fall-26-dates-drop", "drop", "General Studies · Fall 2026 drop and withdrawal dates", GS_CALENDAR,
            "For Fall 2026, the GS calendar lists October 13, 2026 as the course drop deadline and December 7, 2026 as the last day to withdraw from an individual course with a W.", "GS", "2026-fall", "deadline"),
    Passage("policy-gs-spring-27-core-petition-window", "core-registration", "General Studies · Spring 2027 Core petition window", f"{GS_BULLETIN}/the-core/core-registration-and-petitions/",
            "The published GS Core petition window for Spring 2027 runs January 19 to January 21, 2027.", "GS", "2027-spring", "deadline"),
)


def schools_in(text):
    if text.strip().casefold() == "engineering":
        return ("SEAS",)
    return tuple(school for school, pattern in SCHOOL_NAMES.items() if re.search(rf"\b(?:{pattern})\b", text, re.I))


def policy_query(question, previous=None, *, today=None):
    found = next((topic for topic, pattern in TOPICS.items() if re.search(pattern, question, re.I)), None)
    schools, term = schools_in(question), requested_term(question)
    academic_drop = found == "drop" and not re.search(r"\b(?:deadline|policy|withdraw\w*|transcript|when|"
                                                        r"how (?:do|can|should) i|if i|should i|can i|a w)\b", question, re.I)
    if found and not academic_drop and (QUESTION.search(question) or not re.search(r"\b(?:drop|withdraw)\w*\b", question, re.I)):
        if not term and found == "drop" and CURRENT_TERM.search(question):
            local = today or datetime.now(ZoneInfo("America/New_York")).date()
            season = "spring" if local.month < 6 else "summer" if local.month < 9 else "fall"
            term = f"{local.year}-{season}"
        return PolicyQuery(topic=found, schools=schools, term=term, deadline=bool(DEADLINE.search(question)),
                           personal_drop=bool(PERSONAL_DROP.search(question)), entire_term=bool(ENTIRE_TERM.search(question)),
                           core=bool(CORE.search(question)),
                           host=("business" if re.search(r"\b(?:business school|cbs)\b", question, re.I) else
                                 "teachers" if re.search(r"\bteachers college\b", question, re.I) else None),
                           program_overlap=bool(re.search(r"\b(?:two|both|second|double) (?:majors|minors|programs)\b", question, re.I)))
    if previous and re.fullmatch(r"\s*(?:and )?(?:what(?:['’]s| is) the deadline|what if (?:it is|it['’]s) a core course)[?.!\s]*", question, re.I):
        return previous.model_copy(update={"deadline": previous.deadline or bool(DEADLINE.search(question)),
                                           "core": previous.core or bool(CORE.search(question))})
    if previous:
        # A follow-up must consist of a recognized scope, with an optional short lead-in.
        scope = SCOPE_FOLLOW_UP.sub("", question, count=1)
        scope = scope.strip(" ?.!\n")
        school_only = scope.casefold() == "engineering" or any(re.fullmatch(pattern, scope, re.I) for pattern in SCHOOL_NAMES.values())
        term_only = term and re.fullmatch(r"(?:spring|summer|fall)\s+20\d{2}|20\d{2}[- ](?:spring|summer|fall)", scope, re.I)
        if school_only or term_only:
            return previous.model_copy(update={"schools": schools_in(scope) or previous.schools, "term": term or previous.term})
    return None


def retrieve(query):
    if query.topic == "cross-registration":
        return [p for p in PASSAGES if p.topic == query.topic and p.section in {"general", query.host}]
    if query.topic == "drop" and query.entire_term:
        return [p for p in PASSAGES if p.section == "entire-term" and p.school in query.schools]
    section = "programs" if query.topic == "double-count" and not query.core and query.program_overlap else "general"
    sections = {section, "core"} if query.core and query.topic == "drop" else {section}
    if query.term and (query.deadline or (query.topic == "drop" and query.personal_drop)):
        sections.add("core-deadline" if query.topic == "drop" and query.core else "deadline")
    relevant = [p for p in PASSAGES if p.topic == query.topic and p.section in sections
                and (p.school is None or p.school in query.schools) and (p.term is None or p.term == query.term)]
    return sorted(relevant, key=lambda p: (p.school is None, p.term is None, p.section != "core"))


def policy_response(query):
    with span("skill", "Retrieve cited Columbia policy passages", topic=query.topic, schools=list(query.schools), term=query.term) as details:
        scoped = query.topic != "cross-registration"
        # Bulletin summaries describe the reviewed academic year. Archived, summer,
        # and later cohorts may have different rules.
        other_term = query.term and query.term not in {"2026-fall", "2027-spring"}
        passages = retrieve(query) if not other_term else []
        parts = [p.summary for p in passages]
        sources = {}
        for passage in passages:
            sources.setdefault(passage.url, passage.citation())
        details["matched_passages"] = [p.id for p in passages]

        if other_term:
            parts.append("I don’t have a verified policy for that term in the current index. Check the applicable school bulletin and term calendar.")
        elif query.topic == "drop" and query.entire_term and not passages:
            parts.append("Withdrawing from an entire term has separate procedures. Contact your advising office to confirm the steps for your school.")
        elif scoped and not query.schools:
            parts.append("Which school are you in? I have policies for Columbia College, Columbia Engineering, and General Studies.")
        elif scoped and ("other" in query.schools or not any(p.school for p in passages)):
            parts.append("I couldn’t verify a school-specific rule for that situation. Check the bulletin for your school or ask your academic adviser.")

        if ((query.topic == "drop" and (query.deadline or query.personal_drop))
                or (query.topic == "pass-fail" and query.deadline)):
            sources[CALENDAR_URL] = Citation(id="policy-term-calendar", kind="policy", title="Registrar · Academic calendar", url=CALENDAR_URL)
            if passages and not query.entire_term:
                if query.deadline and query.schools and any(p.school for p in passages) and not any(p.term for p in passages):
                    parts.append("The index doesn’t have an exact deadline for that school and term.")
                parts.append("Check Vergil for the deadline that applies to your term and course session. "
                             "The published calendar alone does not establish the status of your course.")
        elif query.topic == "cross-registration" and query.deadline and passages:
            parts.append("Use the host school’s calendar and the section’s registration instructions for the exact deadline.")
        details["citation_ids"] = [source.id for source in sources.values()]
        return Message(message="\n\n".join(parts), citations=list(sources.values()))
