# Columbia Schedule Planner evaluation

**20 synthetic profiles across 3 majors** · Spring 2027 · One Shot used `gpt-6-sol` (medium reasoning). The independent blind judge used `gpt-4.1-mini`.

| Outcome | Planner | One Shot |
|---|---:|---:|
| Passed hard validation | 20/20 | 20/20 |
| Won overall | 8 | 10 |
| Mean capped judge score | 7.39 | 7.79 |

Ties: 2. Cases where neither schedule passed: 0.

| Major | Planner passes | One Shot passes |
|---|---:|---:|
| SEAS CS | 7/7 | 7/7 |
| CC Psychology | 7/7 | 7/7 |
| CC Political Science | 6/6 | 6/6 |

## Method

Each case gives both systems the same term, synthetic completed courses, academic year, planned graduation, subject interest, credit cap and availability. The profiles use alternating synthetic four- and five-course preferences. The planner ran its normal bounded candidate workflow. One Shot received eligible courses from the same catalog, including the student's completed courses as history. It selected one course list. The app matched those courses to sections and the same deterministic validator checked both schedules. The separate judge received sections and evidence with A/B order alternating by case. Generator identities and reasoning were withheld from the judge.

The judge scored calendar fit (30%), workload (25%), degree progression (25%) and preferences (20%). A hard failure caps the score at 4/10 and disqualifies the schedule from winning. A missing planner proposal is an empty schedule for validation and judging, with its search failure recorded separately. The pass rate measures checks implemented in this app. Judge scores measure model preference and hard-check penalties. Independent accuracy labels and graduation certification were outside this run.

The hosted catalog was read from Supabase. Its observation timestamp was `2026-12-02T19:41:51.996132+00:00`. The review lookup considered 72 distinct course/instructor pairs. Providers sometimes returned no exact match, so professor names were supplied from the catalog and unsupported review claims received no evidence. Columbia's program guidance was fetched and shared with both sides.

