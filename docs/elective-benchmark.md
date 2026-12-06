# Spring 2027 elective benchmark

The Planner averaged **7.73/10** and One Shot averaged **7.60/10** across 12 new synthetic profiles. The Planner won eight cases, One Shot won three, and one tied. Both passed hard validation on all 12. Eleven cases produced different course lists. All 12 produced different section sets. Mean course overlap was 39%.

| Criterion | Weight | Planner | One Shot |
|---|---:|---:|---:|
| Calendar fit | 30% | 9.00 | 9.04 |
| Workload | 25% | 6.46 | 6.42 |
| Degree fit | 25% | 8.54 | 8.17 |
| Preferences | 20% | 6.38 | 6.17 |

Both systems used the same 7,877-section Spring 2027 Directory snapshot from Supabase, verified Bulletin rules, synthetic course history, preferences, workload target, and saved availability. One Shot used `gpt-6-sol` at medium reasoning. `gpt-4.1-mini` scored each pair in both A/B orders without generator labels or rationales. The table averages the two scores for each student. The prior 20-profile benchmark scored the Planner at 7.59 and One Shot at 7.72. It used different profiles and a different evidence version.

## Results by student profile

| Program | Year | Interests | Planner | One Shot |
|---|---|---|---:|---:|
| Engineering CS | Senior | Computer security, public policy | 8.10 | 8.25 |
| Columbia College CS | Junior | Cognition, interface design | 7.60 | 7.15 |
| General Studies CS | Senior | Natural language processing, linguistics | 7.35 | 7.55 |
| Columbia College Psychology | Senior | Mental health, public health | 7.00 | 7.15 |
| Columbia College Psychology | Junior | Cognitive science, linguistics | 7.10 | 7.10 |
| General Studies Psychology | Senior | Psychopathology, health policy | 7.85 | 7.60 |
| Columbia College Political Science | Senior | Climate policy, environmental justice | 7.95 | 7.90 |
| Columbia College Political Science | Junior | Urban planning, political economy | 8.10 | 8.00 |
| General Studies Political Science | Senior | Human rights, migration | 7.60 | 7.30 |
| Mechanical Engineering | Senior | Robotics, energy systems | 7.90 | 7.80 |
| Mechanical Engineering | Junior | Biomaterials, biomedical engineering | 7.80 | 7.35 |
| Earth and Environmental Engineering | Junior | Renewable energy, environmental policy | 8.45 | 8.05 |

## Architecture and remaining gaps

- **Keep the independent validator and catalog search.** The senior Mechanical Engineering proposals both included Senior Design II and three other MECE classes. The junior Mechanical Engineering Planner proposal included four MECE courses and a Biomedical Engineering elective. The General Studies Psychology Planner proposal included two public-health courses alongside an approved Psychology special elective.
- **Keep the advisor review in the evaluation.** A `gpt-6-sol` reviewer chose among existing valid alternatives that preserved named preferences and at least the original degree progression. It had alternatives on nine profiles and changed two recommendations. One change improved the score by 0.20 and one tied under both-order judging. A second review or debate would add model calls. This run provides little evidence of a consistent improvement from an extra review.
- **Workload evidence remains sparse.** CULPA supplied 12 matched section-review records after a search over 70 course and instructor pairs. Explicitly published assignments are shown when available. Assignment format and catalog level alone cannot establish current workload or grading.
- **Some interests compete with degree requirements or have few eligible offerings.** The senior Columbia College Psychology proposal used several Core slots and missed the student's public-health interest. The planner found a public-health course that fit as a single addition in a separate localhost test. The General Studies CS case also shows a retrieval gap for related courses when a course title uses a specific subfield rather than the student's broader interest term.
- **Judge scores are estimates.** The judge occasionally misread weekday numbers or described already-completed requirements as missing. Hard validation uses the actual meeting times, saved availability, course history and canonical prerequisites. A larger independent suite with human-reviewed requirement and preference labels would help establish how well these results generalize.

To reproduce the comparison with a configured Supabase catalog and model API, run from the repository root.

```sh
.venv/bin/python -m evaluations.columbia --electives --review-model gpt-6-sol \
  --output .planner/evaluation-electives/results.json
```
