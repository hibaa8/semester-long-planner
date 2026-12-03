"""Published undergraduate load guidance used for planning and evaluation."""

ENGINEERING_HANDBOOK = (
    "https://www.engineering.columbia.edu/sites/default/files/2026-08/"
    "Columbia%20Engineering%20Handbook%202026%20-%202027.pdf#page=13"
)
COLLEGE_REGULATIONS = "https://bulletin.columbia.edu/columbia-college/regulations/"


def load_guidance(major):
    if major.startswith("SEAS-"):
        return {
            "school": "Columbia Engineering",
            "average_credits": 16,
            "targets": (5, 6),
            "regular_max": 21,
            "source": ENGINEERING_HANDBOOK,
            "description": (
                "Columbia Engineering targets an average of 16 credits per term to graduate in eight terms. "
                "The planner aims for about five courses. More than 21 credits requires approval."
            ),
        }
    if major.startswith("CC-"):
        return {
            "school": "Columbia College",
            "average_credits": 15.5,
            "targets": (4, 5),
            "regular_max": 18,
            "source": COLLEGE_REGULATIONS,
            "description": (
                "Columbia College targets an average of 15.5 credits, normally four or five academic courses. "
                "The standard full-time range is 12–18 credits."
            ),
        }
    return None


def count_courses(sections):
    return len({section.course_id for section in sections if section.credits > 0})