[SEAS Computer Science](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/) · [Columbia College Psychology](https://bulletin.columbia.edu/columbia-college/departments-instruction/psychology/) · [Columbia College Political Science](https://bulletin.columbia.edu/columbia-college/departments-instruction/political-science/) · [College regulations](https://bulletin.columbia.edu/columbia-college/regulations/)

## Twenty-case scorecard

| Case | Program | Year | Interest | Requested courses | Planner load | One Shot load | Planner | One Shot | Matched instructor sections¹ | Winner |
|---:|---|---|---|---:|---|---|---|---|---:|---|
| 01 | SEAS CS | First-year | discrete mathematics | 4 | 4 courses · 13 credits · credits in range · count matches | 4 courses · 13 credits · credits in range · count matches | 7.7 · Pass | 7.5 · Pass | 2 | Planner |
| 02 | SEAS CS | Sophomore | AI | 5 | 5 courses · 17 credits · credits in range · count matches | 5 courses · 17 credits · credits in range · count matches | 7.7 · Pass | 7.7 · Pass | 3 | Tie |
| 03 | SEAS CS | Sophomore | design | 4 | 4 courses · 14 credits · credits in range · count matches | 4 courses · 14 credits · credits in range · count matches | 8.7 · Pass | 7.9 · Pass | 3 | Planner |
| 04 | SEAS CS | Junior | machine learning | 5 | 5 courses · 15 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 7.2 · Pass | 8.4 · Pass | 4 | One Shot |
| 05 | SEAS CS | Junior | systems | 4 | 4 courses · 12 credits · credits in range · count matches | 4 courses · 12 credits · credits in range · count matches | 7.5 · Pass | 7.7 · Pass | 1 | One Shot |
| 06 | SEAS CS | Senior | algorithms | 5 | 5 courses · 15 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 6.4 · Pass | 6.7 · Pass | 1 | One Shot |
| 07 | SEAS CS | Senior | visualization | 4 | 4 courses · 12 credits · credits in range · count matches | 4 courses · 12 credits · credits in range · count matches | 8.9 · Pass | 8.6 · Pass | 2 | Planner |
| 08 | CC Psychology | First-year | psychology | 5 | 5 courses · 15 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 6.2 · Pass | 8.6 · Pass | 1 | One Shot |
| 09 | CC Psychology | First-year | statistics | 4 | 4 courses · 13 credits · credits in range · count matches | 4 courses · 13 credits · credits in range · count matches | 7.5 · Pass | 7.2 · Pass | 0 | Planner |
| 10 | CC Psychology | Sophomore | cognition | 5 | 5 courses · 16 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 6.0 · Pass | 8.0 · Pass | 1 | One Shot |
| 11 | CC Psychology | Sophomore | social psychology | 4 | 4 courses · 13 credits · credits in range · count matches | 4 courses · 14 credits · credits in range · count matches | 7.5 · Pass | 7.1 · Pass | 0 | Planner |
| 12 | CC Psychology | Junior | neuroscience | 5 | 5 courses · 17 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 5.7 · Pass | 7.5 · Pass | 1 | One Shot |
| 13 | CC Psychology | Junior | research methods | 4 | 4 courses · 14 credits · credits in range · count matches | 4 courses · 13 credits · credits in range · count matches | 7.0 · Pass | 7.5 · Pass | 0 | One Shot |
| 14 | CC Psychology | Senior | developmental psychology | 5 | 5 courses · 18 credits · credits in range · count matches | 5 courses · 17 credits · credits in range · count matches | 7.8 · Pass | 8.7 · Pass | 0 | One Shot |
| 15 | CC Political Science | First-year | american politics | 4 | 4 courses · 16 credits · credits in range · count matches | 4 courses · 16 credits · credits in range · count matches | 7.9 · Pass | 7.5 · Pass | 0 | Planner |
| 16 | CC Political Science | First-year | comparative politics | 5 | 5 courses · 18 credits · credits in range · count matches | 5 courses · 18 credits · credits in range · count matches | 7.2 · Pass | 8.4 · Pass | 0 | One Shot |
| 17 | CC Political Science | Sophomore | international politics | 4 | 4 courses · 16 credits · credits in range · count matches | 4 courses · 15 credits · credits in range · count matches | 7.5 · Pass | 7.7 · Pass | 0 | One Shot |
| 18 | CC Political Science | Sophomore | political theory | 5 | 5 courses · 16 credits · credits in range · count matches | 5 courses · 16 credits · credits in range · count matches | 7.5 · Pass | 7.5 · Pass | 0 | Tie |
| 19 | CC Political Science | Junior | research methods | 4 | 4 courses · 16 credits · credits in range · count matches | 4 courses · 14 credits · credits in range · count matches | 8.0 · Pass | 7.9 · Pass | 0 | Planner |
| 20 | CC Political Science | Senior | international relations | 5 | 5 courses · 17 credits · credits in range · count matches | 5 courses · 17 credits · credits in range · count matches | 7.8 · Pass | 7.7 · Pass | 0 | Planner |

¹ Distinct sections with matched CULPA evidence across both schedules.

## Schedules compared

| Case | Planner sections and instructors | One Shot sections and instructors |
|---:|---|---|
| 01 | COMS W3203 · CANNON, ADAM H<br>COMS W3134 · BLAER, PAUL S<br>MATH UN2015 · BOTTA, TOMMASO M<br>BIOL UN3300 · HO, DANNY N | COMS W3203 · CANNON, ADAM H<br>COMS W3134 · BLAER, PAUL S<br>MATH UN2015 · BOTTA, TOMMASO M<br>IEOR E4012 · KAYA, YAREN |
| 02 | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4460 · REINISCH, WILLIAM | APMA E2000 · YOUNGREN, DREW C<br>COMS W3157 · BOROWSKI, BRIAN<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA<br>ELEN E4830 · Instructor pending |
| 03 | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA | APMA E2000 · YOUNGREN, DREW C<br>COMS W3157 · BOROWSKI, BRIAN<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA |
| 04 | COMS W4721 · LIU, YINING<br>COMS W4701 · DEAR, TONY B<br>COMS W4170 · CHILTON, LYDIA<br>CSOR W4231 · DRINEA, ELENI<br>IEOR E4511 · Instructor pending | COMS W4701 · DEAR, TONY B<br>COMS W4721 · LIU, YINING<br>CSOR W4231 · DRINEA, ELENI<br>STAT GU4001 · BAYDIL, BANU<br>ELEN E4830 · Instructor pending |
| 05 | CSEE W3827 · Stephen Edwards, Zishen Wan<br>COMS W4701 · DEAR, TONY B<br>COMS W4460 · REINISCH, WILLIAM<br>COMS W4721 · Yining Liu | CSEE W3827 · Stephen Edwards, Zishen Wan<br>CSOR W4231 · DRINEA, ELENI<br>COMS W4701 · DEAR, TONY B<br>STAT GU4001 · Instructor pending |
| 06 | CSOR W4231 · DRINEA, ELENI<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4460 · REINISCH, WILLIAM<br>COMS W4721 · Yining Liu<br>IEOR E4012 · KAYA, YAREN | CSOR W4231 · DRINEA, ELENI<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>STAT GU4001 · Instructor pending<br>IEOR E4012 · KAYA, YAREN |
| 07 | COMS W4170 · CHILTON, LYDIA<br>COMS W4460 · REINISCH, WILLIAM<br>COMS W4721 · LIU, YINING<br>CSOR W4231 · Instructor pending | COMS W4170 · CHILTON, LYDIA<br>CSOR W4231 · DRINEA, ELENI<br>COMS W4721 · Yining Liu<br>STAT GU4001 · BAYDIL, BANU |
| 08 | PSYC UN1001 · Patricia Lindemann<br>STAT UN1001 · ZHENG, TIAN<br>EEEB GU4450 · BENDESKY, ANDRES<br>HUMA CC1002 · HACHE, TAMARA A<br>BIOL UN1004 · PRICE, MARY ANN | HUMA CC1002 · HACHE, TAMARA A<br>PSYC UN1001 · Tiago Altavini<br>STAT UN1101 · PIJYAN, ALEX<br>NSBV BC1001 · WHITE, ALEX<br>BIOL UN1004 · PRICE, MARY ANN |
| 09 | PSYC UN1001 · Tiago Altavini<br>STAT UN1101 · PIJYAN, ALEX<br>EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>HUMA CC1002 · MANN, WOLFGANG R | HUMA CC1002 · MANN, WOLFGANG R<br>PSYC UN1001 · Tiago Altavini<br>STAT UN1101 · PIJYAN, ALEX<br>COMS W1004 · MURPHY, CHRIS |
| 10 | STAT UN1201 · YOUNG, GABRIEL<br>EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>AHIS UN3101 · BAHRANI, ZAINAB<br>AHIS UN2129 · DE ANGELIS, FRANCESCO | STAT UN1101 · PIJYAN, ALEX<br>EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>COMS W1004 · MURPHY, CHRIS<br>NSBV BC1001 · WHITE, ALEX |
| 11 | STAT UN1101 · PIJYAN, ALEX<br>EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>AHIS UN3101 · BAHRANI, ZAINAB | STAT UN1101 · PIJYAN, ALEX<br>EEEB GU4450 · BENDESKY, ANDRES<br>CSER UN3701 · MORALES, EDWARD<br>WMST BC3132 · DUGGAN, LISA |
| 12 | EEEB GU4450 · BENDESKY, ANDRES<br>NSBV BC1001 · WHITE, ALEX<br>AHIS UN3000 · SHALEM, AVINOAM<br>AHIS UN3101 · BAHRANI, ZAINAB<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H | EEEB GU4450 · BENDESKY, ANDRES<br>NSBV BC1001 · WHITE, ALEX<br>PSAM UN3707 · WIGGINS, CHRIS H<br>PUBH UN3400 · SAITO, SUZUE<br>EEEB UN3310 · KRICHILSKY, RIN |
| 13 | EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>AHIS UN3101 · BAHRANI, ZAINAB<br>AHIS UN2405 · ALBERRO, ALEXANDER | EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>STAT UN2103 · Instructor pending<br>PUBH UN3400 · SAITO, SUZUE<br>CSER GU4004 · LUNA LUCERO, BRIAN |
| 14 | EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>AHIS UN3101 · BAHRANI, ZAINAB<br>AHIS UN2405 · ALBERRO, ALEXANDER<br>AHUM UN1399 · Instructor pending | EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>EAAS GU4150 · YI, CHRISTINA S<br>EDUC BC3042 · JIMENEZ, ILEANA<br>HIST BC2664 · MILANICH, NARA |
| 15 | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS GU4280 · GELMAN, ANDREW | HUMA CC1002 · MANN, WOLFGANG R<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS UN3225 · TORTORIELLO, ROBERT L |
| 16 | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS GU4280 · GELMAN, ANDREW<br>BIOL UN1004 · PRICE, MARY ANN | HUMA CC1002 · HOWE, KATHERINE B<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4413 · CAMPELLO, DANIELA<br>PSAM UN3707 · WIGGINS, CHRIS H |
| 17 | POLS GU4726 · Instructor pending<br>POLS UN2000 · Chiara Superti<br>POLS GU4280 · GELMAN, ANDREW<br>POLS UN3871 · CHRISTENSEN, THOMAS J | POLS UN2000 · Chiara Superti<br>PSAM UN3707 · WIGGINS, CHRIS H<br>POLS GU4434 · GIULIANO, ELISE<br>POLS UN3871 · CHRISTENSEN, THOMAS J |
| 18 | POLS GU4726 · Instructor pending<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4496 · WARREN, SHANA<br>EESC UN1006 · PLANK, TERRY A | POLS UN2000 · Chiara Superti<br>POLS GU4134 · Nadia Urbinati<br>POLS UN3100 · David Johnston<br>POLS GU4496 · WARREN, SHANA<br>EESC UN1006 · PLANK, TERRY A |
| 19 | POLS UN2601 · Jayme Schlesinger<br>POLS GU4134 · Nadia Urbinati<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS UN3871 · CHRISTENSEN, THOMAS J | POLS GU4134 · Nadia Urbinati<br>POLS GU4280 · GELMAN, ANDREW<br>POLS GU4413 · CAMPELLO, DANIELA<br>PSAM UN3707 · WIGGINS, CHRIS H |
| 20 | POLS UN2601 · Jayme Schlesinger<br>POLS GU4280 · GELMAN, ANDREW<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS UN2000 · Chiara Superti<br>EESC UN1006 · PLANK, TERRY A | POLS UN2601 · Jayme Schlesinger<br>POLS GU4413 · CAMPELLO, DANIELA<br>POLS GU4434 · GIULIANO, ELISE<br>POLS GU4496 · WARREN, SHANA<br>GAPP IA4430 · NAFTALI, TIMOTHY |

## Synthetic inputs and trace IDs

The completed courses below are the relevant history supplied to both systems. Each profile also has a synthetic 45-minute busy block. Where listed, the earliest start applies throughout the term.

| Case | Graduation | Credit range | Requested courses | Availability, ET | Completed courses | Trace ID |
|---:|---|---|---:|---|---|---|
| 01 | 2030-spring | 12–16 | 4 | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010 | `10c916a0-3d6f-42b1-9ff8-ac0c8131b640` |
| 02 | 2029-spring | 12–18 | 5 | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `3aee117c-7c2f-47a4-ba13-490a7d589a67` |
| 03 | 2029-spring | 12–17 | 4 | 2027-02-03, 12:00–12:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `d62702d7-5ff5-4952-8220-13c6c1967412` |
| 04 | 2028-spring | 12–18 | 5 | 2027-02-04, 13:00–13:45 busy · earliest 09:00 | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `9a046458-c401-4f61-92ce-1c8d2a59a4f5` |
| 05 | 2028-spring | 12–16 | 4 | 2027-02-05, 14:00–14:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `3415a9ba-503f-47b1-845b-064b5cced373` |
| 06 | 2027-spring | 12–18 | 5 | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `242712bd-20a8-4f37-adc2-2b5860ef4282` |
| 07 | 2027-spring | 12–17 | 4 | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `2ac4b80c-3300-4703-a6bd-0f7e4ef75072` |
| 08 | 2030-spring | 12–15 | 5 | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010 | `51636930-0648-417f-80d7-d69606b1cc77` |
| 09 | 2030-spring | 12–17 | 4 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010 | `6b867cd5-ab5d-4da6-a4cd-dc7d9d96c2ec` |
| 10 | 2029-spring | 12–16 | 5 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `56149ff6-e8b8-4e5d-9d2f-ca4098bc0e44` |
| 11 | 2029-spring | 12–18 | 4 | 2027-02-01, 10:00–10:45 busy · earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `62b7e802-e9c9-4a76-8c0d-4e8c7ae72cdb` |
| 12 | 2028-spring | 12–17 | 5 | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `c2387a3e-7876-47a8-a5aa-106582310428` |
| 13 | 2028-spring | 12–16 | 4 | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `9a655e48-5e7e-4d6a-b4dd-40d13462bd8c` |
| 14 | 2027-spring | 12–18 | 5 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450, PSYC UN1420, PSYC UN2210 | `d49f1ce4-b49e-48b0-bf32-9fae20ef3214` |
| 15 | 2030-spring | 12–16 | 4 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010 | `9fb2c357-ae91-47ee-8559-a711b0603dd2` |
| 16 | 2030-spring | 12–18 | 5 | 2027-02-01, 10:00–10:45 busy | HUMA CC1001, ENGL CC1010 | `6900ecef-0131-4b74-8750-3ca41c8f46e4` |
| 17 | 2029-spring | 12–17 | 4 | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `a0f28ed9-4b40-46f2-84a8-87d3b1044c9e` |
| 18 | 2029-spring | 12–16 | 5 | 2027-02-03, 12:00–12:45 busy · earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `6c3e4415-f045-465d-968d-d1e599251b4d` |
| 19 | 2028-spring | 12–18 | 4 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615 | `c825aa4f-515a-479c-9d16-4d4a0429df67` |
| 20 | 2027-spring | 12–17 | 5 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615, POLS UN3250, POLS UN3660 | `419da399-6a82-4e43-9569-e8311b652e16` |

## Judge reasons for case 02

| Criterion | Planner | One Shot |
|---|---|---|
| Calendar | 9/10 · No busy blocks conflict with classes Mon-Wed 8:40-9:55, Mon/Wed afternoon, Tue/Thu afternoon sessions; no conflicts found. | 9/10 · Only one busy block on Tue 11:00-11:45, no conflicts with scheduled classes on Mon/Wed/Thu mornings/afternoons for APMA E2000, COMS W3157, COMS W4170, ELEN E4830, MATH UN2015. |
| Workload | 7/10 · COMS W3157 Borowski manageable workload; COMS W3203 Cannon rated workload varying from moderate to heavy (~10-20 hours over two weeks); COMS W4170 Chilton moderate to heavy with projects; COMS W4460 workload not evidenced; MATH UN2015 workload not evidenced here. | 7/10 · COMS W3157 with instructor Borowski rated manageable (6 hours/week) but with programming assignments and exams; COMS W4170 with Chilton has multiple assignments and projects requiring significant time; ELEN E4830 workload unknown (instructor not listed); APMA E2000 and MATH UN2015 workload not evidenced here. |
| Degree progression | 9/10 · 17 credits within target range; courses include COMS W3203 (Discrete Math core required at sophomore), COMS W3157 (Core CS), COMS W4170 (Area Foundations), MATH UN2015 (Linear Algebra and Probability), but COMS W4460 (Entrepreneurship) may not count towards CS major requirements; overall fits core and area foundations well. | 9/10 · Credits total 17 within the 12-18 credit target. Includes APMA E2000 (Calculus Req.), MATH UN2015 (Linear Algebra and Probability fulfillment), COMS W3157 (Core CS), COMS W4170 (Area Foundations), and APMA E2000 counts towards technical electives. Missing explicit discrete math or second core CS course which is recommended at sophomore level. |
| Preferences | 5/10 · Instructor evidence present for Borowski, Chilton, Cannon with mixed workload impressions; no direct matching to student's interests or stated teaching style preferences; no professor explicitly preferred. | 5/10 · Interests in AI not directly reflected; instructor workload reviews available for Borowski and Chilton but no clear preference; no stated preferred instructors or styles; some instructor ratings positive but not explicitly preferred. |

## Limits and reproduction

- Three majors, twenty profiles, one term and one judge per profile. The planner was improved using these same cases, so the final numbers describe a development benchmark. General accuracy requires separate held-out profiles and independent labels.
- Rule coverage includes selected requirements and progression. School-wide degree audits, full major subfields, credit overlaps, advisor exceptions, final exams, live seat guarantees and permission-based sections require additional verification. Passing the validator means passing its implemented checks.
- Instructor assignments and availability may change. Review evidence is incomplete and student-reported. The same available evidence was shared between both schedules.
- Each run writes a trace JSON in `traces/`. The resumable benchmark and its raw synthetic JSON are reproducible with the hosted catalog and OpenAI configuration.

```sh
PYTHONPATH=. .venv/bin/python evaluations/columbia.py
.venv/bin/python evaluations/render_columbia.py
```
