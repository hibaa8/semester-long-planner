# Columbia Schedule Planner evaluation

**20 synthetic profiles across 3 majors** · Spring 2027 · `gpt-4.1-mini` for One Shot and the independent blind judge.

| Outcome | Planner | One Shot |
|---|---:|---:|
| Passed all implemented hard checks | 20/20 | 0/20 |
| Won overall | 20 | 0 |
| Mean capped judge score | 6.71 | 3.98 |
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

Each case gives both systems the same term, synthetic completed courses, academic year, planned graduation, subject interest, credit cap and availability. These stored cases did not specify a course count. The planner ran its normal bounded candidate workflow. One Shot received the same frozen section pool and made one proposal. The same deterministic validator checked both results. The separate judge received sections and evidence as randomly ordered A/B, with generator identities and reasoning omitted.

The judge scored calendar fit (30%), workload (25%), degree progression (25%) and preferences (20%). A hard failure caps the score at 4/10 and disqualifies the schedule from winning. A missing planner proposal is an empty schedule for validation and judging, with its search failure recorded separately. The pass rate measures checks implemented in this app. Judge scores measure model preference and hard-check penalties. Independent accuracy labels and graduation certification were outside this run.

The hosted catalog was read from Supabase. Its observation timestamp was `2026-12-02T19:41:51.996132+00:00`. The review lookup considered 55 distinct course/instructor pairs. Providers sometimes returned no exact match, so professor names were supplied from the catalog and unsupported review claims received no evidence. Columbia's program guidance was fetched and shared with both sides.

