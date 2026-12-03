-- Private operational state. The six relational student/catalog tables remain the domain schema.
create table planner.run_state (
    seq bigint generated always as identity primary key,
    kind text not null,
    owner text not null,
    record_id text not null,
    data jsonb not null,
    unique (kind, owner, record_id)
);
create index run_state_by_owner_recent on planner.run_state (kind, owner, seq desc);
alter table planner.run_state enable row level security;
revoke all on planner.run_state from public, anon, authenticated;
