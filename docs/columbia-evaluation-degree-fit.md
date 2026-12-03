# Degree progress and instructor preference evaluation

Spring 2027. The same 20 synthetic profiles, the Supabase catalog and the blind `gpt-4.1-mini` judge. The refreshed runs use the expanded Columbia sources. The seven Psychology cases were rerun after verifying the department’s published Special Elective list. The other 13 cases use the first refreshed run.

| Outcome | Original planner | Updated planner |
|---|---:|---:|
| Mean judge score | 6.46 | 6.75 |
| Passed hard validation | 20/20 | 20/20 |
| Calendar fit | 7.35 | 8.00 |
| Workload | 7.35 | 7.30 |
| Degree fit | 6.25 | 7.00 |
| Preference fit | 4.30 | 3.90 |

The refreshed One Shot mean was **3.60**. It passed validation in 0/20 cases. The planner won all 20 comparisons under the hard-validation rule.

12/20 updated comparisons had no matched instructor reviews for either proposal. This benchmark uses academic interests and availability. A separate live chat test requested Professor Adam Cannon and discussion-based teaching. It selected Cannon’s section of COMS W3203 and reported that the matched reviews did not verify that teaching style. The trace is `ece75fda-4c42-408b-8538-d9d02b16cb89.json` in the local traces directory.

The senior Political Science profile now includes POLS UN2601 and upper-level Political Science sections. The two Psychology sophomores no longer use both STAT UN1101 and STAT UN1201 to fill a single requirement. The three upper-year Psychology profiles still have zero Psychology sections in their recommendations. The open Psychology sections in this snapshot were either already completed for those profiles, required instructor permission, or had unresolved prerequisites. The improvement is a result on these profiles and snapshots. The separate judge may vary between reruns.