[SEAS Computer Science](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/) · [Columbia College Psychology](https://bulletin.columbia.edu/columbia-college/departments-instruction/psychology/) · [Columbia College Political Science](https://bulletin.columbia.edu/columbia-college/departments-instruction/political-science/) · [College regulations](https://bulletin.columbia.edu/columbia-college/regulations/)

## Twenty-case scorecard

| Case | Program | Year | Interest | Preferred courses | Planner load | One Shot load | Planner | One Shot | Matched instructor sections¹ | Winner |
|---:|---|---|---|---:|---|---|---|---|---:|---|
| 01 | SEAS CS | First-year | discrete mathematics | — | 5 courses · 16 credits · credits in range; count not specified | 5 courses · 16 credits · credits in range; count not specified | 5.8 · Pass | 4.0 · already completed, calendar conflict, prereq unknown, prereq unmet | 1 | Planner |
| 02 | SEAS CS | Sophomore | AI | — | 5 courses · 17 credits · credits in range; count not specified | 4 courses · 14 credits · credits in range; count not specified | 7.8 · Pass | 4.0 · already completed | 3 | Planner |
| 03 | SEAS CS | Sophomore | design | — | 5 courses · 17 credits · credits in range; count not specified | 5 courses · 17 credits · credits in range; count not specified | 8.3 · Pass | 4.0 · already completed, prereq unknown, section time conflict | 3 | Planner |
| 04 | SEAS CS | Junior | machine learning | — | 5 courses · 15 credits · credits in range; count not specified | 4 courses · 13 credits · credits in range; count not specified | 8.8 · Pass | 4.0 · already completed, calendar conflict, hard constraint violation | 2 | Planner |
| 05 | SEAS CS | Junior | systems | — | 5 courses · 16 credits · credits in range; count not specified | 4 courses · 13 credits · credits in range; count not specified | 7.3 · Pass | 4.0 · already completed, prereq unknown, section time conflict | 2 | Planner |
| 06 | SEAS CS | Senior | algorithms | — | 5 courses · 14 credits · credits in range; count not specified | 6 courses · 20 credits · credits out of range; count not specified | 7.9 · Pass | 4.0 · already completed, credits out of range, section time conflict | 3 | Planner |
| 07 | SEAS CS | Senior | visualization | — | 5 courses · 14 credits · credits in range; count not specified | 4 courses · 12 credits · credits in range; count not specified | 7.8 · Pass | 4.0 · prereq unknown | 1 | Planner |
| 08 | CC Psychology | First-year | psychology | — | 4 courses · 12 credits · credits in range; count not specified | 3 courses · 11 credits · credits out of range; count not specified | 7.2 · Pass | 4.0 · section not offered | 0 | Planner |
| 09 | CC Psychology | First-year | statistics | — | 4 courses · 13 credits · credits in range; count not specified | 3 courses · 11 credits · credits out of range; count not specified | 6.5 · Pass | 3.5 · section not offered | 0 | Planner |
| 10 | CC Psychology | Sophomore | cognition | — | 4 courses · 14 credits · credits in range; count not specified | 4 courses · 12 credits · credits in range; count not specified | 4.8 · Pass | 4.0 · section not offered | 0 | Planner |
| 11 | CC Psychology | Sophomore | social psychology | — | 4 courses · 14 credits · credits in range; count not specified | 4 courses · 16 credits · credits in range; count not specified | 6.2 · Pass | 4.0 · section not offered | 0 | Planner |
| 12 | CC Psychology | Junior | neuroscience | — | 5 courses · 15 credits · credits in range; count not specified | 4 courses · 16 credits · credits in range; count not specified | 5.8 · Pass | 4.0 · section not offered | 0 | Planner |
| 13 | CC Psychology | Junior | research methods | — | 5 courses · 15 credits · credits in range; count not specified | 4 courses · 16 credits · credits in range; count not specified | 5.1 · Pass | 4.0 · section not offered | 0 | Planner |
| 14 | CC Psychology | Senior | developmental psychology | — | 5 courses · 15 credits · credits in range; count not specified | 4 courses · 15 credits · credits in range; count not specified | 5.6 · Pass | 4.0 · section not offered | 0 | Planner |
| 15 | CC Political Science | First-year | american politics | — | 4 courses · 15 credits · credits in range; count not specified | 3 courses · 12 credits · credits in range; count not specified | 7.2 · Pass | 4.0 · prereq unknown | 0 | Planner |
| 16 | CC Political Science | First-year | comparative politics | — | 4 courses · 15 credits · credits in range; count not specified | 2 courses · 8 credits · credits out of range; count not specified | 6.8 · Pass | 4.0 · credits out of range, prereq unknown | 0 | Planner |
| 17 | CC Political Science | Sophomore | international politics | — | 4 courses · 14 credits · credits in range; count not specified | 3 courses · 12 credits · credits in range; count not specified | 7.4 · Pass | 4.0 · calendar conflict, instructor permission unverified, section time conflict | 0 | Planner |
| 18 | CC Political Science | Sophomore | political theory | — | 4 courses · 15 credits · credits in range; count not specified | 2 courses · 8 credits · credits out of range; count not specified | 6.8 · Pass | 4.0 · credits out of range, prereq unknown | 0 | Planner |
| 19 | CC Political Science | Junior | research methods | — | 5 courses · 15 credits · credits in range; count not specified | 5 courses · 20 credits · credits out of range; count not specified | 5.1 · Pass | 4.0 · credits out of range, instructor permission unverified, prereq unknown, school credit limit | 0 | Planner |
| 20 | CC Political Science | Senior | international relations | — | 5 courses · 15 credits · credits in range; count not specified | 3 courses · 12 credits · credits in range; count not specified | 5.9 · Pass | 4.0 · instructor permission unverified | 0 | Planner |

¹ Distinct sections with matched CULPA evidence across both schedules.

## Schedules compared

| Case | Planner sections and instructors | One Shot sections and instructors |
|---:|---|---|
| 01 | COMS W3203 · CANNON, ADAM H<br>COMS W3134 · BLAER, PAUL S<br>MATH UN2015 · BOTTA, TOMMASO M<br>STAT GU4221 · WU, RONGNING<br>STAT GU4261 · EL BARMI, HAMMOU | COMS W3203 · CANNON, ADAM H<br>MATH UN2010 · CASTRONOVO, MARCO<br>MATH UN1102 · Lindsay Piechnik<br>COMS W1004 · MURPHY, CHRIS<br>COMS W4170 · CHILTON, LYDIA |
| 02 | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA<br>STAT GU4001 · BAYDIL, BANU | COMS W3134 · BLAER, PAUL S<br>COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M |
| 03 | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2015 · BOTTA, TOMMASO M<br>COMS W4170 · CHILTON, LYDIA<br>STAT GU4001 · BAYDIL, BANU | COMS W3134 · BLAER, PAUL S<br>COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>MATH UN2010 · CASTRONOVO, MARCO<br>STAT GU4001 · BAYDIL, BANU |
| 04 | COMS W4721 · LIU, YINING<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4701 · DEAR, TONY B<br>STAT GU4001 · Instructor pending<br>STAT GU4261 · EL BARMI, HAMMOU | COMS W3157 · BOROWSKI, BRIAN<br>COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>CSEE W3827 · Stephen Edwards, Zishen Wan |
| 05 | COMS W4721 · Yining Liu<br>CSEE W3827 · Stephen Edwards, Zishen Wan<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris<br>STAT GU4001 · Instructor pending<br>STAT GU4221 · WU, RONGNING | COMS W3157 · BOROWSKI, BRIAN<br>COMS W4170 · CHILTON, LYDIA<br>CSEE W3827 · Stephen Edwards, Zishen Wan<br>CSEE W4121 · Ricardo Miotto |
| 06 | COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>MATH BC2001 · MCDUFF, DUSA<br>MATH UN1003 · Instructor pending<br>MATH UN1205 · WANG, MU-TAO | COMS W3157 · BOROWSKI, BRIAN<br>COMS W3203 · CANNON, ADAM H<br>CSEE W3827 · Stephen Edwards, Zishen Wan<br>MATH UN2015 · BOTTA, TOMMASO M<br>STAT GU4001 · BAYDIL, BANU<br>COMS W4170 · CHILTON, LYDIA |
| 07 | COMS W4170 · CHILTON, LYDIA<br>COMS W4721 · Yining Liu<br>MATH BC2001 · MCDUFF, DUSA<br>MATH UN1003 · Instructor pending<br>MATH UN1205 · WANG, MU-TAO | COMS W4170 · CHILTON, LYDIA<br>COMS W4172 · FEINER, STEVEN K<br>COMS W4721 · LIU, YINING<br>MATH UN2010 · CASTRONOVO, MARCO |
| 08 | PSYC UN1001 · Tiago Altavini<br>STAT UN1001 · ZHENG, TIAN<br>STAT UN1101 · PIJYAN, ALEX<br>STAT UN1201 · YOUNG, GABRIEL | PSYC UN1001 · Patricia Lindemann<br>PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN1450 · OCHSNER, KEVIN |
| 09 | STAT GU4001 · Instructor pending<br>PSYC UN1001 · Tiago Altavini<br>STAT UN1001 · ZHENG, TIAN<br>AMST UN3941 · COHEN, JEAN L | PSYC UN1001 · Patricia Lindemann<br>PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN1450 · OCHSNER, KEVIN |
| 10 | STAT UN1101 · PIJYAN, ALEX<br>STAT UN1201 · YOUNG, GABRIEL<br>AMST UN3941 · COHEN, JEAN L<br>ANTH BC3872 · Camilla Sturm, Elizabeth Green, J.C. Salyer, Paige West | PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN1450 · OCHSNER, KEVIN<br>PSYC UN2280 · Danruo Zhong<br>MATH BC2001 · MCDUFF, DUSA |
| 11 | STAT UN1101 · PIJYAN, ALEX<br>STAT UN1201 · YOUNG, GABRIEL<br>AMST UN3941 · COHEN, JEAN L<br>ANTH BC3872 · Camilla Sturm, Elizabeth Green, J.C. Salyer, Paige West | PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN1450 · OCHSNER, KEVIN<br>PSYC UN3620 · Hannah Hoch<br>PSYC UN3623 · COHEN, JEFFREY M |
| 12 | ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN2005 · MORRIS, ROSALIND<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN1450 · OCHSNER, KEVIN<br>PSYC UN3620 · Hannah Hoch<br>PSYC UN3623 · COHEN, JEFFREY M |
| 13 | ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN2005 · MORRIS, ROSALIND<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN1450 · OCHSNER, KEVIN<br>PSYC UN3620 · Hannah Hoch<br>PSYC UN3623 · COHEN, JEFFREY M |
| 14 | ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | PSYC UN3620 · Hannah Hoch<br>PSYC UN1610 · BALDASSANO, CHRISTOPHER<br>PSYC UN2280 · Danruo Zhong<br>PSYC UN3623 · Usha Barahmand |
| 15 | POLS GU4726 · Instructor pending<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>PSAM UN3707 · WIGGINS, CHRIS H | POLS UN2000 · Chiara Superti<br>POLS GU4280 · GELMAN, ANDREW<br>POLS GU4712 · Abdullah Aydogan |
| 16 | POLS GU4726 · Instructor pending<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>PSAM UN3707 · WIGGINS, CHRIS H | POLS UN2000 · Chiara Superti<br>POLS GU4712 · Abdullah Aydogan |
| 17 | POLS GU4722 · LEAVITT, THOMAS<br>POLS UN2000 · Chiara Superti<br>PSAM UN3707 · WIGGINS, CHRIS H<br>ANTH UN1002 · BEN-YEHOYADA, NAOR H | POLS UN2601 · Jayme Schlesinger<br>POLS GU4722 · LEAVITT, THOMAS<br>POLS UN3961 · CARNEGIE, ALLISON J |
| 18 | POLS GU4722 · LEAVITT, THOMAS<br>POLS UN2000 · Chiara Superti<br>POLS UN2601 · Jayme Schlesinger<br>ANTH UN2000 · GOVINDRAJAN, RADHIKA | POLS UN2000 · Chiara Superti<br>POLS GU4712 · Abdullah Aydogan |
| 19 | ANTH UN1002 · BEN-YEHOYADA, NAOR H<br>ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | POLS UN2000 · Chiara Superti<br>POLS GU4712 · Abdullah Aydogan<br>POLS UN3911 · KIMBA, MAYAKI SALEY T<br>POLS UN3951 · KADIOGLU, AYSE<br>POLS UN3961 · CARNEGIE, ALLISON J |
| 20 | ANTH UN2000 · GOVINDRAJAN, RADHIKA<br>ANTH UN2005 · MORRIS, ROSALIND<br>ANTH UN3939 · IVY, MARILYN<br>MATH BC2001 · MCDUFF, DUSA<br>MATH GU4200 · Justin Clarke-Doane, Michael Harris | POLS UN2000 · Chiara Superti<br>POLS UN3961 · CARNEGIE, ALLISON J<br>POLS UN3911 · KIMBA, MAYAKI SALEY T |

## Synthetic inputs and trace IDs

The completed courses below are the relevant history supplied to both systems. Each profile also has a synthetic 45-minute busy block. Where listed, the earliest start applies throughout the term.

| Case | Graduation | Credit range | Preferred courses | Availability, ET | Selected history | Trace ID |
|---:|---|---|---:|---|---|---|
| 01 | 2030-spring | 12–16 | — | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010 | `8d506531-a827-485b-9850-caa5008aeb22` |
| 02 | 2029-spring | 12–18 | — | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `939e864e-1996-47e7-ba8d-ed6ad7b44336` |
| 03 | 2029-spring | 12–17 | — | 2027-02-03, 12:00–12:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102 | `1e1c9a8e-063b-4e08-ba0c-0b28c48ffdb3` |
| 04 | 2028-spring | 12–18 | — | 2027-02-04, 13:00–13:45 busy; earliest 09:00 | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `68b5bdf4-c8f2-411a-8601-e690ad519bec` |
| 05 | 2028-spring | 12–16 | — | 2027-02-05, 14:00–14:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000 | `3c5f5b7c-7583-4286-8518-e72f51003e62` |
| 06 | 2027-spring | 12–18 | — | 2027-02-01, 10:00–10:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `1a92b058-5602-4f71-9626-0de5185ec2db` |
| 07 | 2027-spring | 12–17 | — | 2027-02-02, 11:00–11:45 busy | COMS W1004, MATH UN1101, ENGL CC1010, COMS W3134, ENGI E1006, MATH UN1102, COMS W3157, COMS W3203, MATH UN2015, APMA E2000, COMS W3261, CSEE W3827, COMS W4701 | `55e0064b-ca74-48d1-9b32-39c8de032a37` |
| 08 | 2030-spring | 12–15 | — | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010 | `bd80ce8d-547c-437f-9587-86fda4048e58` |
| 09 | 2030-spring | 12–17 | — | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010 | `af4e1d1e-40d3-440c-ad8b-f96f5576acac` |
| 10 | 2029-spring | 12–16 | — | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `c18069ee-8b37-4b81-846e-52ffc7422f40` |
| 11 | 2029-spring | 12–18 | — | 2027-02-01, 10:00–10:45 busy; earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001 | `fada1479-a88d-4980-ab07-fe7c917a9f17` |
| 12 | 2028-spring | 12–17 | — | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `09344977-da54-4ed6-8a9a-5cf30d8b4314` |
| 13 | 2028-spring | 12–16 | — | 2027-02-03, 12:00–12:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450 | `17e5fd5a-0ee6-4ee6-8567-c2eafe6a620b` |
| 14 | 2027-spring | 12–18 | — | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, PSYC UN1001, PSYC UN1610, PSYC UN2235, PSYC UN2630, PSYC UN2450, PSYC UN1420, PSYC UN2210 | `53c5922e-6c89-42d5-873e-6290198cdc6e` |
| 15 | 2030-spring | 12–16 | — | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010 | `2d92afe5-3244-4f7f-9ecd-d0f3c9c7064a` |
| 16 | 2030-spring | 12–18 | — | 2027-02-01, 10:00–10:45 busy | HUMA CC1001, ENGL CC1010 | `c9899d33-323a-4be6-a0b7-c1a3e58e8ed2` |
| 17 | 2029-spring | 12–17 | — | 2027-02-02, 11:00–11:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `1be3cc84-9ff4-4278-bfc6-a0f51688aadc` |
| 18 | 2029-spring | 12–16 | — | 2027-02-03, 12:00–12:45 busy; earliest 09:00 | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101 | `b4657fe7-4d2c-4554-81c8-0129b7e1a8e5` |
| 19 | 2028-spring | 12–18 | — | 2027-02-04, 13:00–13:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615 | `b55b2baa-54a9-4991-aba3-67585ff2e1cf` |
| 20 | 2027-spring | 12–17 | — | 2027-02-05, 14:00–14:45 busy | HUMA CC1001, ENGL CC1010, HUMA CC1002, COCI CC1101, COCI CC1102, POLS UN2201, STAT UN1101, POLS UN2501, POLS UN3706, POLS UN3615, POLS UN3250, POLS UN3660 | `69afa230-4856-424d-bcc5-e839eed6e3d3` |

## Judge reasons for case 02

| Criterion | Planner | One Shot |
|---|---|---|
| Calendar | 8/10 · Schedule A includes courses mostly in evenings or mid-mornings (COMS W3157 M/W 17:40-18:55; COMS W3203 T/Th 08:40-09:55; STAT GU4001 M/W 14:40-15:55; COMS W4170 M/W 16:10-17:25; MATH UN2015 T/Th 13:10-14:25). The single busy block on Tuesday 11:00-11:45 does not conflict with these times. | 5/10 · Schedule B has classes on Mon/Wed 14:40-15:55 (COMS W3134), Mon/Wed 17:40-18:55 (COMS W3157), Tue/Thu 08:40-09:55 (COMS W3203), and Tue/Thu 13:10-14:25 (MATH UN2015). The Monday 14:40-15:55 time overlaps with the student's busy block on Tuesday 11:00-11:45, so no direct conflict. However, the Monday-Wednesday split with three different time slots is less optimal coverage than schedule A. |
| Workload | 8/10 · Total 17 credits is above the target 16 credits but below the 21 credit maximum. Workload per course is moderately demanding but manageable: COMS W3157 has a known workload with programming labs; COMS W4170 has regular assignments and projects but instructor is rated positively with moderate workload; STAT GU4001 has lower ratings and appears less engaging but with manageable work; MATH UN2015 has no heavy workload indications. Overall, workload is reasonable but somewhat high. | 7/10 · Total 14 credits which is within target but lower than Schedule A; workload of COMS W3134 (Data Structures) has manageable but somewhat dry workload reported. COMS W3157 is consistent with reports in Schedule A. Overall workload is moderate. |
| Degree progression | 9/10 · Courses fit well with CS major sophomore recommended sequence: COMS W3157 (Advanced Programming, 4 credits, core course), COMS W3203 (Discrete Mathematics, 4 credits, core), MATH UN2015 (Linear Algebra and Probability, 3 credits, satisfies Linear Algebra and Probability requirements), and STAT GU4001 (3 credits, also satisfies Probability/Statistics requirement). The schedule aligns with Columbia's CS major progression and credit targets. | 1/10 · Failed hard checks: ALREADY_COMPLETED |
| Preferences | 6/10 · Preference to AI interest is not strongly addressed. COMS W4170 (User Interface Design) is engaging and well-rated but not AI-focused. Instructor Lydia Chilton is positively reviewed for teaching style, improving preference score. No AI-specific faculty or topics included. | 6/10 · Brian Borowski teaching COMS W3157 is well rated and approachable. Paul Blaer (COMS W3134) has no specific preference impact since course already completed. No AI-specific courses or instructors included. |

## Limits and reproduction

- Three majors, twenty profiles, one term and one judge per profile. The planner was improved using these same cases, so the final numbers describe a development benchmark. General accuracy requires separate held-out profiles and independent labels.
- Rule coverage includes selected requirements and progression. School-wide degree audits, full major subfields, credit overlaps, advisor exceptions, final exams, live seat guarantees and permission-based sections require additional verification. Passing the validator means passing its implemented checks.
- Instructor assignments and availability may change. Review evidence is incomplete and student-reported. The same available evidence was shared between both schedules.
- Each run writes a trace JSON in `traces/`. The resumable benchmark and its raw synthetic JSON are reproducible with the hosted catalog and OpenAI configuration.

```sh
PYTHONPATH=. .venv/bin/python evaluations/columbia.py
.venv/bin/python evaluations/render_columbia.py
```
