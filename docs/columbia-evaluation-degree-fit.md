# Columbia Schedule Planner evaluation

**20 synthetic profiles across 3 majors** · Spring 2027 · One Shot used `gpt-6-sol` (medium reasoning). The independent blind judge used `gpt-4.1-mini`.

| Outcome | Planner | One Shot |
|---|---:|---:|
| Passed hard validation | 20/20 | 20/20 |
| Won overall | 10 | 3 |
| Mean capped judge score | 7.82 | 7.60 |

Ties: 7. Cases where neither schedule passed: 0.
Identical course lists: 1/20. Identical sections: 0/20. Mean course overlap (shared courses divided by the union): 33%.

| Major | Planner passes | One Shot passes |
|---|---:|---:|
| SEAS CS | 7/7 | 7/7 |
| CC Psychology | 7/7 | 7/7 |
| CC Political Science | 6/6 | 6/6 |

## Method

Each case gives both systems the same term, synthetic completed courses, academic year, planned graduation, subject interest, credit cap and availability. The profiles use alternating synthetic four- and five-course preferences. The planner ran its normal bounded candidate workflow. One Shot received eligible courses from the same catalog, including the student's completed courses as history. It selected one course list. The app matched those courses to sections and the same deterministic validator checked both schedules. The separate judge received sections and evidence with A/B order alternating by case. Generator identities and reasoning were withheld from the judge.

The judge scored calendar fit (30%), workload (25%), degree progression (25%) and preferences (20%). A hard failure caps the score at 4/10 and disqualifies the schedule from winning. A missing planner proposal is an empty schedule for validation and judging, with its search failure recorded separately. The pass rate measures checks implemented in this app. Judge scores measure model preference and hard-check penalties. Independent accuracy labels and graduation certification were outside this run.

The hosted catalog was read from Supabase. Its observation timestamp was `2026-12-02T19:41:51.996132+00:00`. The review lookup considered 49 distinct course/instructor pairs. Providers sometimes returned no exact match, so professor names were supplied from the catalog and unsupported review claims received no evidence. Columbia's program guidance was fetched and shared with both sides.

