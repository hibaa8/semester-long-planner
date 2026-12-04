"""Brief, evidence-bounded summaries of matched student reviews."""

import re


GOOD = {
    "highly recommended": r"\b(?:cannot recommend enough|highly recommend)\b",
    "approachable": r"\bapproachable\b",
    "kind and supportive": r"\b(?:kind|supportive|caring|patient)\b",
    "helpful": r"\bhelpful\b",
    "clear explanations": r"\b(?:clear|explains? well)\b",
    "engaging teaching": r"\b(?:engaging|interesting lectures?)\b",
    "organized classes": r"\b(?:organized|well structured)\b",
}
BAD = {
    "dry classes": r"\b(?:dry|boring)\b",
    "unclear explanations": r"\b(?:unclear|confusing|hard to follow)\b",
    "disorganized classes": r"\b(?:disorganized|poorly organized)\b",
    "limited support": r"\b(?:unhelpful|unresponsive|inaccessible)\b",
    "strong dissatisfaction": r"\b(?:worst|cannot recommend(?! enough)|would not recommend)\b",
}
STYLE_GOOD = {"clear explanations", "engaging teaching", "organized classes"}
STYLE_BAD = {"dry classes", "unclear explanations", "disorganized classes"}


def _traits(text, patterns):
    return [label for label, pattern in patterns.items() if re.search(pattern, text, re.I)]


def summarize_reviews(reviews):
    """Describe only signals present in these course-and-instructor matched reviews."""
    if not reviews:
        return "No matched student reviews are available for this course and instructor."
    favorable = critical = 0
    good, bad = set(), set()
    heavy = manageable = 0
    assignments = exams = False
    for review in reviews:
        text = " ".join(filter(None, (review.summary, review.workload)))
        positive = _traits(text, GOOD)
        negative = _traits(text, BAD)
        good.update(positive)
        bad.update(negative)
        good.update(review.teaching_styles)
        if review.fit is not None:
            favorable += review.fit >= .7
            critical += review.fit <= .4
        elif positive and not negative:
            favorable += 1
        elif negative and not positive:
            critical += 1
        if review.heavy is True or re.search(r"\b(?:heavy workload|time.consuming|lots? of work)\b", text, re.I):
            heavy += 1
        elif review.heavy is False or re.search(r"\b(?:manageable|light workload|not too much work)\b", text, re.I):
            manageable += 1
        assignments |= bool(re.search(r"\b(?:assignments?|problem sets?|projects?)\b", text, re.I))
        exams |= bool(re.search(r"\b(?:exams?|midterms?|finals?)\b", text, re.I))
    count = len(reviews)
    if favorable and critical:
        tone = "mixed, leaning positive" if favorable > critical else "mixed, leaning negative" if critical > favorable else "mixed"
    elif favorable:
        tone = "positive" if favorable == count else "generally positive among the rated reviews"
    elif critical:
        tone = "negative" if critical == count else "generally negative among the rated reviews"
    else:
        tone = "unclear from the available evidence"
    lines = [f"Across {count} matched {'review' if count == 1 else 'reviews'}, the tone is {tone}."]
    if good - STYLE_GOOD:
        lines.append("Positive points: " + ", ".join(sorted(good - STYLE_GOOD)) + ".")
    if bad - STYLE_BAD:
        lines.append("Concerns: " + ", ".join(sorted(bad - STYLE_BAD)) + ".")
    style = sorted((good & STYLE_GOOD) | (bad & STYLE_BAD) | set(
        style for review in reviews for style in review.teaching_styles
    ))
    lines.append("Teaching style: " + (
        "reviewers mention " + ", ".join(style) + "." if style else
        "the reviews give too little detail to characterize it."
    ))
    if heavy and manageable:
        load = "Workload reports differ: some found it heavy and others manageable"
    elif heavy:
        load = "Reviewers describe the workload as heavy"
    elif manageable:
        load = "Reviewers describe the workload as manageable"
    else:
        load = "The reviews do not establish a clear workload level"
    coursework = " and ".join(item for item, found in (("assignments", assignments), ("exams", exams)) if found)
    lines.append(load + (f"; they mention {coursework}" if coursework else "") + ".")
    return " ".join(lines)
