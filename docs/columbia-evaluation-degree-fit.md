# Columbia Schedule Planner evaluation

**20 synthetic profiles across 3 majors** · Spring 2027 · One Shot used `gpt-6-sol` (medium reasoning). The independent blind judge used `gpt-4.1-mini`.

| Outcome | Planner | One Shot |
|---|---:|---:|
| Passed hard validation | 20/20 | 20/20 |
| Won overall | 5 | 11 |
| Mean capped judge score | 7.59 | 7.72 |

Ties: 4. Cases where neither schedule passed: 0.
Identical course lists: 0/20. Identical sections: 0/20. Mean course overlap (shared courses divided by the union): 35%.

| Major | Planner passes | One Shot passes |
|---|---:|---:|
| SEAS CS | 7/7 | 7/7 |
| CC Psychology | 7/7 | 7/7 |
| CC Political Science | 6/6 | 6/6 |

## Method

Each case gives both systems the same term, synthetic completed courses, academic year, planned graduation, subject interest, credit cap and availability. The profiles use alternating synthetic four- and five-course preferences. The planner ran its normal bounded candidate workflow. One Shot received eligible courses from the same catalog, including the student's completed courses as history. It selected one course list. The app matched those courses to sections and the same deterministic validator checked both schedules. The separate judge received sections and evidence with A/B order alternating by case. Generator identities and reasoning were withheld from the judge.

The judge scored calendar fit (30%), workload (25%), degree progression (25%) and preferences (20%). A hard failure caps the score at 4/10 and disqualifies the schedule from winning. A missing planner proposal is an empty schedule for validation and judging, with its search failure recorded separately. The pass rate measures checks implemented in this app. Judge scores measure model preference and hard-check penalties. Independent accuracy labels and graduation certification were outside this run.

The hosted catalog was read from Supabase. Its observation timestamp was `2026-12-02T19:41:51.996132+00:00`. The review lookup considered 77 distinct course/instructor pairs. Providers sometimes returned no exact match, so professor names were supplied from the catalog and unsupported review claims received no evidence. Columbia's program guidance was fetched and shared with both sides.

