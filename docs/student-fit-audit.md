# Student fit and workload audit

The December 6 planner scored 7.73/10 over 12 Spring 2027 profiles. The four criteria accounted for the missing 2.27 points as follows. Values in the final column are calculated before rounding.

| Criterion | Mean | Weight | Points below 10 |
|---|---:|---:|---:|
| Workload | 6.46 | 25% | 0.885 |
| Preferences | 6.38 | 20% | 0.725 |
| Degree fit | 8.54 | 25% | 0.365 |
| Calendar | 9.00 | 30% | 0.300 |

## What students need

- **A way to make degree progress while exploring interests.** Columbia’s advising guide asks first-year students to bring several candidate schedules to their appointment. Student reporting also describes the value of finding courses that satisfy more than one requirement. The College explicitly permits Global Core, Science, and Language distribution courses to count toward a major or minor when the course qualifies. Shared Core courses such as Literature Humanities follow a different rule. [Academic Planning Guide](https://www.cc-seas.columbia.edu/sites/dsa/files/handbooks/Academic_Planning_Guide_2025-2026_8.14.2025.pdf#page=19) · [Spectator registration advice](https://www.columbiaspectator.com/spectrum/2026/11/16/advice-for-first-year-spring-registration/) · [College double-counting policy](https://bulletin.columbia.edu/columbia-college/requirements-degree-bachelor-arts/)
- **Enough workload detail to plan time.** Columbia’s Arts and Sciences evaluations ask about relative workload and hours per week, including class time. A UC Berkeley study found that several features of course design were associated more strongly with perceived workload than credit hours alone. Columbia’s LENS survey also reported time-management challenges among 37% of respondents, though the survey is broader than undergraduate registration. The planner shows known class time, assignment formats from the Bulletin or public syllabi, and weekly-hour ranges when matched reviews explicitly report them. The hours are labeled with their source and never treated as a universal course estimate. [Arts and Sciences evaluation questions](https://resources.fas.columbia.edu/content/course-evaluations) · [Course-workload study](https://escholarship.org/content/qt4424x23s/qt4424x23s.pdf) · [Columbia LENS findings](https://lenssurvey.columbia.edu/content/2024-findings)
- **A fallback that fits when plans change.** The Registrar requires students to resolve schedule overlaps created by waitlist enrollment. The planner checks individual additions against the selected schedule and reserves one of its three suggestions for a relevant elective when it can verify one. Full or permission-based sections require their own registration steps. [Columbia Registrar add/drop guidance](https://registrar.columbia.edu/content/add-or-drop-class)

## Where the original recommendations lost points

| Original case | Observed issue | Change |
|---|---|---|
| 3 · General Studies CS | The senior’s interest in linguistics failed to retrieve Word and Grammar. The recommendation filled the slot with art history. | Recognizes the subject area and can explain how the course matches. The updated proposal includes LING GU4022. |
| 4 and 5 · Columbia College Psychology | Completed Columbia Psychology courses occupied major requirements only. The planner proposed more science and left less room for public health or linguistics. | Recognizes the published 2200/2400 Psychology course ranges for Science B/C and permits a course to advance a major and one Core distribution slot. The senior’s proposal includes PUBH UN3100. |
| 8 · Columbia College Political Science | The planner found political economy and missed urban planning. | Recognizes related topics in other departments. The updated schedule includes Urban Infrastructure Systems. |
| 2 and 10 · Columbia College CS and Engineering MECE | The judge had little evidence about the type of work expected, especially when CULPA had no matching reviews. | Adds cited past syllabi for exact instructor matches and a published format for the Senior Design capstone. Prior syllabi retain their term labels. |
| Several profiles | The judge sometimes read weekday numbers incorrectly and called completed requirements missing. | Both schedules now reach the judge with named weekdays, prior requirement assignments, counts of eligible courses, and the hard validation result. |

The Psychology range comes from the College’s published lists. The public Directory describes PUBH UN3100 as a multidisciplinary introduction to global health. Public course materials document weekly assignments in Lydia Chilton’s Spring 2025 UI Design and team prototype development in Mechanical Engineering Senior Design. [Science B and C](https://bulletin.columbia.edu/columbia-college/core-curriculum/science-requirement/) · [PUBH UN3100 listing](https://doc.sis.columbia.edu/subj/PUBH/UN3100-20271-001/) · [UI Design syllabus](https://coms4170.cs.columbia.edu/2025-spring/) · [Senior Design](https://www.me.columbia.edu/academics/undergraduate/senior-design)

## Paired rerun

The replay used the original 12 profiles and the same frozen Directory catalog. The blind judge assessed the old and new plans in both orders using the updated evidence for both. The updated Planner won four paired cases and tied eight. Five section sets changed, including one tie. All plans passed hard validation. These are diagnostic cases because they informed the changes.

| Compared under the same evidence | Updated Planner | Previous Planner | Change |
|---|---:|---:|---:|
| Overall | 8.12 | 7.94 | +0.18 |
| Preferences | 7.42 | 6.71 | +0.71 |
| Workload | 6.00 | 5.96 | +0.04 |
| Degree fit | 8.63 | 8.50 | +0.13 |
| Calendar | 9.96 | 9.96 | 0.00 |

Against newly generated One Shot plans on the same 12 profiles, the updated Planner scored **8.04 to 7.75** and won nine, lost one, and tied two. Both passed 12/12 hard checks. Workload still accounts for about one point of the remaining gap. The search found 12 matched CULPA section-review records across 69 course-and-instructor pairs. Public syllabi add assignment details; actual current workload still needs more student-reported evidence. Columbia’s evaluation reports are available through Vergil under the University’s access and publication policies. [Columbia evaluation access](https://resources.fas.columbia.edu/content/course-evaluations)

## Fresh-profile check

The Planner averaged **7.78** and One Shot **7.71** across six fresh profiles. The Planner won three, lost two, and tied one. Both passed all hard checks. The new profiles include preferences for specific instructors and teaching styles and constraints for Friday or Tuesday classes, late meetings, and workload.

| Program | Interests | Planner | One Shot |
|---|---|---:|---:|
| Engineering CS | Computational linguistics, human-computer interaction | 7.80 | 7.95 |
| Columbia College Psychology | Health equity, migration | 7.50 | 7.40 |
| General Studies CS | Speech recognition, public policy | 8.50 | 8.05 |
| Columbia College Political Science | Human rights, transportation planning | 7.25 | 7.40 |
| Mechanical Engineering | Manufacturing, energy conversion | 8.15 | 8.15 |
| Earth and Environmental Engineering | Water treatment, environmental justice | 7.50 | 7.30 |

The fresh profiles averaged 6.33 on preferences for both systems. Workload averaged 5.67 for the Planner and 5.83 for One Shot. The fresh comparison retrieved nine matching section-review records across 49 pairs. The design evidence points to collecting more current course-and-instructor workload observations and supporting an explicit study-time budget. Adviser-reviewed labels for fulfillment and preference tradeoffs would give a stronger benchmark than repeated model judging on six cases.

The replay requires a prior result file and its accompanying `snapshots.json` file. The checkpoint and raw model judgments stay in the local evaluation folder.

```sh
.venv/bin/python -m evaluations.columbia --electives \
  --prior-run .planner/evaluation-electives-release-20261206/results.json \
  --output .planner/evaluation-student-fit-20261206/results.json

.venv/bin/python -m evaluations.columbia --student-needs \
  --frozen-run .planner/evaluation-electives-release-20261206/results.json \
  --output .planner/evaluation-student-needs-heldout-20261206/results.json
```
