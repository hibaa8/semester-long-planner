import re
from collections import Counter
from functools import lru_cache
from unicodedata import combining, normalize

from .major_registry import MAJORS, resolve_major


def normalized_name(text):
    parts = text.split(",", 1)
    if len(parts) == 2:
        text = f"{parts[1]} {parts[0]}"
    return " ".join(re.findall(r"[^\W\d_]+", text.casefold()))


def same_instructor(listed, wanted):
    if not listed or not wanted:
        return False
    a, b = normalized_name(listed).split(), normalized_name(wanted).split()
    if min(len(a), len(b)) < 2 or a[0] != b[0] or a[-1] != b[-1]:
        return False
    middle_a, middle_b = a[1:-1], b[1:-1]
    return not middle_a or not middle_b or (
        len(middle_a) == len(middle_b) and all(
            x == y or (min(len(x), len(y)) == 1 and x[0] == y[0])
            for x, y in zip(middle_a, middle_b)
        )
    )


def phrase(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


INTERESTS = (
    ("ai", "artificial intelligence"),
    ("ml", "machine learning"),
    ("cognition", "cognitive psychology", "cognitive science", "cognitive processes", "cognitive development"),
    ("neuroscience", "neurobiology", "psychobiology", "neural systems", "nervous system"),
    ("developmental psychology", "child development", "cognitive development", "childhood development"),
    ("research methods", "research design", "research methodology", "empirical methods", "applied statistics"),
    ("comparative politics", "comparative government", "comparative political economy", "political systems"),
    ("international politics", "international relations"),
    ("interface design", "interaction design", "user interface design", "human computer interaction", "hci"),
    ("mental health", "psychopathology", "clinical psychology", "psychiatry", "psychological disorders"),
    ("public health", "population health", "global health", "community health", "epidemiology"),
    ("health policy", "health systems", "health equity", "health care policy", "healthcare policy"),
    ("environmental justice", "climate justice", "environmental inequality"),
    ("climate policy", "climate governance", "climate change policy", "environmental policy"),
    ("urban planning", "city planning", "urban design", "urban policy"),
    ("robotics", "robot", "robots", "robotic systems", "autonomous systems"),
    ("computer security", "cybersecurity", "cyber security", "information security", "network security", "applied cryptography"),
    ("public policy", "policy analysis", "policy evaluation", "policy design"),
    ("biomaterials", "biological materials", "biomedical materials"),
    ("natural language processing", "nlp", "computational linguistics", "language technologies"),
    ("migration", "migrations", "immigration", "emigration", "diaspora", "diasporas", "refugees"),
    ("energy systems", "energy infrastructure", "energy conversion", "energy resources"),
)

RELATED_TOPICS = {
    "robotics": ("computer vision", "industrial automation", "motion planning", "sensor fusion", "robot control"),
    "linguistics": ("syntax", "phonetics", "phonology", "morphology", "sociolinguistics", "language acquisition"),
    "natural language processing": ("speech recognition", "machine translation", "language modeling", "language models"),
    "cognition": ("psycholinguistics", "language acquisition", "cognitive neuroscience"),
    "urban planning": ("urban infrastructure", "land use", "housing policy", "transportation planning"),
    "public health": ("health policy", "health systems", "health equity"),
    "health policy": ("public health", "global health", "population health"),
    "biomaterials": ("tissue engineering", "biocompatibility", "regenerative medicine"),
}
SUBJECT_TOPICS = {"LING": {"linguistics"}, "COGS": {"cognition"}, "PUBH": {"public health"},
                  "URBS": {"urban studies"}, "HRTS": {"human rights"}}

COMMON_WORDS = frozenset("the and for with this that will from are not their all which into how have has may "
                        "course courses students study studies topics introduction through including class "
                        "such also other work based about using use than over these each different both its "
                        "was been they them can what when where course lectures semester major department".split())
INTEREST_TERMS = tuple(dict.fromkeys(term for group in (*INTERESTS, *RELATED_TOPICS.values()) for term in group))


def catalog_search_terms(description):
    """Retain compact search terms from the catalog, without copying its descriptions into the index."""
    text = f" {phrase(description)} "
    phrases = [term for term in INTEREST_TERMS if f" {term} " in text]
    counts = Counter(word for word in text.split() if len(word) >= 3 and word.isalpha() and word not in COMMON_WORDS)
    return sorted(set(phrases) | {word for word, _ in counts.most_common(65)})


INTEREST_PREFIX = re.compile(
    r"^(?:(?:i(?: am| m)? (?:interested in|want to (?:learn|study|explore)|would like to (?:learn|study|explore))(?: about)?"
    r"|(?:learning|learn) about|(?:study|studying|explore|exploring)|interested in) )+"
)


@lru_cache(maxsize=4096)
def interest_phrase(text):
    return phrase("".join(char for char in normalize("NFKD", text) if not combining(char)))


@lru_cache(maxsize=8192)
def topic_words(text):
    """Use meaningful catalog words and recognize ordinary singular/plural variants."""
    words = set()
    for word in interest_phrase(text).split():
        if word in COMMON_WORDS or len(word) < 3 or not word.isalpha():
            continue
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 4 and word.endswith(("ches", "shes", "xes", "zes", "sses")):
            word = word[:-2]
        elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is", "ics")):
            word = word[:-1]
        words.add(word)
    return frozenset(words)


@lru_cache(maxsize=4096)
def interest_strength(title, description, topics, interest, catalog_terms=()):
    wanted = INTEREST_PREFIX.sub("", interest_phrase(interest))
    if not wanted:
        return 0
    aliases = next((group for group in INTERESTS if wanted in group), (wanted,))
    primary = tuple(interest_phrase(text) for text in (title, *topics))
    body = interest_phrase(description)
    terms = tuple(interest_phrase(term) for term in catalog_terms)
    related = RELATED_TOPICS.get(aliases[0], ())
    phrases = (*aliases, *related)
    if any(f" {item} " in f" {text} " for item in phrases for text in primary):
        return 2
    if any(f" {item} " in f" {body} " or item in terms for item in phrases):
        return 1
    # Custom interests need evidence for every meaningful word. A shared
    # word such as "data" alone is insufficient for a compound interest.
    words = topic_words(wanted)
    if not words:
        return 0
    if any(words <= topic_words(text) for text in primary):
        return 2
    if any(words <= topic_words(clause) for clause in re.split(r"[.!?;]", description)):
        return 1
    return int(words <= topic_words(" ".join(terms)))


DIRECT_INTEREST_MATCH = 3


@lru_cache(maxsize=1024)
def interest_program(interest):
    """Resolve a broad discipline through the same published program names as profiles."""
    wanted = INTEREST_PREFIX.sub("", interest_phrase(interest))
    for school in ("CC", "GS", "SEAS"):
        if code := resolve_major(school, wanted):
            return MAJORS[code]
    return None


def matches_interest(section, interest):
    program = interest_program(interest)
    if program and section.course_id.split()[0] in program.subjects:
        return DIRECT_INTEREST_MATCH
    strength = interest_strength(section.title, section.description, tuple(section.topics), interest, tuple(section.catalog_terms))
    if program and strength < 2:
        # A passing catalog mention is insufficient for a named discipline.
        return 0
    return strength or int(subject_matches_interest(section, interest))


def subject_matches_interest(section, interest):
    wanted = INTEREST_PREFIX.sub("", interest_phrase(interest))
    family = next((group[0] for group in INTERESTS if wanted in group), wanted)
    subject = section.course_id.split()[0]
    program = interest_program(interest)
    return (program is not None and subject in program.subjects) or family in SUBJECT_TOPICS.get(subject, ())


def interest_evidence(section, interest):
    strength = matches_interest(section, interest)
    if strength == DIRECT_INTEREST_MATCH:
        return "subject area"
    if strength == 2:
        return "course title"
    if strength == 1:
        return "subject area" if subject_matches_interest(section, interest) else "catalog topics"
    return None


TEACHING_STYLES = (
    ("discussion based", "discussion driven", "class discussions", "student led discussion"),
    ("hands on", "project based", "practical projects", "hands on projects"),
    ("clear explanations", "explains clearly", "explained clearly", "clear lectures"),
    ("lecture based", "lecture focused", "mostly lectures"),
    ("structured", "well organized", "clearly structured", "structured lectures"),
)


def supports_style(summary, style):
    wanted = phrase(style)
    if not wanted:
        return False
    aliases = next((group for group in TEACHING_STYLES if wanted in group), (wanted,))
    for clause in re.split(r"[.!?;]|\b(?:but|however)\b", summary.casefold()):
        text = f" {phrase(clause)} "
        if re.search(r"\b(?:no|not|never|rarely|hardly|without|lack|lacks|lacked|isn t|wasn t|weren t|don t|doesn t|didn t)\b", text):
            continue
        if any(f" {alias} " in text for alias in aliases):
            return True
    return False


def review_supports_style(review, style):
    return any(supports_style(value, style) for value in [*review.teaching_styles, review.summary])
