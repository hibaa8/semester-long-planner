import unittest

from planner.comparison import judge_payload
from planner.fixture import demo_snapshot
from planner.programs import (COLLEGE_PROGRAMS, college_rules, engineering_core_rules, engineering_cs_science_rules,
                              environmental_engineering_rules, gs_core_rules, college_core_rules,
                              mechanical_engineering_rules, needs_college_seminar_permission)
from planner.schema import Candidate, ProfileSettings
from planner.sources import course_code, elective_rules, meetings_for, program_rule
from planner.workflow import PlanningWorkflow, eligible_sections, requirement_assignment


class CollegePrograms(unittest.TestCase):
    def test_college_plan_preserves_due_core_and_finds_a_subject_matched_elective(self):
        snapshot = demo_snapshot()
        offerings = [
            ("POLS UN2000", "American Politics", 4), ("POLS UN2601", "International Politics", 4),
            ("HUMA CC1002", "Literature Humanities II", 4),
            *( (f"AHIS UN{2000 + i}", "Art History", 3) for i in range(14) ),
            ("SOCI UN3900", "Comparative Government", 3),
        ]
        sections = [snapshot.sections[0].model_copy(update={
            "id": code, "course_id": code, "title": title, "credits": credits,
            "meetings": meetings_for([f"{('M', 'T', 'W', 'Th', 'F')[i % 5]} {8 + i // 5}:00am - {8 + i // 5}:50am"], snapshot.term),
        }) for i, (code, title, credits) in enumerate(offerings)]
        snapshot = snapshot.model_copy(update={"major": "CC-POLS-BA", "sections": sections, "demo": False, "reviews": [],
                                               "requirements": [*college_rules("CC-POLS-BA", sections), *college_core_rules()]})
        request = ProfileSettings(school="Columbia College", major="Political Science", term=snapshot.term,
                                  graduation_term="2030-spring", year=1, max_credits=15,
                                  completed_course_codes=["HUMA CC1001"], interests=["comparative politics"]).to_plan_input()
        request.profile.course_count = 4
        workflow = PlanningWorkflow()
        candidate = workflow.run(request, snapshot).recommended.candidate
        self.assertEqual({s.course_id for s in candidate.sections}, {course for course, _, _ in [*offerings[:3], offerings[-1]]})
        self.assertEqual(workflow.validator.errors(candidate, request, snapshot), [])

    def test_political_science_has_current_introductions_and_major_specific_evidence(self):
        profile = ProfileSettings(
            school="Columbia College", major="Political Science", term="2027-spring",
            graduation_term="2029-spring", year=2, max_credits=20,
        ).to_plan_input()
        self.assertEqual(profile.profile.max_credits, 18)
        rules = college_rules(profile.profile.major, [])
        self.assertIn("POLS UN2000", rules[0].courses)
        self.assertNotIn("POLS UN1201", rules[0].courses)
        self.assertEqual(rules[2].count, 2)
        snapshot = demo_snapshot().model_copy(update={"major": profile.profile.major, "requirements": rules})
        candidate = Candidate(id="test", sections=[], credits=0)
        payload = judge_payload([(candidate, []), (candidate, [])], profile, snapshot, [])
        self.assertEqual(payload["common_sources"]["columbia_sequence"], COLLEGE_PROGRAMS["CC-POLS-BA"])
        self.assertIn("end of junior year", payload["recommended_sequence"])

    def test_psychology_statistics_and_missing_provider_course_code(self):
        rules = college_rules("CC-PSYC-BA", [])
        self.assertIn("PSYC UN1660", rules[1].courses)
        self.assertIn("PSYC UN1490", rules[2].courses)
        self.assertIsNone(course_code(None))


    def test_seminar_permission_is_distinct_from_general_open_status(self):
        self.assertTrue(needs_college_seminar_permission("POLS UN3961"))
        self.assertTrue(needs_college_seminar_permission("PSYC UN3620"))
        self.assertTrue(needs_college_seminar_permission("PSYC GU4244"))
        self.assertFalse(needs_college_seminar_permission("PSYC UN2235"))
        self.assertFalse(needs_college_seminar_permission("POLS UN3220"))

    def test_program_resolution_keeps_school_requirements_separate(self):
        profile = ProfileSettings(
            school="General Studies", major="Computer Science", term="2027-spring",
            graduation_term="2029-spring", year=2, max_credits=20,
        ).to_plan_input().profile
        self.assertEqual((profile.major, profile.max_credits), ("GS-CS-BA", 18))
        self.assertIn("ENGL GS1010", {code for rule in gs_core_rules() for code in rule.courses})
        self.assertNotIn("ENGL CC1010", {code for rule in gs_core_rules() for code in rule.courses})
        self.assertTrue(any(rule.courses == ["STAT GU4001"] for rule in environmental_engineering_rules()))

    def test_cs_sophomore_schedule_uses_foundations_before_generic_statistics_electives(self):
        snapshot = demo_snapshot()
        template = snapshot.sections[0]
        courses = ["COMS W3157", "COMS W3203", "MATH UN2015", "COMS W4170", "CSEE W3827",
                   "STAT GU4001", "STAT UN1201", "STAT GU4221", "STAT GU4261", "MATH GU4200"]
        sections = [
            template.model_copy(update={
                "id": code, "course_id": code, "credits": 3, "status": "open",
                "prerequisites": [["COMS W3134"]] if code == "COMS W3157" else [],
                "meetings": meetings_for([f"{('M', 'T', 'W', 'Th', 'F')[i % 5]} "
                                          f"{9 + i // 5}:00am - {9 + i // 5}:50am"], snapshot.term),
            })
            for i, code in enumerate(courses)
        ]
        rules = [
            program_rule("math-2", "Linear Algebra", ["MATH UN2015"]),
            program_rule("math-3", "Probability", ["MATH UN2015", "STAT GU4001", "STAT UN1201"]),
            *(program_rule(f"core-{i}", "Computer Science Core", [code])
              for i, code in enumerate(("COMS W3157", "COMS W3203", "CSEE W3827"), 1)),
            program_rule("foundation-1", "Area Foundation Courses", ["COMS W4170"], 4),
            *elective_rules(sections),
        ]
        snapshot = snapshot.model_copy(update={"sections": sections, "requirements": rules, "reviews": [], "demo": False})
        inputs = ProfileSettings(
            school="SEAS", major="Computer Science", term=snapshot.term, graduation_term="2029-spring", year=2,
            max_credits=18, completed_course_codes=["COMS W3134"],
        ).to_plan_input()
        workflow = PlanningWorkflow()
        result = workflow.run(inputs, snapshot)
        candidate = result.recommended.candidate
        recommended = {section.course_id for section in candidate.sections}
        self.assertTrue({"COMS W3157", "COMS W3203", "MATH UN2015", "COMS W4170"} <= recommended)
        self.assertFalse({"STAT GU4001", "STAT UN1201"} & recommended)
        self.assertEqual(workflow.validator.errors(candidate, inputs, snapshot), [])
        matched = requirement_assignment(rules, {"STAT GU4001"}, ["STAT UN1201"])
        self.assertNotIn("STAT UN1201", matched.values())

    def test_engineering_cs_prioritizes_outstanding_work_for_the_students_year(self):
        snapshot = demo_snapshot()
        # The same fifth time slot can cover Arts Humanities or the junior-year systems course.
        offerings = {
            "COMS W3157": "M", "COMS W3203": "T", "MATH UN2015": "W", "COMS W4170": "Th",
            "HUMA UN1121": "F", "CSEE W3827": "F", "STAT GU4261": "F", "BIOL GU4799": "F",
        }
        sections = [snapshot.sections[0].model_copy(update={
            "id": code, "course_id": code, "credits": 3, "status": "open", "prerequisites": [],
            "meetings": meetings_for([f"{day} 9:00am - 9:50am"], snapshot.term),
        }) for code, day in offerings.items()]
        rules = [
            *(program_rule(f"core-{index}", "Computer Science Core", [code])
              for index, code in enumerate(("COMS W3157", "COMS W3203", "MATH UN2015", "CSEE W3827"), 1)),
            program_rule("foundation-1", "Area Foundation Courses", ["COMS W4170"]),
            *engineering_core_rules("https://bulletin.columbia.edu/columbia-engineering/"),
            *elective_rules(sections),
        ]
        snapshot = snapshot.model_copy(update={"sections": sections, "requirements": rules, "reviews": [], "demo": False})
        for year, course in ((2, "HUMA UN1121"), (3, "CSEE W3827")):
            with self.subTest(year=year):
                profile = ProfileSettings(school="SEAS", major="CS", minor="Statistics", year=year, term=snapshot.term,
                                          graduation_term="2029-spring", max_credits=18)
                workflow = PlanningWorkflow()
                result = workflow.run(profile.to_plan_input(), snapshot)
                candidate = result.recommended.candidate
                self.assertEqual({section.course_id for section in candidate.sections},
                                 {"COMS W3157", "COMS W3203", "MATH UN2015", "COMS W4170", course})
                self.assertEqual(workflow.validator.errors(candidate, profile.to_plan_input(), snapshot), [])

    def test_engineering_cs_chooses_relevant_work_over_general_technical_fillers(self):
        snapshot = demo_snapshot()
        codes = ("COMS W4172", "COMS W4460", "COMS W4232", "COMS W4261", "APMA E2000",
                 "BIOL GU4799", "CIEN E3000", "EEEB UN3310")
        sections = [snapshot.sections[0].model_copy(update={
            "id": code, "course_id": code, "credits": 3, "status": "open", "prerequisites": [],
            "meetings": meetings_for([meeting], snapshot.term),
        }) for code, meeting in zip(codes, (
            "M 1:00pm - 2:00pm", "T 1:00pm - 2:00pm", "W 1:00pm - 2:00pm", "Th 1:00pm - 2:00pm",
            "F 1:00pm - 2:00pm", "W 1:00pm - 2:00pm", "Th 1:00pm - 2:00pm", "F 1:00pm - 2:00pm",
        ))]
        rules = [program_rule("math-1", "Multivariable Calculus", ["APMA E2000"]), *elective_rules(sections)]
        snapshot = snapshot.model_copy(update={"sections": sections, "requirements": rules, "reviews": [], "demo": False})
        profile = ProfileSettings(school="SEAS", major="CS", minor="Biology", year=4, term=snapshot.term,
                                  graduation_term=snapshot.term, max_credits=18).to_plan_input()
        result = PlanningWorkflow().run(profile, snapshot)
        self.assertEqual({section.course_id for section in result.recommended.candidate.sections}, set(codes[:5]))

    def test_engineering_cs_physics_two_follows_the_completed_sequence(self):
        snapshot = demo_snapshot()
        sections = [snapshot.sections[0].model_copy(update={
            "id": code, "course_id": code, "status": "open", "prerequisites": [],
        }) for code in ("PHYS UN1402", "PHYS UN1602", "PHYS UN2802")]
        snapshot = snapshot.model_copy(update={"sections": sections, "requirements": engineering_cs_science_rules()})
        inputs = ProfileSettings(school="SEAS", major="CS", year=1, term=snapshot.term, graduation_term="2030-spring",
                                 max_credits=18, completed_course_codes=["PHYS UN1601"]).to_plan_input()
        self.assertEqual([section.course_id for section in eligible_sections(snapshot.sections, inputs)], ["PHYS UN1602"])
        validator = PlanningWorkflow().validator
        for section in sections:
            candidate = Candidate(id=section.id, sections=[section], credits=section.credits)
            self.assertEqual("PREREQ_UNMET" in validator.errors(candidate, inputs, snapshot),
                             section.course_id != "PHYS UN1602")

    def test_senior_cs_search_covers_remaining_electives_without_clustering(self):
        snapshot = demo_snapshot()
        codes = ("STAT GU4221", "STAT GU4234", "STAT GU4261", "IEOR E4012",
                 "BIOL GU4305", "COMS W4460", "HIST UN3001")
        sections = [snapshot.sections[0].model_copy(update={
            "id": code, "course_id": code, "credits": 3, "status": "open", "prerequisites": [],
            "meetings": meetings_for([f"{day} 9:00am - 9:50am"], snapshot.term),
        }) for code, day in zip(codes, ("M", "T", "W", "Th", "F", "Sa", "Su"))]
        rules = [
            program_rule("cs-electives", "CS Electives", ["COMS W4111", "COMS W4460"]),
            program_rule("technical-electives", "Technical Electives", list(codes[:5]), 3),
        ]
        snapshot = snapshot.model_copy(update={"sections": sections, "requirements": rules, "reviews": [], "demo": False})
        inputs = ProfileSettings(school="SEAS", major="Computer Science", term=snapshot.term,
                                 graduation_term=snapshot.term, year=4, max_credits=15,
                                 completed_course_codes=["COMS W4111"]).to_plan_input()
        workflow = PlanningWorkflow()
        result = workflow.run(inputs, snapshot)
        candidate = result.recommended.candidate
        chosen = {section.course_id for section in candidate.sections}
        self.assertIn("COMS W4460", chosen)
        self.assertIn("IEOR E4012", chosen)
        self.assertLessEqual(sum(code.startswith("STAT ") for code in chosen), 2)
        self.assertEqual(workflow.validator.errors(candidate, inputs, snapshot), [])

    def test_cs_electives_stay_in_major_after_elective_slots_are_filled(self):
        snapshot = demo_snapshot()
        courses = {
            "COMS W4170": "User Interface Design",
            "COMS W4181": "Security",
            "CSEE W4824": "Computer Architecture",
            "IEOR E4012": "Responsible AI",
            "ECON GU4630": "Climate Finance",
            "IEOR E4511": "Industry Projects in Analytics",
        }
        sections = [
            snapshot.sections[0].model_copy(update={
                "id": code, "course_id": code, "title": title, "credits": 3, "status": "open",
                "prerequisites": [], "topics": [], "description": "",
                "meetings": meetings_for([f"{day} 9:00am - 9:50am"], snapshot.term),
            })
            for (code, title), day in zip(courses.items(), ("M", "T", "W", "Th", "F", "Sa"))
        ]
        requirements = [
            program_rule("cs-electives", "CS Electives", ["COMS W4111", *list(courses)[:3]]),
            program_rule("technical-electives", "General Technical Electives", list(courses)[3:], 3),
        ]
        snapshot = snapshot.model_copy(update={
            "sections": sections, "requirements": requirements, "reviews": [], "demo": False,
        })
        inputs = ProfileSettings(
            school="SEAS", major="Computer Science", term=snapshot.term, graduation_term="2029-spring", year=3,
            max_credits=18, completed_course_codes=["COMS W4111"], interests=["AI"],
        ).to_plan_input()
        workflow = PlanningWorkflow()
        result = workflow.run(inputs, snapshot)
        recommended = {section.course_id for section in result.recommended.candidate.sections}
        self.assertTrue(set(list(courses)[:3]) <= recommended)
        self.assertEqual(workflow.validator.errors(result.recommended.candidate, inputs, snapshot), [])

        explicit = inputs.model_copy(update={
            "profile": inputs.profile.model_copy(update={"preferred_courses": ["IEOR E4012"], "course_count": 5}),
        })
        result = workflow.run(explicit, snapshot)
        recommended = {section.course_id for section in result.recommended.candidate.sections}
        self.assertTrue({*list(courses)[:3], "IEOR E4012"} <= recommended)
        self.assertEqual(len(recommended), 5)

    def test_senior_mechanical_engineering_uses_capstone_and_major_electives(self):
        snapshot = demo_snapshot()
        codes = ("STAT GU4221", "MATH GU4200", "MECE E3430", "MECE E4313", "ENME E4113", "EEME E4601")
        sections = [snapshot.sections[0].model_copy(update={
            "id": code, "course_id": code, "credits": 3, "status": "open",
            "prerequisites": [["MECE E3420"]] if code == "MECE E3430" else [],
            "meetings": meetings_for([f"{day} 9:00am - 9:50am"], snapshot.term),
        }) for code, day in zip(codes, ("M", "T", "W", "Th", "F", "Sa"))]
        snapshot = snapshot.model_copy(update={
            "major": "SEAS-MECE-BS", "sections": sections, "requirements": mechanical_engineering_rules(),
            "reviews": [], "demo": False,
        })
        inputs = ProfileSettings(school="SEAS", major="Mechanical Engineering", term=snapshot.term,
                                 graduation_term=snapshot.term, year=4, max_credits=15,
                                 completed_course_codes=["MECE E3420"]).to_plan_input()
        workflow = PlanningWorkflow()
        result = workflow.run(inputs, snapshot)
        candidate = result.recommended.candidate
        self.assertTrue(set(codes[2:]) <= {section.course_id for section in candidate.sections})
        self.assertIn("4 of 5 courses", result.major_fit_note)
        self.assertEqual(workflow.validator.errors(candidate, inputs, snapshot), [])

        preference = inputs.profile.model_copy(update={"preferred_courses": ["STAT GU4221"], "course_count": 5})
        requested = workflow.run(inputs.model_copy(update={"profile": preference}), snapshot)
        self.assertEqual({section.course_id for section in requested.recommended.candidate.sections}, set(codes) - {"MATH GU4200"})
