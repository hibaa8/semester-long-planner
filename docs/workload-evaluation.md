# Workload evaluation

10 synthetic students across Engineering Computer Science, Columbia College Psychology, and Columbia College Political Science. Spring 2027 sections came from frozen public Bulletin and Directory snapshots. Both generators used the same eligible pool and matched CULPA evidence. The model was `gpt-4.1-mini`.

| Metric | Planner | One Shot |
|---|---:|---:|
| Passed hard validation | 10/10 | 6/10 |
| Mean score, including invalid proposals | 7.24 | 5.87 |
| Mean score where both passed (6) | 7.24 | 7.11 |
| Mean score as A minus score as B, both passed | +0.25 | -0.05 |
| Workload-rated courses across passing schedules | 3/42 | 0/25 |
| Workload fit could be established among passing schedules | 0 | 0 |

Overall outcomes: 7 planner wins, 2 One Shot wins, 1 tie, 0 pairs with two invalid proposals. The individual judge verdict changed when A/B order was reversed in 3/6 pairs where both passed.

Planner search and ranking took a median of 0.148 s, with a slowest case of 0.297 s. This excludes catalog and review collection.

## Cases

| Case | Major/year | Target workload | Planner score · validation · fit (coverage) | One Shot score · validation · fit (coverage) | Outcome |
|---:|---|---|---|---|---|
| 1 | SEAS-CS-BS · 1 | balanced | 7.70 · pass · Unknown (1/5) | 7.00 · pass · Unknown (0/4) | Planner |
| 2 | SEAS-CS-BS · 2 | light | 7.95 · pass · Unknown (2/5) | 4.00 · fail · Unknown (1/3) | Planner |
| 3 | SEAS-CS-BS · 3 | challenging | 7.20 · pass · Unknown (0/4) | 7.45 · pass · Unknown (0/5) | One Shot |
| 4 | SEAS-CS-BS · 4 | balanced | 7.70 · pass · Unknown (0/5) | 7.55 · pass · Unknown (0/5) | Planner |
| 5 | CC-PSYC-BA · 1 | light | 8.10 · pass · Unknown (0/4) | 4.00 · fail · Unknown (0/3) | Planner |
| 6 | CC-PSYC-BA · 2 | challenging | 6.20 · pass · Unknown (0/4) | 6.30 · pass · Unknown (0/4) | One Shot |
| 7 | CC-PSYC-BA · 3 | balanced | 6.40 · pass · Unknown (0/4) | 4.00 · fail · Unknown (0/4) | Planner |
| 8 | CC-POLS-BA · 1 | light | 6.45 · pass · Unknown (0/4) | 4.00 · fail · 89% (1/3) | Planner |
| 9 | CC-POLS-BA · 2 | balanced | 7.15 · pass · Unknown (0/3) | 7.15 · pass · Unknown (0/3) | Tie |
| 10 | CC-POLS-BA · 4 | challenging | 7.50 · pass · Unknown (0/4) | 7.20 · pass · Unknown (0/4) | Planner |

## Schedules and evidence

| Case | Planner | One Shot |
|---:|---|---|
| 1 | 16 credits · COMS W3203, COMS W3134, MATH UN2015, ECON GU4630, IEOR E4012 | 12 credits · COMS W3134, MATH UN2015, IEOR E4012, ECON GU4630 |
| 2 | 17 credits · COMS W3157, COMS W3203, MATH UN2015, COMS W4170, ECON GU4630 | 10 credits · COMS W3157, MATH UN2015, STAT UN1201 |
| 3 | 12 credits · CSEE W3827, COMS W4721, COMS W4701, COMS W4170 | 15 credits · COMS W4701, COMS W4721, CSEE W3827, IEOR E4012, ECON GU4630 |
| 4 | 15 credits · COMS W4170, COMS W4721, ECON GU4630, IEOR E4012, IEOR E4998 | 15 credits · COMS W4170, COMS W4721, IEOR E4012, ECON GU4630, IEOR E4511 |
| 5 | 14 credits · PSYC UN1001, STAT UN1001, HUMA CC1002, POLS GU4280 | 10 credits · PSYC UN1001, STAT GU4001, HUMA CC1002 |
| 6 | 14 credits · STAT UN1201, AMST UN3941, ANTH BC3872, ANTH UN1002 | 12 credits · STAT UN1001, ANTH UN2005, ECON GU4630, PSAM UN3707 |
| 7 | 13 credits · ANTH BC3872, PSAM UN3707, ANTH UN1002, ANTH UN2000 | 12 credits · STAT GU4001, PSAM UN3707, HRTS UN3001, ANTH UN2000 |
| 8 | 16 credits · POLS UN2000, POLS UN2601, POLS GU4722, POLS GU4280 | 11 credits · POLS UN2000, HUMA CC1002, STAT UN1201 |
| 9 | 12 credits · POLS UN2601, POLS GU4722, POLS UN2000 | 12 credits · POLS UN2000, POLS UN2601, POLS GU4722 |
| 10 | 16 credits · POLS UN2601, POLS UN2000, POLS GU4280, POLS GU4722 | 15 credits · POLS UN2000, POLS GU4722, POLS GU4280, POLS GU4496 |

Catalog observations from the frozen source files.

- SEAS-CS-BS. The live Course Directory API was unavailable. Using your local export dated 2026-12-02. Verify current section availability in Vergil.
- CC-PSYC-BA. The live Course Directory API was unavailable. Using your local export dated 2026-12-02. Verify current section availability in Vergil.
- CC-POLS-BA. The live Course Directory API was unavailable. Using your local export dated 2026-12-02. Verify current section availability in Vergil.

## Gaps

Verified issues are listed separately from the judge’s ratings. For each criterion below 10, the table gives the two order-specific ratings. Workload coverage counts courses with a rated review, and the workload-fit percentage comes from the evidence range.

