create schema planner_catalog;
revoke all on schema planner_catalog from public, anon, authenticated;

create table planner_catalog.terms (
    code text primary key check (code ~ '^20[0-9]{2}[123]$')
);

create table planner_catalog.imports (
    id uuid primary key,
    term_code text not null references planner_catalog.terms(code),
    source text not null check (source in ('live_api', 'local_backup')),
    observed_at timestamptz not null,
    expected_rows integer not null check (expected_rows > 0),
    content_sha256 text not null check (content_sha256 ~ '^[a-f0-9]{64}$'),
    completed_at timestamptz,
    unique (term_code, source, content_sha256)
);
create index catalog_latest_import on planner_catalog.imports
    (term_code, observed_at desc, completed_at desc) where completed_at is not null;

create table planner_catalog.courses (
    course_key text primary key check (length(course_key) between 1 and 40),
    course_code text not null,
    title text not null,
    department_code text,
    department_name text
);
create index catalog_course_code on planner_catalog.courses(course_code);

create table planner_catalog.sections (
    import_id uuid not null references planner_catalog.imports(id) on delete cascade,
    call_number text not null check (call_number ~ '^[0-9]{5}$'),
    course_key text not null references planner_catalog.courses(course_key),
    section_code text not null,
    title text not null,
    campus text,
    school text,
    division text,
    subterm text,
    section_type text,
    approval_code text,
    enrollment_status text,
    enrolled integer check (enrolled >= 0),
    capacity integer check (capacity >= 0),
    credits numeric check (credits >= 0),
    min_credits numeric check (min_credits >= 0),
    max_credits numeric check (max_credits >= 0),
    instructors jsonb not null default '[]' check (jsonb_typeof(instructors) = 'array'),
    meeting_slots jsonb not null default '{}' check (jsonb_typeof(meeting_slots) = 'object'),
    exam_meeting text,
    exam_date text,
    primary key (import_id, call_number)
);
create index catalog_sections_by_course on planner_catalog.sections (import_id, course_key);

create table planner_catalog.culpa_instructors (
    id bigint primary key,
    display_name text not null
);
create table planner_catalog.culpa_reviews (
    id bigint primary key,
    instructor_id bigint not null references planner_catalog.culpa_instructors(id),
    provider_course_id bigint not null,
    course_code text not null,
    rating numeric check (rating between 1 and 5),
    workload_class text check (workload_class in ('heavy', 'light')),
    published_on date,
    source_url text not null,
    fetched_at timestamptz not null default now()
);
create index culpa_reviews_by_course_instructor on planner_catalog.culpa_reviews(course_code, instructor_id);

alter table planner_catalog.terms enable row level security;
alter table planner_catalog.imports enable row level security;
alter table planner_catalog.courses enable row level security;
alter table planner_catalog.sections enable row level security;
alter table planner_catalog.culpa_instructors enable row level security;
alter table planner_catalog.culpa_reviews enable row level security;
revoke all on all tables in schema planner_catalog from public, anon, authenticated;

create function planner_catalog.ingest_sections(batch_id uuid, rows jsonb)
returns integer
language plpgsql
security invoker
set search_path = ''
as $$
declare
    inserted integer;
begin
    perform 1 from planner_catalog.imports where id = batch_id and completed_at is null for update;
    if not found then
        raise exception 'No open catalog import';
    end if;
    insert into planner_catalog.courses (course_key, course_code, title, department_code, department_name)
    select distinct on (item->>0) item->>0, item->>1, item->>2, item->>3, item->>4
    from jsonb_array_elements(rows) item
    order by item->>0, item->>5
    on conflict (course_key) do nothing;

    insert into planner_catalog.sections (
        import_id, call_number, course_key, section_code, title, campus, school, division, subterm,
        section_type, approval_code, enrollment_status, enrolled, capacity, credits, min_credits,
        max_credits, instructors, meeting_slots, exam_meeting, exam_date
    )
    select batch_id, item->>5, item->>0, item->>6, item->>2, item->>7, item->>8, item->>9,
        item->>10, item->>11, item->>12, item->>13, (item->>14)::integer, (item->>15)::integer,
        (item->>16)::numeric, (item->>17)::numeric, (item->>18)::numeric, item->19, item->20,
        item->>21, item->>22
    from jsonb_array_elements(rows) item
    on conflict (import_id, call_number) do nothing;
    get diagnostics inserted = row_count;
    return inserted;
end;
$$;
revoke all on function planner_catalog.ingest_sections(uuid, jsonb) from public, anon, authenticated;
