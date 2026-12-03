alter table planner.preferences
    add column preferred_workflow text
        check (preferred_workflow in ('projects', 'labs', 'problem_sets', 'exams', 'writing', 'discussion')),
    add column preferred_workload text
        check (preferred_workload in ('light', 'balanced', 'challenging'));
