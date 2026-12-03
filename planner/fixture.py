from datetime import datetime
from zoneinfo import ZoneInfo

from .schema import Citation, Interval, PolicyRecord, Requirement, Review, Section, TermSnapshot


def demo_snapshot() -> TermSnapshot:
    tz = ZoneInfo("America/New_York")
    seeds = [
        ("DEMO-CS1-A", "DEMO-CS1", "Data Structures", 18, 9, ["systems"]),
        ("DEMO-CS1-B", "DEMO-CS1", "Data Structures", 18, 13, ["systems"]),
        ("DEMO-CS2-A", "DEMO-CS2", "Discrete Mathematics", 18, 10, ["theory"]),
        ("DEMO-CS2-B", "DEMO-CS2", "Discrete Mathematics", 19, 10, ["theory"]),
        ("DEMO-CS3-A", "DEMO-CS3", "Systems Workshop", 18, 9, ["systems"]),
        ("DEMO-CS4-A", "DEMO-CS4", "Human Centered Computing", 19, 11, ["design"]),
        ("DEMO-CS5-A", "DEMO-CS5", "Applied Computing", 20, 13, ["design"]),
        ("DEMO-MATH-A", "DEMO-MATH", "Probability", 20, 11, ["theory"]),
    ]
    sections = [
        Section(id=id_, course_id=course, title=title, credits=3, status="open",
                meetings=[Interval(start=datetime(2027, 1, day, hour, tzinfo=tz),
                                   end=datetime(2027, 1, day, hour + 1, tzinfo=tz))],
                prerequisites=[], topics=topics,
                source=Citation(id=id_, kind="section", title=f"Demo section record for {title}"))
        for id_, course, title, day, hour, topics in seeds
    ]
    return TermSnapshot(
        id="spring-2027-demo-v1", term="2027-spring", major="SEAS-CS-BS",
        as_of=datetime(2026, 12, 2, tzinfo=tz), demo=True, sections=sections,
        requirements=[Requirement(
            source=Citation(id="demo-core", kind="requirement", title="Demo core requirement"),
            courses=["DEMO-CS1", "DEMO-CS2", "DEMO-CS3"], count=2,
        )],
        reviews=[Review(
            source=Citation(id="demo-review-b", kind="review", title="Synthetic review evidence"),
            section_id="DEMO-CS1-B", fit=.8, heavy=True,
            summary="Synthetic evidence for testing the review display.",
        )],
        policies=[PolicyRecord(
            source=Citation(id="demo-policy-program", kind="policy", title="Academic guidance"),
            topics=["advisor", "exception", "waiver", "academic policy"],
            text="Ask your Columbia advisor to confirm exceptions, waivers, and how transfer credit applies.",
        ), PolicyRecord(
            source=Citation(id="columbia-cs-transfer-credit", kind="policy", title="CS transfer credit",
                            url="https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/"),
            topics=["transfer credit", "transfer course"],
            text="The Computer Science BS catalog requires Columbia instructor review for COMS equivalency and a grade of B or higher. Confirm how a particular course applies with your advisor.",
        ), PolicyRecord(
            source=Citation(id="columbia-engineering-enrollment", kind="policy", title="Enrollment adjustments",
                            url="https://bulletin.columbia.edu/columbia-engineering/university-school-policies-procedures-regulations/enrollment-adjustments/"),
            topics=["withdrawal", "withdraw from", "leave of absence"],
            text="Columbia Engineering recommends speaking with your advisor or department before withdrawing. Check the applicable deadlines and policy before deciding.",
        )],
    )
