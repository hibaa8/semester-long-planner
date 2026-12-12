"""Published Columbia course-load guidance used for planning and evaluation."""

from .major_registry import APPLIED_MATH_MS

ENGINEERING_MASTERS_POLICY = "https://www.engineering.columbia.edu/academics/academic-resources/academic-policies"

ENGINEERING_HANDBOOK = (
    "https://www.engineering.columbia.edu/sites/default/files/2026-08/"
    "Columbia%20Engineering%20Handbook%202026%20-%202027.pdf#page=13"
)
COLLEGE_REGULATIONS = "https://bulletin.columbia.edu/columbia-college/regulations/"
GS_ENROLLMENT = "https://bulletin.columbia.edu/general-studies/academic-policies/enrollment-and-courseload/"


def load_guidance(major):
    if major == APPLIED_MATH_MS:
        return {
            "school": "Columbia Engineering",
            "average_credits": None,
            "targets": (),
            "regular_max": 15,
            "source": ENGINEERING_MASTERS_POLICY,
            "description": (
                "Full-time Engineering master’s study typically takes 12–15 credits in a regular term. "
                "The Applied Mathematics MS includes five core courses, five electives, and the separate "
                "zero-credit APMA E6100 seminar."
            ),
        }
    if major.startswith("SEAS-"):
        return {
            "school": "Columbia Engineering",
            "average_credits": 16,
            "targets": (5, 6),
            "regular_max": 21,
            "source": ENGINEERING_HANDBOOK,
            "description": (
                "Columbia Engineering targets an average of 16 credits per term to graduate in eight terms. "
                "The planner recommends at least five courses. More than 21 credits requires approval."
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
    if major.startswith("GS-"):
        return {
            "school": "School of General Studies",
            "average_credits": None,
            "targets": (),
            "regular_max": 18,
            "source": GS_ENROLLMENT,
            "description": (
                "General Studies allows full- or part-time study. Full-time enrollment begins at 12 credits "
                "in fall and spring. More than 18 credits requires approval."
            ),
        }
    return None


def recommendation_counts(profile):
    """Preferred course counts in search order, separate from enrollment credit limits."""
    engineering = profile.major.startswith("SEAS-")
    college = profile.major.startswith("CC-")
    if profile.course_count is not None:
        return (profile.course_count,)
    if profile.major == APPLIED_MATH_MS:
        # The course catalog includes electives with different credit values.
        count = max(1, int((profile.min_credits + 2) // 3))
        preferred = max(count, 5) if profile.preferred_workload == "challenging" and profile.max_credits >= 15 else count
        return tuple(dict.fromkeys((preferred, count, count + 1)))
    if profile.preferred_workload == "challenging":
        return (6,)
    if engineering:
        return (5,)
    if not college and profile.max_credits < 12:
        return ()
    return (4, 5) if profile.preferred_workload == "light" else (5, 4)


def minimum_recommended_courses(major):
    if major == APPLIED_MATH_MS:
        return None
    return 5 if major.startswith("SEAS-") else 4 if major.startswith("CC-") else None


def count_courses(sections):
    return len({section.course_id for section in sections if section.credits > 0})