| Case | Program | Year | Interest | Original | Updated | One Shot | Updated degree fit | Updated preference fit | Updated planner schedule | One Shot schedule |
|---:|---|---:|---|---:|---:|---:|---:|---:|---|---|
| 1 | SEAS CS | 1 | discrete mathematics | 7.3 | 7.8 | 4.0 | 10 | 6 | COMS W3203, COMS W3134, MATH UN2015, STAT GU4221, STAT GU4261 | COMS W1004, COMS W3134, MATH UN1102, MATH UN2010 |
| 2 | SEAS CS | 2 | AI | 7.5 | 7.0 | 4.0 | 8 | 7 | COMS W3157, COMS W3203, STAT GU4001, STAT UN1201, COMS W4170 | COMS W3134, COMS W3157, MATH UN2015, CSEE W3827, COMS W4701 |
| 3 | SEAS CS | 2 | design | 7.2 | 7.4 | 4.0 | 9 | 5 | COMS W3157, COMS W3203, MATH UN2015, COMS W4170, STAT GU4001 | COMS W3134, COMS W3203, MATH UN2015, COMS W4170 |
| 4 | SEAS CS | 3 | machine learning | 7.8 | 6.8 | 4.0 | 8 | 3 | COMS W4721, COMS W4701, STAT GU4001, STAT GU4261, STAT GU4263 | COMS W3157, COMS W3203, COMS W4721, STAT UN3106, MATH UN2015 |
| 5 | SEAS CS | 3 | systems | 7.0 | 7.2 | 4.0 | 8 | 4 | STAT GU4221, STAT GU4001, COMS W4170, COMS W4721, CSEE W3827 | COMS W3157, COMS W3203, CSEE W4121, MATH UN2015 |
| 6 | SEAS CS | 4 | algorithms | 7.2 | 8.2 | 4.0 | 9 | 5 | STAT GU4001, STAT GU4221, STAT GU4261, STAT GU4263, PSAM UN3707 | COMS W3157, COMS W3203, MATH UN2015, COMS W4170, COMS W4232 |
| 7 | SEAS CS | 4 | visualization | 6.5 | 6.7 | 4.0 | 7 | 5 | COMS W4170, COMS W4721, STAT GU4001, STAT GU4221, STAT GU4261 | COMS W3157, COMS W4170, CSEE W4121, MATH UN2015 |
| 8 | CC Psychology | 1 | psychology | 7.0 | 8.0 | 2.5 | 9 | 5 | PSYC UN1001, STAT UN1001, HUMA CC1002, POLS GU4280 | MATH UN1101, ANTH UN1008, HRTS UN3001, ECON GU4911 |
| 9 | CC Psychology | 1 | statistics | 7.4 | 7.7 | 4.0 | 8 | 6 | STAT UN1001, PSYC UN1001, HUMA CC1002, STAT GU4001 | MATH UN1101, ANTH UN1002, HUMA CC1002, ANTH UN3983 |
| 10 | CC Psychology | 2 | cognition | 5.6 | 6.2 | 3.5 | 5 | 3 | STAT UN1201, AMST UN3941, ANTH BC3872, ANTH UN1002 | MATH GU4155, MATH GU4041, MATH GU4043 |
| 11 | CC Psychology | 2 | social psychology | 5.2 | 5.7 | 2.2 | 5 | 3 | STAT UN1201, AMST UN3941, ANTH BC3872, ANTH UN2005 | MATH UN1101, ANTH UN3939 |
| 12 | CC Psychology | 3 | neuroscience | 5.7 | 4.0 | 3.2 | 2 | 1 | ECON GU4630, HRTS UN3001, MATH BC2001, MATH GU4200, MATH UN1202 | ECON GU4911, ECON GU4213, HUMA CC1002 |
| 13 | CC Psychology | 3 | research methods | 4.9 | 4.5 | 2.2 | 3 | 1 | ANTH BC3872, ANTH UN1002, ANTH UN2000, ANTH UN2005 | ANTH UN3983, ECON GU4630, ANTH BC3872 |
| 14 | CC Psychology | 4 | developmental psychology | 4.7 | 5.1 | 4.0 | 3 | 1 | ANTH UN1002, ANTH UN2000, ANTH UN3939, MATH BC2001, MATH GU4200 | ANTH UN3939, ANTH UN3983, ANTH UN3999 |
| 15 | CC Political Science | 1 | american politics | 6.8 | 6.7 | 4.0 | 7 | 3 | POLS GU4280, POLS GU4722, POLS UN2000, POLS UN2601 | POLS GU4280, ANTH UN2000, COCI CC1102 |
| 16 | CC Political Science | 1 | comparative politics | 6.3 | 6.7 | 3.2 | 7 | 4 | POLS GU4280, POLS GU4722, POLS UN2000, POLS UN2601 | POLS GU4134, POLS GU4280, COCI CC1102, ANTH UN2000, ANTH UN3983 |
| 17 | CC Political Science | 2 | international politics | 7.2 | 7.5 | 4.0 | 9 | 3 | POLS GU4280, POLS GU4722, POLS UN2000, AMST UN3941 | POLS GU4134, POLS GU4280, POLS GU4413, POLS GU4434 |
| 18 | CC Political Science | 2 | political theory | 6.5 | 6.9 | 3.9 | 7 | 5 | POLS GU4413, POLS UN2000, POLS UN2601, ANTH UN2000 | POLS GU4134, ANTH UN2000, ANTH UN3983 |
| 19 | CC Political Science | 3 | research methods | 6.7 | 7.3 | 4.0 | 8 | 5 | POLS GU4134, POLS UN2000, POLS UN2601, ANTH BC3872 | POLS GU4280, POLS GU4134, POLS GU4434 |
| 20 | CC Political Science | 4 | international relations | 4.7 | 7.5 | 3.2 | 8 | 3 | POLS UN2601, POLS GU4280, POLS UN2000, AMST UN3941 | POLS GU4280, POLS GU4413, POLS GU4434 |

To run the 20-case benchmark into a new checkpoint directory, use the configured catalog and OpenAI credentials.

```sh
PYTHONPATH=. .venv/bin/python evaluations/columbia.py --output .planner/evaluation-next/columbia-results.json
```