[SEAS Computer Science](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/) · [Columbia College Psychology](https://bulletin.columbia.edu/columbia-college/departments-instruction/psychology/) · [Columbia College Political Science](https://bulletin.columbia.edu/columbia-college/departments-instruction/political-science/) · [College regulations](https://bulletin.columbia.edu/columbia-college/regulations/)

## Twenty-case scorecard

| Case | Program | Year | Interest | Requested courses | Planner load | One Shot load | Planner | One Shot | Matched instructor sections¹ | Winner |
|---:|---|---|---|---:|---|---|---|---|---:|---|
| 01 | SEAS CS | First-year | discrete mathematics | 4 | 4 courses · 14 credits · credits in range · count matches | 4 courses · 13 credits · credits in range · count matches | 8.6 · Pass | 8.3 · Pass | 2 | Planner |
| 02 | SEAS CS | Sophomore | AI | 5 | 5 courses · 17 credits · credits in range · count matches | 5 courses · 17 credits · credits in range · count matches | 8.1 · Pass | 8.0 · Pass | 4 | Planner |
| 03 | SEAS CS | Sophomore | design | 4 | 4 courses · 14 credits · credits in range · count matches | 4 courses · 14 credits · credits in range · count matches | 8.9 · Pass | 8.9 · Pass | 3 | Tie |
| 04 | SEAS CS | Junior | machine learning | 5 | 5 courses · 15 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 8.2 · Pass | 8.2 · Pass | 3 | Tie |
| 05 | SEAS CS | Junior | systems | 4 | 4 courses · 12 credits · credits in range · count matches | 4 courses · 12 credits · credits in range · count matches | 8.0 · Pass | 8.0 · Pass | 2 | Tie |
| 06 | SEAS CS | Senior | algorithms | 5 | 5 courses · 15 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 8.2 · Pass | 8.4 · Pass | 1 | One Shot |
| 07 | SEAS CS | Senior | visualization | 4 | 4 courses · 12 credits · credits in range · count matches | 4 courses · 12 credits · credits in range · count matches | 7.8 · Pass | 7.5 · Pass | 2 | Planner |
| 08 | CC Psychology | First-year | psychology | 5 | 5 courses · 15 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 8.2 · Pass | 8.2 · Pass | 0 | Tie |
| 09 | CC Psychology | First-year | statistics | 4 | 4 courses · 13 credits · credits in range · count matches | 4 courses · 13 credits · credits in range · count matches | 8.2 · Pass | 7.8 · Pass | 1 | Planner |
| 10 | CC Psychology | Sophomore | cognition | 5 | 5 courses · 16 credits · credits in range · count matches | 5 courses · 16 credits · credits in range · count matches | 7.5 · Pass | 8.4 · Pass | 0 | One Shot |
| 11 | CC Psychology | Sophomore | social psychology | 4 | 4 courses · 14 credits · credits in range · count matches | 4 courses · 14 credits · credits in range · count matches | 7.2 · Pass | 7.2 · Pass | 0 | Tie |
| 12 | CC Psychology | Junior | neuroscience | 5 | 5 courses · 16 credits · credits in range · count matches | 5 courses · 16 credits · credits in range · count matches | 6.8 · Pass | 6.8 · Pass | 0 | Tie |
| 13 | CC Psychology | Junior | research methods | 4 | 4 courses · 14 credits · credits in range · count matches | 4 courses · 14 credits · credits in range · count matches | 4.7 · Pass | 4.7 · Pass | 0 | Tie |
| 14 | CC Psychology | Senior | developmental psychology | 5 | 5 courses · 16 credits · credits in range · count matches | 5 courses · 16 credits · credits in range · count matches | 7.0 · Pass | 5.8 · Pass | 0 | Planner |
| 15 | CC Political Science | First-year | american politics | 4 | 4 courses · 16 credits · credits in range · count matches | 4 courses · 15 credits · credits in range · count matches | 8.5 · Pass | 7.8 · Pass | 0 | Planner |
| 16 | CC Political Science | First-year | comparative politics | 5 | 5 courses · 18 credits · credits in range · count matches | 5 courses · 17 credits · credits in range · count matches | 8.4 · Pass | 7.7 · Pass | 0 | Planner |
| 17 | CC Political Science | Sophomore | international politics | 4 | 4 courses · 16 credits · credits in range · count matches | 4 courses · 15 credits · credits in range · count matches | 8.6 · Pass | 8.8 · Pass | 0 | One Shot |
| 18 | CC Political Science | Sophomore | political theory | 5 | 5 courses · 16 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 7.6 · Pass | 7.4 · Pass | 0 | Planner |
| 19 | CC Political Science | Junior | research methods | 4 | 4 courses · 15 credits · credits in range · count matches | 4 courses · 16 credits · credits in range · count matches | 7.8 · Pass | 7.0 · Pass | 0 | Planner |
| 20 | CC Political Science | Senior | international relations | 5 | 5 courses · 17 credits · credits in range · count matches | 5 courses · 17 credits · credits in range · count matches | 8.1 · Pass | 7.1 · Pass | 0 | Planner |

¹ Distinct sections with matched CULPA evidence across both schedules.

## Schedules compared

| Case | Planner sections and instructors | One Shot sections and instructors |
|---:|---|---|
| 01 | COMS W3203 · CANNON, ADAM H<br>COMS W3134 · BLAER, PAUL S<br>MATH UN2015 · BOTTA, TOMMASO M<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | COMS W3134 · BLAER, PAUL S<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>MATH UN2000 · LANCE, REESE |
| 02 | PSAM UN3707 · WIGGINS, CHRIS H<br>COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>COMS W4170 · CHILTON, LYDIA<br>MATH UN2015 · BOTTA, TOMMASO M<br>STAT GU4001 · BAYDIL, BANU |
| 03 | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA | COMS W3203 · CANNON, ADAM H<br>COMS W3157 · BOROWSKI, BRIAN<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA |
| 04 | COMS W4721 · LIU, YINING<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4701 · DEAR, TONY B<br>STAT GU4234 · WU, RONGNING<br>STAT GU4263 · REMBART, FRANZ | STAT GU4001 · BAYDIL, BANU<br>STAT GU4234 · WU, RONGNING<br>COMS W4721 · LIU, YINING<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4701 · DEAR, TONY B |
| 05 | CSEE W3827 · Stephen Edwards, Zishen Wan<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4701 · DEAR, TONY B<br>COMS W4721 · LIU, YINING | CSEE W3827 · Stephen Edwards, Zishen Wan<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4701 · DEAR, TONY B<br>STAT GU4001 · Instructor pending |
| 06 | COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>STAT GU4221 · WU, RONGNING<br>STAT GU4234 · WU, RONGNING<br>STAT GU4263 · REMBART, FRANZ | COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>STAT GU4001 · Instructor pending<br>STAT GU4221 · WU, RONGNING<br>STAT GU4261 · EL BARMI, HAMMOU |
| 07 | COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>STAT GU4221 · WU, RONGNING<br>STAT GU4263 · REMBART, FRANZ | COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>STAT GU4001 · BAYDIL, BANU<br>STAT GU4221 · WU, RONGNING |
| 08 | PSYC UN1001 · Tiago Altavini<br>STAT UN1001 · ZHENG, TIAN<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ECON GU4630 · Harrison Hong, Jose Scheinkman | PSYC UN1001 · Tiago Altavini<br>STAT UN1101 · PIJYAN, ALEX<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>ANTH UN2005 · MORRIS, ROSALIND<br>HRTS UN3001 · Glenn Mitoma |
| 09 | STAT UN1201 · ROBBINS, JOYCE T<br>PSYC UN1001 · Tiago Altavini<br>STAT GU4001 · Instructor pending<br>AMST UN3941 · COHEN, JEAN L | PSYC UN1001 · Tiago Altavini<br>STAT UN1101 · PIJYAN, ALEX<br>MATH UN2015 · BOTTA, TOMMASO M<br>ANTH UN2028 · CHAZIN, HANNAH |
| 10 | MATH BC2001 · MCDUFF, DUSA<br>STAT UN1001 · ZHENG, TIAN<br>AMST UN3941 · COHEN, JEAN L<br>ANTH BC3872 · Camilla Sturm, Elizabeth Green, J.C. Salyer, Paige West<br>ANTH UN2028 · CHAZIN, HANNAH | STAT UN1101 · PIJYAN, ALEX<br>MATH UN2015 · BOTTA, TOMMASO M<br>PSAM UN3707 · WIGGINS, CHRIS H<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>POLS UN2000 · Chiara Superti |
| 11 | STAT UN1201 · YOUNG, GABRIEL<br>AMST UN3941 · COHEN, JEAN L<br>ANTH BC3872 · Camilla Sturm, Elizabeth Green, J.C. Salyer, Paige West<br>ANTH UN2005 · MORRIS, ROSALIND | STAT UN1101 · PIJYAN, ALEX<br>PSAM UN3707 · WIGGINS, CHRIS H<br>POLS UN3100 · David Johnston<br>POLS UN2000 · Chiara Superti |
| 12 | MATH BC2001 · MCDUFF, DUSA<br>AMST UN3941 · COHEN, JEAN L<br>ANTH BC3872 · Camilla Sturm, Elizabeth Green, J.C. Salyer, Paige West<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>ANTH UN2028 · CHAZIN, HANNAH | PSAM UN3707 · WIGGINS, CHRIS H<br>STAT UN2103 · Instructor pending<br>MATH UN2015 · BOTTA, TOMMASO M<br>POLS GU4280 · GELMAN, ANDREW<br>ANTH UN2000 · GOVINDRAJAN, RADHIKA |
| 13 | ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN2005 · MORRIS, ROSALIND<br>ANTH UN3939 · IVY, MARILYN<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | ANTH UN2005 · MORRIS, ROSALIND<br>STAT UN2103 · Instructor pending<br>POLS GU4280 · GELMAN, ANDREW<br>POLS UN2000 · Chiara Superti |
| 14 | MATH BC2001 · MCDUFF, DUSA<br>AMST UN3941 · COHEN, JEAN L<br>ANTH BC3872 · Camilla Sturm, Elizabeth Green, J.C. Salyer, Paige West<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>ANTH UN2028 · CHAZIN, HANNAH | HRTS UN3001 · Glenn Mitoma<br>PSAM UN3707 · WIGGINS, CHRIS H<br>STAT UN2103 · Instructor pending<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>POLS GU4280 · GELMAN, ANDREW |
| 15 | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS GU4134 · Nadia Urbinati | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS UN3225 · TORTORIELLO, ROBERT L<br>STAT UN1101 · PIJYAN, ALEX |
| 16 | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS GU4496 · WARREN, SHANA<br>POLS UN3210 · Jeffrey Lax | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4413 · CAMPELLO, DANIELA<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>STAT UN1101 · PIJYAN, ALEX |
| 17 | POLS GU4722 · LEAVITT, THOMAS<br>POLS UN2000 · Chiara Superti<br>POLS GU4134 · Nadia Urbinati<br>POLS GU4280 · GELMAN, ANDREW | POLS UN2000 · Chiara Superti<br>PSAM UN3707 · WIGGINS, CHRIS H<br>POLS UN3871 · CHRISTENSEN, THOMAS J<br>POLS GU4434 · GIULIANO, ELISE |
| 18 | MATH BC2001 · MCDUFF, DUSA<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4134 · Nadia Urbinati<br>POLS GU4496 · WARREN, SHANA | POLS UN2000 · Chiara Superti<br>POLS GU4134 · Nadia Urbinati<br>POLS UN3210 · Jeffrey Lax<br>ANTH UN2005 · MORRIS, ROSALIND<br>MATH BC2001 · MCDUFF, DUSA |
| 19 | POLS UN2601 · Jayme Schlesinger<br>POLS UN3100 · David Johnston<br>POLS UN3210 · Jeffrey Lax<br>POLS UN3871 · CHRISTENSEN, THOMAS J | POLS GU4134 · Nadia Urbinati<br>POLS GU4280 · GELMAN, ANDREW<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS UN3685 · Jeffry Frieden |
| 20 | POLS UN2601 · Jayme Schlesinger<br>POLS GU4134 · Nadia Urbinati<br>POLS GU4413 · CAMPELLO, DANIELA<br>POLS GU4496 · WARREN, SHANA<br>POLS UN3210 · Jeffrey Lax | POLS UN3871 · CHRISTENSEN, THOMAS J<br>POLS GU4413 · CAMPELLO, DANIELA<br>POLS GU4434 · GIULIANO, ELISE<br>POLS GU4496 · WARREN, SHANA<br>HRTS UN3001 · Glenn Mitoma |

## Synthetic inputs and trace IDs

The completed courses below are the relevant history supplied to both systems. Each profile also has a synthetic 45-minute busy block. Where listed, the earliest start applies throughout the term.

| Case | Graduation | Credit range | Requested courses | Availability, ET | Completed courses | Trace ID |
|---:|---|---|---:|---|---|---|
| 01 | 2030-spring | 12–16 | 4 | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010 | `f8ab21d0-6b3a-40ca-b927-293a508b1e06` |
| 02 | 2029-spring | 12–18 | 5 | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `2ddef465-cabe-4ba0-96da-ad5b7983ba50` |
| 03 | 2029-spring | 12–17 | 4 | 2027-02-03, 12:00–12:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `03209893-b6b2-4d9e-af7c-23979b02810e` |
| 04 | 2028-spring | 12–18 | 5 | 2027-02-04, 13:00–13:45 busy · earliest 09:00 | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `f1306853-0d5b-429f-bb2c-851c16957bac` |
| 05 | 2028-spring | 12–16 | 4 | 2027-02-05, 14:00–14:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `850b220d-08a7-4873-9b39-c1ff8d843c88` |
| 06 | 2027-spring | 12–18 | 5 | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `662e6380-730c-4a81-b4b2-c07f2b592a60` |
| 07 | 2027-spring | 12–17 | 4 | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `28961320-d621-421f-8365-f3888b5d8f66` |
| 08 | 2030-spring | 12–15 | 5 | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010 | `e10c0618-20f0-4661-84a8-8d579fc9feec` |
| 09 | 2030-spring | 12–17 | 4 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010 | `037eb2c4-24e9-4e1e-a73f-6b66dd2ad248` |
| 10 | 2029-spring | 12–16 | 5 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `a9833704-6fa9-4849-b6d3-39b85d91676c` |
| 11 | 2029-spring | 12–18 | 4 | 2027-02-01, 10:00–10:45 busy · earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `9feacecf-61bf-4897-b827-1d047141a07c` |
| 12 | 2028-spring | 12–17 | 5 | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `ce33988f-7ce3-4927-b57f-5941ef3a32bf` |
| 13 | 2028-spring | 12–16 | 4 | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `7c1c686f-a3c1-4050-be90-4d9989f11591` |
| 14 | 2027-spring | 12–18 | 5 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450, PSYC UN1420, PSYC UN2210 | `e0926498-53c7-4294-9be9-680447a95bb2` |
| 15 | 2030-spring | 12–16 | 4 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010 | `ae0357e3-13c6-4383-aed6-cdb3468ab60c` |
| 16 | 2030-spring | 12–18 | 5 | 2027-02-01, 10:00–10:45 busy | HUMA CC1001, ENGL CC1010 | `706cc974-3800-4c19-bdae-2834e4fc3784` |
| 17 | 2029-spring | 12–17 | 4 | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `491cf28a-205a-4e70-9741-a654f13c07f6` |
| 18 | 2029-spring | 12–16 | 5 | 2027-02-03, 12:00–12:45 busy · earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `d82d7725-44d9-4a85-8aa8-180f128cc14e` |
| 19 | 2028-spring | 12–18 | 4 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615 | `0c732cdb-fa4f-46f4-ae85-5f10e4f2504c` |
| 20 | 2027-spring | 12–17 | 5 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615, POLS UN3250, POLS UN3660 | `016d3c56-f26c-469b-a799-6aae55ceab2e` |

## Judge reasons for case 02

| Criterion | Planner | One Shot |
|---|---|---|
| Calendar | 9/10 · Schedule B courses fit available blocks; same non-conflict status as A; includes one busy block on Tue 11-11:45 but no conflicts with course meetings. | 9/10 · Schedule A courses fit available blocks; only one busy block on Tue 11-11:45, no meeting conflicts. Schedule meets Columbia Engineering's average target. All courses have non-overlapping times. |
| Workload | 7/10 · Identical course set overlap with A except PSAM UN3707 replaces STAT GU4001. Workload impact similar: discrete math workload uncertain; COMS W3157 and COMS W4170 similar moderate workloads. PSAM UN3707 has no specific workload data available, adding uncertainty. Overall moderate workload with some unknowns. | 7/10 · Mixed workload: COMS W3203 by Cannon has variable reviews from moderate to extremely heavy; COMS W3157 manageable but programming heavy (6 hours/week typical). COMS W4170 (Lydia Chilton) project-based with medium workload, STAT GU4001 boring with low workload. Overall moderate but some uncertainty due to conflicting workload impressions especially in discrete math. |
| Degree progression | 9/10 · Schedule B covers 17 credits and similar key requirements: Linear Algebra (MATH UN2015), Probability/Statistics (MATH UN2015), CS Core (COMS W3157, COMS W3203), and Area Foundation (COMS W4170). PSAM UN3707, while interesting for AI interest, is not a verified CS major requirement; thus provides less direct degree progress for core requirements. | 10/10 · Schedule A covers 17 credits within 12-18 credit limit; meets key sophomore CS requirements: Linear Algebra (MATH UN2015), Probability/Statistics (MATH UN2015), CS Core (COMS W3157, COMS W3203), and Area Foundation (COMS W4170). Verified requirement matches confirm meeting major progress. |
| Preferences | 7/10 · Schedule B includes PSAM UN3707 'Persuasion at Scale: Data, Causality, AI', which aligns specifically with student's AI interest, improving preference fit over Schedule A. No other preferences specified. | 5/10 · No explicit preferences stated; interest in AI only partially matched by including user interface design and discrete math but no direct AI courses. No preferred instructors or workload specified. |

## Limits and reproduction

- Three majors, twenty profiles, one term and one judge per profile. The planner was improved using these same cases, so the final numbers describe a development benchmark. General accuracy requires separate held-out profiles and independent labels.
- Rule coverage includes selected requirements and progression. School-wide degree audits, full major subfields, credit overlaps, advisor exceptions, final exams, live seat guarantees and permission-based sections require additional verification. Passing the validator means passing its implemented checks.
- Instructor assignments and availability may change. Review evidence is incomplete and student-reported. The same available evidence was shared between both schedules.
- Each run writes a trace JSON in `traces/`. The resumable benchmark and its raw synthetic JSON are reproducible with the hosted catalog and OpenAI configuration.

```sh
PYTHONPATH=. .venv/bin/python evaluations/columbia.py
.venv/bin/python evaluations/render_columbia.py
```