[SEAS Computer Science](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/) · [Columbia College Psychology](https://bulletin.columbia.edu/columbia-college/departments-instruction/psychology/) · [Columbia College Political Science](https://bulletin.columbia.edu/columbia-college/departments-instruction/political-science/) · [College regulations](https://bulletin.columbia.edu/columbia-college/regulations/)

## Twenty-case scorecard

| Case | Program | Year | Interest | Requested courses | Planner load | One Shot load | Planner | One Shot | Matched instructor sections¹ | Winner |
|---:|---|---|---|---:|---|---|---|---|---:|---|
| 01 | SEAS CS | First-year | discrete mathematics | 4 | 4 courses · 14 credits · credits in range · count matches | 4 courses · 13 credits · credits in range · count matches | 8.0 · Pass | 8.0 · Pass | 2 | Tie |
| 02 | SEAS CS | Sophomore | AI | 5 | 5 courses · 17 credits · credits in range · count matches | 5 courses · 17 credits · credits in range · count matches | 8.4 · Pass | 8.7 · Pass | 3 | One Shot |
| 03 | SEAS CS | Sophomore | design | 4 | 4 courses · 14 credits · credits in range · count matches | 4 courses · 14 credits · credits in range · count matches | 7.8 · Pass | 7.5 · Pass | 3 | Planner |
| 04 | SEAS CS | Junior | machine learning | 5 | 5 courses · 15 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 7.6 · Pass | 7.7 · Pass | 4 | One Shot |
| 05 | SEAS CS | Junior | systems | 4 | 4 courses · 12 credits · credits in range · count matches | 4 courses · 12 credits · credits in range · count matches | 8.5 · Pass | 8.5 · Pass | 1 | Tie |
| 06 | SEAS CS | Senior | algorithms | 5 | 5 courses · 15 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 7.9 · Pass | 8.0 · Pass | 1 | One Shot |
| 07 | SEAS CS | Senior | visualization | 4 | 4 courses · 12 credits · credits in range · count matches | 4 courses · 12 credits · credits in range · count matches | 8.0 · Pass | 7.5 · Pass | 2 | Planner |
| 08 | CC Psychology | First-year | psychology | 5 | 5 courses · 15 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 7.3 · Pass | 8.0 · Pass | 1 | One Shot |
| 09 | CC Psychology | First-year | statistics | 4 | 4 courses · 13 credits · credits in range · count matches | 4 courses · 13 credits · credits in range · count matches | 8.6 · Pass | 8.2 · Pass | 0 | Planner |
| 10 | CC Psychology | Sophomore | cognition | 5 | 5 courses · 16 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 6.5 · Pass | 7.5 · Pass | 1 | One Shot |
| 11 | CC Psychology | Sophomore | social psychology | 4 | 4 courses · 13 credits · credits in range · count matches | 4 courses · 14 credits · credits in range · count matches | 7.2 · Pass | 6.9 · Pass | 0 | Planner |
| 12 | CC Psychology | Junior | neuroscience | 5 | 5 courses · 17 credits · credits in range · count matches | 5 courses · 15 credits · credits in range · count matches | 6.5 · Pass | 7.5 · Pass | 1 | One Shot |
| 13 | CC Psychology | Junior | research methods | 4 | 4 courses · 14 credits · credits in range · count matches | 4 courses · 13 credits · credits in range · count matches | 7.8 · Pass | 8.2 · Pass | 0 | One Shot |
| 14 | CC Psychology | Senior | developmental psychology | 5 | 5 courses · 18 credits · credits in range · count matches | 5 courses · 17 credits · credits in range · count matches | 6.7 · Pass | 7.0 · Pass | 0 | One Shot |
| 15 | CC Political Science | First-year | american politics | 4 | 4 courses · 16 credits · credits in range · count matches | 4 courses · 16 credits · credits in range · count matches | 8.3 · Pass | 8.3 · Pass | 0 | Tie |
| 16 | CC Political Science | First-year | comparative politics | 5 | 5 courses · 18 credits · credits in range · count matches | 5 courses · 18 credits · credits in range · count matches | 7.7 · Pass | 7.9 · Pass | 0 | One Shot |
| 17 | CC Political Science | Sophomore | international politics | 4 | 4 courses · 16 credits · credits in range · count matches | 4 courses · 15 credits · credits in range · count matches | 7.5 · Pass | 7.7 · Pass | 0 | One Shot |
| 18 | CC Political Science | Sophomore | political theory | 5 | 5 courses · 16 credits · credits in range · count matches | 5 courses · 16 credits · credits in range · count matches | 7.7 · Pass | 7.4 · Pass | 0 | Planner |
| 19 | CC Political Science | Junior | research methods | 4 | 4 courses · 16 credits · credits in range · count matches | 4 courses · 14 credits · credits in range · count matches | 7.0 · Pass | 7.0 · Pass | 0 | Tie |
| 20 | CC Political Science | Senior | international relations | 5 | 5 courses · 17 credits · credits in range · count matches | 5 courses · 17 credits · credits in range · count matches | 6.7 · Pass | 6.9 · Pass | 0 | One Shot |

¹ Distinct sections with matched CULPA evidence across both schedules.

## Schedules compared

| Case | Planner sections and instructors | One Shot sections and instructors |
|---:|---|---|
| 01 | COMS W3203 · CANNON, ADAM H<br>COMS W3134 · BLAER, PAUL S<br>MATH UN2015 · BOTTA, TOMMASO M<br>BMEN E3920 · HECKELMAN, LAUREN N | COMS W3203 · CANNON, ADAM H<br>COMS W3134 · BLAER, PAUL S<br>MATH UN2015 · BOTTA, TOMMASO M<br>IEOR E4012 · KAYA, YAREN |
| 02 | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4460 · REINISCH, WILLIAM | APMA E2000 · YOUNGREN, DREW C<br>COMS W3157 · BOROWSKI, BRIAN<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA<br>ELEN E4830 · Instructor pending |
| 03 | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA | APMA E2000 · YOUNGREN, DREW C<br>COMS W3157 · BOROWSKI, BRIAN<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA |
| 04 | COMS W4701 · DEAR, TONY B<br>COMS W4721 · LIU, YINING<br>COMS W4170 · CHILTON, LYDIA<br>CSOR W4231 · DRINEA, ELENI<br>IEOR E4511 · Instructor pending | COMS W4701 · DEAR, TONY B<br>COMS W4721 · LIU, YINING<br>CSOR W4231 · DRINEA, ELENI<br>STAT GU4001 · BAYDIL, BANU<br>ELEN E4830 · Instructor pending |
| 05 | CSEE W3827 · Stephen Edwards, Zishen Wan<br>COMS W4701 · DEAR, TONY B<br>COMS W4460 · REINISCH, WILLIAM<br>COMS W4721 · Yining Liu | CSEE W3827 · Stephen Edwards, Zishen Wan<br>CSOR W4231 · DRINEA, ELENI<br>COMS W4701 · DEAR, TONY B<br>STAT GU4001 · Instructor pending |
| 06 | PSAM UN3707 · WIGGINS, CHRIS H<br>CSOR W4231 · DRINEA, ELENI<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4460 · REINISCH, WILLIAM<br>COMS W4721 · Yining Liu | CSOR W4231 · DRINEA, ELENI<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>STAT GU4001 · Instructor pending<br>IEOR E4012 · KAYA, YAREN |
| 07 | COMS W4170 · CHILTON, LYDIA<br>COMS W4460 · REINISCH, WILLIAM<br>COMS W4721 · LIU, YINING<br>CSOR W4231 · Instructor pending | COMS W4170 · CHILTON, LYDIA<br>CSOR W4231 · DRINEA, ELENI<br>COMS W4721 · Yining Liu<br>STAT GU4001 · BAYDIL, BANU |
| 08 | PSYC UN1001 · Tiago Altavini<br>STAT UN1001 · ZHENG, TIAN<br>HUMA CC1002 · HOWE, KATHERINE B<br>PSYC BC2129 · Instructor pending<br>BIOL UN1004 · PRICE, MARY ANN | HUMA CC1002 · HACHE, TAMARA A<br>PSYC UN1001 · Tiago Altavini<br>STAT UN1101 · PIJYAN, ALEX<br>NSBV BC1001 · WHITE, ALEX<br>BIOL UN1004 · PRICE, MARY ANN |
| 09 | STAT UN1201 · YOUNG, GABRIEL<br>PSYC UN1001 · Tiago Altavini<br>HUMA CC1002 · MANN, WOLFGANG R<br>EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA | HUMA CC1002 · MANN, WOLFGANG R<br>PSYC UN1001 · Tiago Altavini<br>STAT UN1101 · PIJYAN, ALEX<br>COMS W1004 · MURPHY, CHRIS |
| 10 | STAT UN1201 · YOUNG, GABRIEL<br>EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>AHIS UN3101 · BAHRANI, ZAINAB<br>AHIS UN2129 · DE ANGELIS, FRANCESCO | STAT UN1101 · PIJYAN, ALEX<br>EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>COMS W1004 · MURPHY, CHRIS<br>NSBV BC1001 · WHITE, ALEX |
| 11 | STAT UN1101 · PIJYAN, ALEX<br>EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>AHIS UN3101 · BAHRANI, ZAINAB | STAT UN1101 · PIJYAN, ALEX<br>EEEB GU4450 · BENDESKY, ANDRES<br>CSER UN3701 · MORALES, EDWARD<br>WMST BC3132 · DUGGAN, LISA |
| 12 | NSBV BC1001 · WHITE, ALEX<br>EEEB GU4450 · BENDESKY, ANDRES<br>AHIS UN3000 · SHALEM, AVINOAM<br>AHIS UN3101 · BAHRANI, ZAINAB<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H | EEEB GU4450 · BENDESKY, ANDRES<br>NSBV BC1001 · WHITE, ALEX<br>PSAM UN3707 · WIGGINS, CHRIS H<br>PUBH UN3400 · SAITO, SUZUE<br>EEEB UN3310 · KRICHILSKY, RIN |
| 13 | EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>AHIS UN3101 · BAHRANI, ZAINAB<br>AHIS UN2405 · ALBERRO, ALEXANDER | EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>STAT UN2103 · Instructor pending<br>PUBH UN3400 · SAITO, SUZUE<br>CSER GU4004 · LUNA LUCERO, BRIAN |
| 14 | PSYC BC2129 · Instructor pending<br>EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>AHIS UN3101 · BAHRANI, ZAINAB<br>AHIS UN2405 · ALBERRO, ALEXANDER<br>AHUM UN1399 · Instructor pending | EEEB GU4370 · MORALES JIMENEZ, ALBA LUCIA<br>PSYC BC2129 · Instructor pending<br>EAAS GU4150 · YI, CHRISTINA S<br>EDUC BC3042 · JIMENEZ, ILEANA<br>HIST BC2664 · MILANICH, NARA |
| 15 | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>HUMA CC1002 · MANN, WOLFGANG R<br>POLS GU4722 · LEAVITT, THOMAS | HUMA CC1002 · MANN, WOLFGANG R<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS UN3225 · TORTORIELLO, ROBERT L |
| 16 | POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>HUMA CC1002 · MANN, WOLFGANG R<br>POLS GU4722 · LEAVITT, THOMAS<br>BIOL UN1004 · PRICE, MARY ANN | HUMA CC1002 · HOWE, KATHERINE B<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>POLS GU4413 · CAMPELLO, DANIELA<br>PSAM UN3707 · WIGGINS, CHRIS H |
| 17 | POLS GU4726 · Instructor pending<br>POLS UN2000 · Chiara Superti<br>POLS GU4280 · GELMAN, ANDREW<br>POLS UN3871 · CHRISTENSEN, THOMAS J | POLS UN2000 · Chiara Superti<br>PSAM UN3707 · WIGGINS, CHRIS H<br>POLS GU4434 · GIULIANO, ELISE<br>POLS UN3871 · CHRISTENSEN, THOMAS J |
| 18 | ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>MECE E1008 · Instructor pending | POLS UN2000 · Chiara Superti<br>POLS GU4134 · Nadia Urbinati<br>POLS UN3100 · David Johnston<br>POLS GU4496 · WARREN, SHANA<br>EESC UN1006 · PLANK, TERRY A |
| 19 | POLS UN2601 · Jayme Schlesinger<br>POLS GU4134 · Nadia Urbinati<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS UN3871 · CHRISTENSEN, THOMAS J | POLS GU4134 · Nadia Urbinati<br>POLS GU4280 · GELMAN, ANDREW<br>POLS GU4413 · CAMPELLO, DANIELA<br>PSAM UN3707 · WIGGINS, CHRIS H |
| 20 | POLS UN2601 · Jayme Schlesinger<br>POLS GU4280 · GELMAN, ANDREW<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS UN2000 · Chiara Superti<br>EESC UN1006 · PLANK, TERRY A | POLS UN2601 · Jayme Schlesinger<br>POLS GU4413 · CAMPELLO, DANIELA<br>POLS GU4434 · GIULIANO, ELISE<br>POLS GU4496 · WARREN, SHANA<br>GAPP IA4430 · NAFTALI, TIMOTHY |

## Synthetic inputs and trace IDs

The completed courses below are the relevant history supplied to both systems. Each profile also has a synthetic 45-minute busy block. Where listed, the earliest start applies throughout the term.

| Case | Graduation | Credit range | Requested courses | Availability, ET | Completed courses | Trace ID |
|---:|---|---|---:|---|---|---|
| 01 | 2030-spring | 12–16 | 4 | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010 | `ca18c323-b1b5-47fa-a173-3620dba12936` |
| 02 | 2029-spring | 12–18 | 5 | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `25da71d7-592f-465d-8b13-6c6202f42ee1` |
| 03 | 2029-spring | 12–17 | 4 | 2027-02-03, 12:00–12:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `2b540525-fd84-41ed-96ee-5dc22482273f` |
| 04 | 2028-spring | 12–18 | 5 | 2027-02-04, 13:00–13:45 busy · earliest 09:00 | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `af10fac5-f659-4329-ab17-20920c3e57b5` |
| 05 | 2028-spring | 12–16 | 4 | 2027-02-05, 14:00–14:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `8efac1b5-4990-491e-b804-dafc387e0946` |
| 06 | 2027-spring | 12–18 | 5 | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `568807d7-ccf1-4e32-9aba-6e71b8fdec4f` |
| 07 | 2027-spring | 12–17 | 4 | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `1e8e9645-9fd7-4935-8a42-f174f282563b` |
| 08 | 2030-spring | 12–15 | 5 | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010 | `f1cf57d3-ee66-4933-896f-4b0d6272b625` |
| 09 | 2030-spring | 12–17 | 4 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010 | `7fa21592-4d4d-48e8-be8c-b548053ce0eb` |
| 10 | 2029-spring | 12–16 | 5 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `2d4fa766-e93e-49e9-a72a-43827a3203aa` |
| 11 | 2029-spring | 12–18 | 4 | 2027-02-01, 10:00–10:45 busy · earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `e5f23c66-7f3f-496f-bd53-5c3a955e9391` |
| 12 | 2028-spring | 12–17 | 5 | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `b368687e-f9ff-4271-902f-cbca7a23d471` |
| 13 | 2028-spring | 12–16 | 4 | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `467aa66a-a67c-4189-83e7-bec92dbda2cf` |
| 14 | 2027-spring | 12–18 | 5 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450, PSYC UN1420, PSYC UN2210 | `b0a14520-1cd7-4eeb-806d-e655a79d3a38` |
| 15 | 2030-spring | 12–16 | 4 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010 | `23d6a6d1-f9e3-44c5-929b-add80024f7ef` |
| 16 | 2030-spring | 12–18 | 5 | 2027-02-01, 10:00–10:45 busy | HUMA CC1001, ENGL CC1010 | `49d208f3-c0ea-4bb1-9e4f-5bcaca75f5ca` |
| 17 | 2029-spring | 12–17 | 4 | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `b91a71ac-a742-4547-b230-8e5d3db76af8` |
| 18 | 2029-spring | 12–16 | 5 | 2027-02-03, 12:00–12:45 busy · earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `a6bc70df-44a9-4d6d-b307-473fd99c02a4` |
| 19 | 2028-spring | 12–18 | 4 | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615 | `44562c15-0850-4bdd-ad74-6756a8303326` |
| 20 | 2027-spring | 12–17 | 5 | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615, POLS UN3250, POLS UN3660 | `a4bac58a-0534-4006-aabd-39163dcd7d5b` |

## Judge reasons for case 02

| Criterion | Planner | One Shot |
|---|---|---|
| Calendar | 10/10 · Schedule B has no conflict with busy block on Tuesday 11:00-11:45; none of schedule B courses meet then. No internal conflicts among courses in schedule B. | 10/10 · Schedule A has no conflict with the single busy block on Tuesday 11:00-11:45; no courses meet at that time. Meeting days and times do not overlap within schedule A. |
| Workload | 7/10 · COMS W3203 with Adam Cannon reported as having an extremely heavy workload in multiple reviews. COMS W3157 workload is manageable. COMS W4170 workload consistent with prior reports. COMS W4460 and MATH UN2015 have no workload evidence provided, so total workload estimate uncertain with some possibly heavy courses. | 8/10 · COMS W3157 workload is moderately demanding but manageable. COMS W4170 requires consistent weekly assignments plus projects per student reports. ELEN E4830 has no workload evidence available. APMA E2000 and MATH UN2015 have standard workloads expected. Missing specific workload coverage for ELEN E4830. |
| Degree progression | 9/10 · Schedule B includes MATH UN2015 (Linear Algebra and Probability/Statistics, due this year), COMS W3157 and COMS W3203 (both CS core courses due this year), COMS W4170 (Area Foundation), and COMS W4460 (CS elective). This aligns well with degree progress at sophomore year for 17 credits total. | 9/10 · Schedule A includes APMA E2000 (Calculus requirement), MATH UN2015 (Linear Algebra and Probability/Statistics both due this year), COMS W3157 (CS Core due this year), and COMS W4170 (Area Foundation). ELEN E4830 counts as a general technical elective, not required this year. Total 17 credits, exceeding target but within school limit. |
| Preferences | 7/10 · No specific preferences declared. Instructor evidence includes mixed to negative reviews of Adam Cannon (COMS W3203) workload and teaching. Other instructors (Borowski, Chilton) rated more positively. No direct AI interest alignment in courses offered. | 7/10 · No stated professor or teaching style preferences. Instructor evidence rates Brian Borowski (COMS W3157) highly with manageable workload, Lydia Chilton (COMS W4170) approachable but with medium workload. ELEN E4830 instructor unknown. No AI-specific preferences matched in courses chosen. |

## Limits and reproduction

- Three majors, twenty profiles, one term and one judge per profile. The planner was improved using these same cases, so the final numbers describe a development benchmark. General accuracy requires separate held-out profiles and independent labels.
- Rule coverage includes selected requirements and progression. School-wide degree audits, full major subfields, credit overlaps, advisor exceptions, final exams, live seat guarantees and permission-based sections require additional verification. Passing the validator means passing its implemented checks.
- Instructor assignments and availability may change. Review evidence is incomplete and student-reported. The same available evidence was shared between both schedules.
- Each run writes a trace JSON in `traces/`. The resumable benchmark and its raw synthetic JSON are reproducible with the hosted catalog and OpenAI configuration.

```sh
PYTHONPATH=. .venv/bin/python evaluations/columbia.py
.venv/bin/python evaluations/render_columbia.py
```
