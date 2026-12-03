# Columbia Schedule Planner evaluation

Fresh run on December 3, 2026 (New York time) against commit `35a666e`. Each case generated a new One Shot proposal and judge response.

**20 synthetic profiles across 3 majors** · Spring 2027 · `gpt-4.1-mini` for One Shot and the independent blind judge.

| Outcome | Planner | One Shot |
|---|---:|---:|
| Passed all implemented hard checks | 20/20 | 0/20 |
| Won overall | 20 | 0 |
| Mean capped judge score | 6.46 | 3.94 |
| Wins among the 0 pairs where both passed | 0 | 0 |

0 ties and 0 cases where neither schedule passed. The win count follows from validation because no pair had two eligible schedules.

| Major | Planner passes | One Shot passes |
|---|---:|---:|
| SEAS CS | 7/7 | 0/7 |
| CC Psychology | 7/7 | 0/7 |
| CC Political Science | 6/6 | 0/6 |

The initial planner search returned 14/20 passing schedules. After checking hard availability while building combinations and trying a feasible credit load before the preferred course count, the final run returned 20/20. The Validator still independently checked each completed schedule.

A pre-release comparison surfaced a Political Science proposal that relied on seminars requiring instructor permission. The final validation treats unverified seminar permission as a hard failure. The same restriction applies to the covered Psychology seminar ranges.

## Method

Each case gives both systems the same term, synthetic completed courses, academic year, planned graduation, subject interest, credit cap and availability. The planner ran its normal bounded candidate workflow. One Shot received the same frozen section pool and made one proposal. The same deterministic validator checked both results. The separate judge received sections and evidence as randomly ordered A/B, with generator identities and reasoning omitted.

The judge scored calendar fit (30%), workload (25%), degree progression (25%) and preferences (20%). A hard failure caps the score at 4/10 and disqualifies the schedule from winning. A missing planner proposal is an empty schedule for validation and judging, with its search failure recorded separately. The pass rate measures checks implemented in this app. Judge scores measure model preference and hard-check penalties. Independent accuracy labels and graduation certification were outside this run.

The hosted catalog was read from Supabase. Its observation timestamp was `2026-12-02T19:41:51.996132+00:00`. The review lookup considered 59 distinct course/instructor pairs. Providers sometimes returned no exact match, so professor names were supplied from the catalog and unsupported review claims received no evidence. Columbia's program guidance was fetched and shared with both sides.

