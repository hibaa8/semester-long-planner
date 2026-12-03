create schema planner;
revoke all on schema planner from public, anon, authenticated;

create table planner.users (
    id uuid primary key references auth.users(id) on delete cascade,
    created_at timestamptz not null default now()
);

create table planner.preferences (
    user_id uuid primary key references planner.users(id) on delete cascade,
    school text not null,
    major text not null,
    class_year smallint not null check (class_year between 1 and 8),
    target_term_code text not null check (target_term_code ~ '^20[0-9]{2}[123]$'),
    graduation_term_code text not null check (graduation_term_code ~ '^20[0-9]{2}[123]$'),
    max_credits numeric not null check (max_credits between 12 and 21),
    interests text[] not null default '{}',
    completed_course_codes text[] not null default '{}',
    updated_at timestamptz not null default now()
);

create table planner.courses (
    course_key text primary key check (length(course_key) between 1 and 40),
    course_code text not null,
    title text not null,
    department_code text,
    department_name text
);
create index courses_by_code on planner.courses (course_code);

create table planner.classes (
    term_code text not null check (term_code ~ '^20[0-9]{2}[123]$'),
    call_number text not null check (call_number ~ '^[0-9]{5}$'),
    course_key text not null references planner.courses(course_key),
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
    source text not null check (source in ('live_api', 'local_backup')),
    observed_at timestamptz not null,
    listed boolean not null default true,
    primary key (term_code, call_number)
);
create index classes_by_course on planner.classes (course_key, term_code);

create table planner.schedules (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references planner.users(id) on delete cascade,
    term_code text not null check (term_code ~ '^20[0-9]{2}[123]$'),
    status text not null default 'draft' check (status in ('draft', 'selected', 'archived')),
    score numeric check (score between 0 and 1),
    created_at timestamptz not null default now(),
    selected_at timestamptz,
    unique (id, user_id, term_code)
);
create unique index one_selected_schedule_per_term on planner.schedules (user_id, term_code)
    where status = 'selected';

create table planner.schedule_classes (
    schedule_id uuid not null,
    user_id uuid not null,
    term_code text not null,
    call_number text not null,
    position smallint not null check (position >= 0),
    class_details jsonb not null check (jsonb_typeof(class_details) = 'object'),
    primary key (schedule_id, call_number),
    unique (schedule_id, position),
    foreign key (schedule_id, user_id, term_code)
        references planner.schedules (id, user_id, term_code) on delete cascade,
    foreign key (term_code, call_number) references planner.classes (term_code, call_number)
);

alter table planner.users enable row level security;
alter table planner.preferences enable row level security;
alter table planner.courses enable row level security;
alter table planner.classes enable row level security;
alter table planner.schedules enable row level security;
alter table planner.schedule_classes enable row level security;
revoke all on all tables in schema planner from public, anon, authenticated;

create policy own_user on planner.users to authenticated
    using (id = (select auth.uid())) with check (id = (select auth.uid()));
create policy own_preferences on planner.preferences to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy own_schedules on planner.schedules to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy own_schedule_classes on planner.schedule_classes to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