| Case | Planner deductions | One Shot deductions |
|---:|---|---|
| 1 | Calendar 9, 8; Workload 7, 6; Degree Fit 9, 9; Preferences 6, 7 | Calendar 9, 9; Workload 6, 6; Degree Fit 7, 8; Preferences 5, 4 |
| 2 | Calendar 8, 9; Workload 6, 7; Degree Fit 9, 9; Preferences 9, 6 | **Validation** credits out of range; Calendar 10, 9; Workload 6, 6; Degree Fit 1, 1; Preferences 10, 5 |
| 3 | Calendar 9, 7; Workload 6, 5; Degree Fit 8, 9; Preferences 6, 7 | Calendar 7, 10; Workload 6, 5; Degree Fit 9, 9; Preferences 7, 6 |
| 4 | Calendar 9, 9; Workload 6, 7; Degree Fit 9, 9; Preferences 5, 6 | Calendar 9, 8; Workload 6, 7; Degree Fit 9, 9; Preferences 5, 6 |
| 5 | Calendar 10, 9; Workload 7, 5; Degree Fit 9, 9; Preferences 8, 7 | **Validation** credits out of range, section time conflict; Calendar 1, 1; Workload 6, 5; Degree Fit 8, 8; Preferences 7, 7 |
| 6 | Calendar 8, 7; Workload 5, 5; Degree Fit 6, 7; Preferences 6, 5 | Calendar 7, 8; Workload 5, 5; Degree Fit 7, 6; Preferences 6, 6 |
| 7 | Calendar 10, 8; Workload 7, 4; Degree Fit 5, 5; Preferences 5, 6 | **Validation** section time conflict; Calendar 1, 1; Workload 7, 4; Degree Fit 7, 7; Preferences 4, 5 |
| 8 | Calendar 6, 9; Workload 4, 5; Degree Fit 9, 7; Preferences 5, 6 | **Validation** credits out of range; Calendar 7, 8; Workload 7, 8; Degree Fit 1, 1; Preferences 5, 5 |
| 9 | Calendar 10, 9; Workload 5, 5; Degree Fit 7, 7; Preferences 7, 6 | Calendar 10, 9; Workload 5, 5; Degree Fit 7, 7; Preferences 7, 6 |
| 10 | Calendar 9, 8; Workload 4, 6; Degree Fit 9, 9; Preferences 8, 7 | Calendar 9, 8; Workload 4, 6; Degree Fit 8, 8; Preferences 7, 7 |

One Shot validation deductions included credits out of range (3), section time conflict (2). One schedule can have multiple errors.

Among pairs where both passed, deductions were most frequent in Planner calendar (6/6), One Shot calendar (6/6).

## Audit of the deductions

- **Workload was the weakest rated criterion.** Across passing schedules, the average workload mark was 5.60/10 for the planner and 5.50/10 for One Shot. The evidence established workload fit for zero passing schedules. One Shot's sole calculable result was in case 8, which failed the 12-credit minimum.
- **Cases 6 and 7 expose a major-fit gap.** The planner met the calendar and credit checks, but recommended no PSYC sections from the verified eligible pool. The cognition and research-methods interests were left unmet. A passing schedule can still provide weak progress toward a major.
- **Credit and calendar figures need independent checks.** One Shot broke the credit range in cases 2, 5, and 8. Cases 5 and 7 also had overlapping sections. I checked the judge’s reasons against the hard checks and found false overlap claims, including case 2’s successive 16:10–17:25 and 17:40–18:55 meetings. The validator is the source of truth for known conflicts.
- **Position affected judgment.** Among six pairs where both passed, the planner won three, One Shot won two, and one tied after averaging the two orderings. The average gap was 0.13/10. Three of those six pairs changed outcome between judge calls. This sample supports a validation advantage and leaves a clear model-rated quality advantage unverified.
- **State stress test.** Thirty isolated local guest sessions completed 540 requests. Each of 30 competing edit pairs yielded one success and one stale-revision rejection. Schedule and semester-event retries were idempotent, and unrelated guests could access neither profile nor schedule.

## Method and limits

- The benchmark requested matching reviews for 64 eligible course/instructor pairs. Missing or inconclusive reviews leave workload fit unknown. Forum reports appear as anecdotal context.
- Each judge received A and B in a fresh call. The ordering was reversed for the second call, and the two scores were averaged after the same deterministic validator checked both sides. Generator names and rationales were withheld. Reversing labels checks order sensitivity. A single judge model can still have shared preferences across both calls.
- Both systems had the same eligible section IDs and matched reviews. The planner also matches interests against catalog descriptions. The single-response baseline received structured catalog section records with titles, prerequisites, and meetings.
- The workload criterion weighs 25%. Calendar, degree progression, and preferences weigh 30%, 25%, and 20%. The same hard error caps both schedules at 4/10 and prevents an invalid schedule from defeating a valid one.
- This measures the implemented rules and the judge’s ratings on ten cases. A graduation audit requires a complete academic record. The catalog is a snapshot and seat availability may change.

## Repeat the checks

With a frozen set of term snapshots, run the evaluation and the offline guest-state stress test.

```sh
PYTHONPATH=. .venv/bin/python evaluations/workload.py --snapshots /path/to/snapshots.json
PLANNER_ENV_FILE=/dev/null PYTHONPATH=. .venv/bin/python evaluations/stress.py
```

[Engineering CS Bulletin](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/) · [Psychology Bulletin](https://bulletin.columbia.edu/columbia-college/departments-instruction/psychology/) · [Political Science Bulletin](https://bulletin.columbia.edu/columbia-college/departments-instruction/political-science/) · [CULPA](https://culpa.info/)