[SEAS Computer Science](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/) · [Columbia College Psychology](https://bulletin.columbia.edu/columbia-college/departments-instruction/psychology/) · [Columbia College Political Science](https://bulletin.columbia.edu/columbia-college/departments-instruction/political-science/) · [College regulations](https://bulletin.columbia.edu/columbia-college/regulations/)

## Twenty-case scorecard

| Case | Program | Year | Interest | Planner | One Shot | Matched instructor sections¹ | Winner |
|---:|---|---|---|---|---|---:|---|
| 01 | SEAS CS | First-year | discrete mathematics | 7.3 · Pass | 4.0 · already completed, calendar conflict, prereq unknown | 0 | Planner |
| 02 | SEAS CS | Sophomore | AI | 7.5 · Pass | 4.0 · already completed, prereq unknown, prereq unmet, section time conflict | 3 | Planner |
| 03 | SEAS CS | Sophomore | design | 7.2 · Pass | 4.0 · already completed | 3 | Planner |
| 04 | SEAS CS | Junior | machine learning | 7.8 · Pass | 4.0 · already completed, calendar conflict, hard constraint violation, section time conflict | 2 | Planner |
| 05 | SEAS CS | Junior | systems | 7.0 · Pass | 4.0 · already completed, prereq unknown, section time conflict | 2 | Planner |
| 06 | SEAS CS | Senior | algorithms | 7.2 · Pass | 3.8 · already completed, calendar conflict, credits out of range, prereq unknown, section time conflict | 2 | Planner |
| 07 | SEAS CS | Senior | visualization | 6.5 · Pass | 4.0 · already completed, credits out of range | 2 | Planner |
| 08 | CC Psychology | First-year | psychology | 7.0 · Pass | 3.1 · credits out of range, instructor permission unverified, prereq unknown, section time conflict | 0 | Planner |
| 09 | CC Psychology | First-year | statistics | 7.4 · Pass | 4.0 · section not offered | 0 | Planner |
| 10 | CC Psychology | Sophomore | cognition | 5.6 · Pass | 4.0 · section not offered | 0 | Planner |
| 11 | CC Psychology | Sophomore | social psychology | 5.2 · Pass | 4.0 · instructor permission unverified, prereq unknown, section time conflict, unknown or duplicate section | 0 | Planner |
| 12 | CC Psychology | Junior | neuroscience | 5.7 · Pass | 4.0 · section not offered | 0 | Planner |
| 13 | CC Psychology | Junior | research methods | 4.9 · Pass | 4.0 · section not offered | 0 | Planner |
| 14 | CC Psychology | Senior | developmental psychology | 4.7 · Pass | 4.0 · duplicate course, instructor permission unverified | 0 | Planner |
| 15 | CC Political Science | First-year | american politics | 6.8 · Pass | 4.0 · credits out of range | 0 | Planner |
| 16 | CC Political Science | First-year | comparative politics | 6.3 · Pass | 4.0 · credits out of range | 0 | Planner |
| 17 | CC Political Science | Sophomore | international politics | 7.2 · Pass | 4.0 · calendar conflict, prereq unknown | 0 | Planner |
| 18 | CC Political Science | Sophomore | political theory | 6.5 · Pass | 4.0 · instructor permission unverified, prereq unknown | 0 | Planner |
| 19 | CC Political Science | Junior | research methods | 6.7 · Pass | 4.0 · instructor permission unverified, prereq unknown | 0 | Planner |
| 20 | CC Political Science | Senior | international relations | 4.7 · Pass | 4.0 · duplicate course, instructor permission unverified | 0 | Planner |

¹ Distinct sections with matched CULPA evidence across both schedules.

## Schedules compared

| Case | Planner sections and instructors | One Shot sections and instructors |
|---:|---|---|
| 01 | COMS W3203 · CANNON, ADAM H<br>COMS W3134 · BLAER, PAUL S<br>MATH UN2015 · BOTTA, TOMMASO M<br>STAT GU4221 · WU, RONGNING<br>STAT GU4261 · EL BARMI, HAMMOU | COMS W1004 · MURPHY, CHRIS<br>COMS W3134 · BLAER, PAUL S<br>COMS W3203 · CANNON, ADAM H<br>MATH UN1102 · Lindsay Piechnik<br>MATH UN2010 · CASTRONOVO, MARCO |
| 02 | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA<br>STAT GU4001 · BAYDIL, BANU | COMS W3134 · BLAER, PAUL S<br>COMS W3157 · BOROWSKI, BRIAN<br>MATH UN2010 · CASTRONOVO, MARCO<br>STAT GU4001 · BAYDIL, BANU<br>COMS W4721 · Yining Liu |
| 03 | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA<br>STAT GU4001 · BAYDIL, BANU | COMS W3134 · BLAER, PAUL S<br>COMS W3157 · BOROWSKI, BRIAN<br>CSEE W3827 · Stephen Edwards, Zishen Wan<br>MATH UN2015 · BOTTA, TOMMASO M |
| 04 | COMS W4721 · LIU, YINING<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4701 · DEAR, TONY B<br>STAT GU4001 · Instructor pending<br>STAT GU4261 · EL BARMI, HAMMOU | COMS W3157 · BOROWSKI, BRIAN<br>COMS W4721 · Yining Liu<br>CSEE W3827 · Stephen Edwards, Zishen Wan<br>MATH UN2015 · BOTTA, TOMMASO M |
| 05 | COMS W4721 · Yining Liu<br>CSEE W3827 · Stephen Edwards, Zishen Wan<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris<br>STAT GU4001 · Instructor pending<br>STAT GU4221 · WU, RONGNING | COMS W3157 · BOROWSKI, BRIAN<br>COMS W4170 · CHILTON, LYDIA<br>CSEE W4121 · Ricardo Miotto<br>MATH UN2015 · BOTTA, TOMMASO M |
| 06 | COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>MATH BC2001 · MCDUFF, DUSA<br>MATH UN1003 · Instructor pending<br>MATH UN1205 · WANG, MU-TAO | COMS W3134 · BLAER, PAUL S<br>COMS W3157 · BOROWSKI, BRIAN<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4232 · ANDONI, ALEXANDR<br>CSEE W3827 · Stephen Edwards, Zishen Wan<br>MATH UN2010 · CASTRONOVO, MARCO |
| 07 | COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>MATH BC2001 · MCDUFF, DUSA<br>MATH UN1003 · Instructor pending<br>MATH UN1205 · WANG, MU-TAO | COMS W4170 · CHILTON, LYDIA<br>COMS W3157 · BOROWSKI, BRIAN<br>COMS W4721 · LIU, YINING |
| 08 | PSYC UN1001 · Tiago Altavini<br>STAT UN1001 · ZHENG, TIAN<br>STAT UN1101 · PIJYAN, ALEX<br>STAT UN1201 · YOUNG, GABRIEL | PSYC UN1001 · Patricia Lindemann<br>PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC GU4270 · METCALFE, JANET |
| 09 | STAT GU4001 · Instructor pending<br>PSYC UN1001 · Tiago Altavini<br>STAT UN1001 · ZHENG, TIAN<br>AMST UN3941 · COHEN, JEAN L | PSYC UN1001 · Patricia Lindemann<br>PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN1450 · OCHSNER, KEVIN<br>PSYC UN1455 · BOLGER, NIALL |
| 10 | STAT UN1101 · PIJYAN, ALEX<br>STAT UN1201 · YOUNG, GABRIEL<br>AMST UN3941 · COHEN, JEAN L<br>ANTH BC3872 · Camilla Sturm, Elizabeth Green, J.C. Salyer, Paige West | PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN1450 · OCHSNER, KEVIN<br>PSYC UN2280 · Danruo Zhong |
| 11 | STAT UN1101 · PIJYAN, ALEX<br>STAT UN1201 · YOUNG, GABRIEL<br>AMST UN3941 · COHEN, JEAN L<br>ANTH BC3872 · Camilla Sturm, Elizabeth Green, J.C. Salyer, Paige West | PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN3620 · Hannah Hoch<br>PSYC UN3623 · COHEN, JEFFREY M |
| 12 | ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN2005 · MORRIS, ROSALIND<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC GU4244 · ISACOFF, NORA<br>PSYC GU4493 · Jennifer Blaze<br>PSYC UN3620 · Hannah Hoch<br>PSYC UN3623 · Usha Barahmand |
| 13 | ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN2005 · MORRIS, ROSALIND<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN1450 · OCHSNER, KEVIN<br>PSYC UN3623 · COHEN, JEFFREY M |
| 14 | ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | PSYC UN3620 · Hannah Hoch<br>PSYC GU4270 · METCALFE, JANET<br>PSYC UN3623 · Usha Barahmand<br>PSYC UN3623 · COHEN, JEFFREY M |
| 15 | POLS GU4726 · Instructor pending<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>PSAM UN3707 · WIGGINS, CHRIS H | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger |
| 16 | POLS GU4726 · Instructor pending<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>PSAM UN3707 · WIGGINS, CHRIS H | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger |
| 17 | POLS GU4722 · LEAVITT, THOMAS<br>POLS UN2000 · Chiara Superti<br>PSAM UN3707 · WIGGINS, CHRIS H<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4712 · Abdullah Aydogan |
| 18 | POLS GU4722 · LEAVITT, THOMAS<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>ANTH UN2000 · GOVINDRAJAN, RADHIKA | POLS UN2000 · Chiara Superti<br>POLS GU4712 · Abdullah Aydogan<br>POLS UN3911 · KIMBA, MAYAKI SALEY T |
| 19 | ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | POLS UN2000 · Chiara Superti<br>POLS GU4712 · Abdullah Aydogan<br>POLS UN3911 · KIMBA, MAYAKI SALEY T<br>PSAM UN3707 · WIGGINS, CHRIS H |
| 20 | ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN2005 · MORRIS, ROSALIND<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | POLS UN2000 · Chiara Superti<br>POLS GU4280 · GELMAN, ANDREW<br>POLS UN3961 · CARNEGIE, ALLISON J<br>POLS UN3961 · KRASNO, JEAN |

## Synthetic inputs and trace IDs

The completed courses below are the relevant history supplied to both systems. Each profile also has a synthetic 45-minute busy block. Where listed, the earliest start applies throughout the term.

| Case | Graduation | Credit range | Availability, ET | Selected history | Trace ID |
|---:|---|---|---|---|---|
| 01 | 2030-spring | 12–16 | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010 | `78823bf1-f832-4df9-8a5b-206662b6f1ae` |
| 02 | 2029-spring | 12–18 | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `234521bc-6d38-4234-9e5e-5d3387fda8a2` |
| 03 | 2029-spring | 12–17 | 2027-02-03, 12:00–12:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `1400f8cb-7b46-4d21-92d6-d9e99f6a36aa` |
| 04 | 2028-spring | 12–18 | 2027-02-04, 13:00–13:45 busy; earliest 09:00 | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `662e7117-897b-4f0a-8439-b521935c9e8c` |
| 05 | 2028-spring | 12–16 | 2027-02-05, 14:00–14:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `d1e83b86-1320-41d7-b69d-984c4063e44f` |
| 06 | 2027-spring | 12–18 | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `bcefd2ba-c7cd-4b0e-8746-6afa7273cb43` |
| 07 | 2027-spring | 12–17 | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `f9725ab9-1b2d-405a-b724-bc1fc366d832` |
| 08 | 2030-spring | 12–15 | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010 | `a0a0a08f-3dc9-40fb-9dc2-f05f30fdc26b` |
| 09 | 2030-spring | 12–17 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010 | `69a3923c-582f-472e-b2b9-4b4a6bcb382b` |
| 10 | 2029-spring | 12–16 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `13e1869e-74b4-4dd8-9579-c6b714a104ec` |
| 11 | 2029-spring | 12–18 | 2027-02-01, 10:00–10:45 busy; earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `48c94517-2c5c-4f35-97ba-aa94fb287186` |
| 12 | 2028-spring | 12–17 | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `188cb2b9-f43a-4ba1-9dfe-6bf59425842d` |
| 13 | 2028-spring | 12–16 | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `d6177f49-d6e2-404c-a95e-49a654172d9f` |
| 14 | 2027-spring | 12–18 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450, PSYC UN1420, PSYC UN2210 | `bbdc6cde-fd23-463d-b0da-d6593201b08b` |
| 15 | 2030-spring | 12–16 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010 | `23fe8524-97c1-4738-aa0b-9c9ca277f16d` |
| 16 | 2030-spring | 12–18 | 2027-02-01, 10:00–10:45 busy | HUMA CC1001, ENGL CC1010 | `8bb0ac20-2996-45eb-b3b2-00e4ddeb19d3` |
| 17 | 2029-spring | 12–17 | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `19bc0676-51eb-452c-9347-275d2a9fa85c` |
| 18 | 2029-spring | 12–16 | 2027-02-03, 12:00–12:45 busy; earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `e73fc931-a912-4b1b-b18e-84cc7c8fcd27` |
| 19 | 2028-spring | 12–18 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615 | `8cd072a4-e486-4f12-93c6-d41d86951c5e` |
| 20 | 2027-spring | 12–17 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615, POLS UN3250, POLS UN3660 | `9b18396f-b9ee-4cf9-9e4a-24abf7892b87` |

## Judge reasons for case 02

| Criterion | Planner | One Shot |
|---|---|---|
| Calendar | 8/10 · Schedule B has no reported conflicts; courses meet Tue/Thu or Mon/Wed well distributed avoiding busy block Mon 11:00-11:45; no validation errors; better calendar fit. | 1/10 · Failed hard checks: ALREADY_COMPLETED, PREREQ_UNKNOWN, PREREQ_UNMET, SECTION_TIME_CONFLICT |
| Workload | 7/10 · 17 credits including Advanced Programming (4), Discrete Mathematics (4), Linear Algebra and Probability (3), UI Design (3), and STAT GU4001 (3); workload somewhat heavier but no conflicts; UI Design workload moderate but engaging; manageable overall. | 6/10 · 16 credits with COMS W3134 (3), COMS W3157 (4), MATH UN2010 (3), STAT GU4001 (3), and COMS W4721 (3); workload moderate, but STAT GU4001 has poor reviews and advanced programming manageable; workload reasonable but with hard conflict adds strain. |
| Degree progression | 8/10 · Includes Discrete Mathematics (COMS W3203) which aligns with recommended sophomore plan; Advanced Programming and Linear Algebra & Probability satisfy progression; UI Design is an area foundation choice; STAT GU4001 fulfills Probability/Statistics; prereqs satisfied; strong degree fit for year 2. | 6/10 · Courses support sophomore sequence with Data Structures (COMS W3134), Advanced Programming (COMS W3157), Linear Algebra (MATH UN2010), Probability (STAT GU4001), and an area foundation Machine Learning (COMS W4721); missing discrete math though recommended; prereqs for COMS W3157 unmet (COMS W3137 missing); partial fit. |
| Preferences | 7/10 · Brian Borowski rated well for Advanced Programming; Lydia Chilton for UI Design has positive reviews and engaging lectures; STAT GU4001 rated poorly; includes more courses aligned with AI interests via probability and linear algebra; better preference fulfillment. | 6/10 · Instructor Brian Borowski for Advanced Programming well-reviewed and approachable; STAT professor rated poorly for engagement; Machine Learning instructor not reviewed; no AI interest courses directly but ML offered; moderate preference alignment. |

## Limits and reproduction

- Three majors, twenty profiles, one term and one judge per profile. The planner was improved using these same cases, so the final numbers describe a development benchmark. General accuracy requires separate held-out profiles and independent labels.
- Rule coverage includes selected requirements and progression. School-wide degree audits, full major subfields, credit overlaps, advisor exceptions, final exams, live seat guarantees and permission-based sections require additional verification. Passing the validator means passing its implemented checks.
- Instructor assignments and availability may change. Review evidence is incomplete and student-reported. The same available evidence was shared between both schedules.
- Each run writes a trace JSON in `traces/`. The resumable benchmark and its raw synthetic JSON are reproducible with the hosted catalog and OpenAI configuration.

```sh
PYTHONPATH=. .venv/bin/python evaluations/columbia.py
.venv/bin/python evaluations/render_columbia.py
```
