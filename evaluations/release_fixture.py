"""Generate a synthetic Spring 2027 snapshot for the localhost release evaluation."""

from datetime import timedelta

from planner.fixture import demo_snapshot


def make_snapshot():
    snapshot = demo_snapshot()
    codes = {
        "DEMO-CS1": ("COMS W3134", "Data Structures"),
        "DEMO-CS2": ("COMS W3203", "Discrete Mathematics"),
        "DEMO-CS3": ("COMS W3157", "Advanced Programming"),
        "DEMO-CS4": ("COMS W4170", "User Interface Design"),
        "DEMO-CS5": ("COMS W1004", "Programming in Java"),
        "DEMO-MATH": ("MATH UN2015", "Linear Algebra and Probability"),
    }
    for section in snapshot.sections:
        section.course_id, section.title = codes[section.course_id]
        section.instructor = "Sample Instructor"
        if section.course_id == "COMS W3157":
            section.prerequisites = [["COMS W3134"]]
    base = snapshot.sections[-1]
    for index, (code, title) in enumerate((("HUMA UN1121", "Art Humanities"), ("ECON UN1105", "Principles of Economics")), 1):
        meeting = base.meetings[0]
        snapshot.sections.append(base.model_copy(update={
            "id": f"RELEASE-{index}", "course_id": code, "title": title,
            "meetings": [meeting.model_copy(update={"start": meeting.start + timedelta(days=index),
                                                    "end": meeting.end + timedelta(days=index)})],
        }))
    rule = snapshot.requirements[0]
    rule.courses = [codes[code][0] for code in rule.courses]
    return snapshot


if __name__ == "__main__":
    print(make_snapshot().model_dump_json())
