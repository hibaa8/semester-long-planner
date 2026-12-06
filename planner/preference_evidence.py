import re
from collections import Counter
from functools import lru_cache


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
    ("design", "interaction design", "user interface design", "human computer interaction"),
    ("mental health", "psychopathology", "clinical psychology", "psychiatry", "psychological disorders"),
    ("public health", "population health", "health policy", "epidemiology"),
    ("environmental justice", "climate justice", "environmental inequality"),
    ("climate policy", "climate governance", "climate change policy", "environmental policy"),
    ("urban planning", "city planning", "urban design", "urban policy"),
    ("robotics", "robot", "robots", "robotic systems", "autonomous systems"),
    ("computer security", "cybersecurity", "cyber security", "information security", "network security"),
    ("public policy", "policy analysis", "policy evaluation", "policy design"),
    ("biomaterials", "biological materials", "biomedical materials"),
)

COMMON_WORDS = frozenset("the and for with this that will from are not their all which into how have has may "
                        "course courses students study studies topics introduction through including class "
                        "such also other work based about using use than over these each different both its "
                        "was been they them can what when where course lectures semester major department".split())
INTEREST_TERMS = tuple(dict.fromkeys(term for group in INTERESTS for term in group))


def catalog_search_terms(description):
    """Retain compact search terms from the catalog, without copying its descriptions into the index."""
    text = f" {phrase(description)} "
    phrases = [term for term in INTEREST_TERMS if f" {term} " in text]
    counts = Counter(word for word in text.split() if len(word) >= 3 and word.isalpha() and word not in COMMON_WORDS)
    return sorted(set(phrases) | {word for word, _ in counts.most_common(65)})


@lru_cache(maxsize=4096)
def interest_strength(title, description, topics, interest, catalog_terms=()):
    wanted = phrase(interest)
    if not wanted:
        return 0
    aliases = next((group for group in INTERESTS if wanted in group), (wanted,))
    primary = f" {phrase(title)} "
    if any(f" {alias} " in primary or alias in topics for alias in aliases):
        return 2
    body = f" {phrase(description)} "
    if any(f" {alias} " in body or alias in catalog_terms for alias in aliases):
        return 1
    # For interests without a predefined synonym, match both meaningful words
    # in the catalog. Require more than a lone generic token.
    words = set(wanted.split()) - COMMON_WORDS
    return int(len(words) >= 2 and words <= set(catalog_terms))


def matches_interest(section, interest):
    return interest_strength(section.title, section.description, tuple(section.topics), interest, tuple(section.catalog_terms))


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
