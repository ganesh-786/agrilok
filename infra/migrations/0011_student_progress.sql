-- Study progress for a student who chose to keep it beyond one browser
-- (ADR-0017).
--
-- Progress lives on the device first (apps/web/lib/client/progress.ts). A
-- student who turns on "keep my progress" gets an anonymous Supabase account:
-- no name, phone or email. These tables hold a copy of that device progress
-- and the mock tests they finished, keyed by the account's id.
--
-- Row-level security, not the API's queries, is what keeps one student's rows
-- from another. The API verifies the student's token, then for the length of
-- one transaction becomes `agrilok_student` and sets `agrilok.student_id`.
-- That role cannot bypass RLS, and FORCE applies the policies to the tables'
-- owner too, so a query that forgets to switch role reads nothing rather than
-- everything. This does not depend on Supabase's own `auth` schema, so it
-- behaves the same on the local database and on Supabase (ADR-0013 parity).
--
-- Level 4 and Level 7 stay apart here as everywhere: every row carries its
-- exam level, and a syllabus id belongs to exactly one level.

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'agrilok_student') then
        create role agrilok_student nologin nosuperuser nobypassrls noinherit;
    end if;
end
$$;

-- The role that runs migrations is the role the API connects as; it must be
-- able to SET ROLE agrilok_student.
grant agrilok_student to current_user;

-- The student the current transaction acts for, or null outside one.
create function student_id() returns uuid
    language sql stable
    set search_path = pg_catalog
as $$
    select nullif(current_setting('agrilok.student_id', true), '')::uuid
$$;

create table student_progress (
    student_id  uuid not null,
    level       text not null references exam_levels (code),
    syllabus_id text not null check (syllabus_id ~ '^[A-Za-z0-9._-]{1,64}$'),
    -- The device's own record for this syllabus, as lib/practice.ts shapes it.
    -- Bounded, so one account cannot fill the free database.
    data        jsonb not null
                check (jsonb_typeof(data) = 'object' and pg_column_size(data) <= 262144),
    updated_at  timestamptz not null default now(),
    primary key (student_id, syllabus_id)
);

create table mock_attempts (
    student_id          uuid not null,
    -- Made on the device, so an upload retried after a dropped connection is
    -- the same row, not a second attempt.
    id                  uuid not null,
    level               text not null references exam_levels (code),
    syllabus_id         text not null check (syllabus_id ~ '^[A-Za-z0-9._-]{1,64}$'),
    started_at          timestamptz not null,
    submitted_at        timestamptz not null,
    minutes_allowed     integer not null check (minutes_allowed between 1 and 600),
    seconds_used        integer not null check (seconds_used >= 0),
    question_count      integer not null check (question_count between 1 and 500),
    -- How many questions the real paper has. More than question_count when
    -- the bank held fewer and the mock was scaled down, and the screen says so.
    real_question_count integer not null,
    correct             integer not null check (correct >= 0),
    wrong               integer not null check (wrong >= 0),
    skipped             integer not null check (skipped >= 0),
    net                 numeric(8, 2) not null,
    out_of              numeric(8, 2) not null check (out_of > 0),
    timed_out           boolean not null,
    by_subject          jsonb not null default '[]'::jsonb
                        check (jsonb_typeof(by_subject) = 'array'
                               and pg_column_size(by_subject) <= 16384),
    created_at          timestamptz not null default now(),
    primary key (student_id, id),
    constraint mock_attempts_counts check (correct + wrong + skipped = question_count),
    constraint mock_attempts_real check (real_question_count >= question_count),
    constraint mock_attempts_order check (submitted_at >= started_at),
    constraint mock_attempts_net check (net <= out_of)
);

create index mock_attempts_history_idx
    on mock_attempts (student_id, syllabus_id, submitted_at desc);

alter table student_progress enable row level security;
alter table student_progress force row level security;
alter table mock_attempts enable row level security;
alter table mock_attempts force row level security;

-- One policy per command, so each can be tested on its own.
create policy student_progress_select on student_progress
    for select to agrilok_student using (student_id = student_id());
create policy student_progress_insert on student_progress
    for insert to agrilok_student with check (student_id = student_id());
create policy student_progress_update on student_progress
    for update to agrilok_student
    using (student_id = student_id()) with check (student_id = student_id());
create policy student_progress_delete on student_progress
    for delete to agrilok_student using (student_id = student_id());

-- A finished mock test is a record: it can be read, added and deleted with
-- the account, never edited afterwards. There is no update policy.
create policy mock_attempts_select on mock_attempts
    for select to agrilok_student using (student_id = student_id());
create policy mock_attempts_insert on mock_attempts
    for insert to agrilok_student with check (student_id = student_id());
create policy mock_attempts_delete on mock_attempts
    for delete to agrilok_student using (student_id = student_id());

grant usage on schema public to agrilok_student;
grant execute on function student_id() to agrilok_student;
grant select, insert, update, delete on student_progress to agrilok_student;
grant select, insert, delete on mock_attempts to agrilok_student;

-- On Supabase, default privileges hand every new table in `public` to the
-- Data API's roles. The Data API is off for this project, and RLS without a
-- policy for those roles would already refuse them; revoking as well means
-- turning the Data API on later cannot expose a student's rows.
do $$
declare
    api_role text;
begin
    foreach api_role in array array['anon', 'authenticated'] loop
        if exists (select 1 from pg_roles where rolname = api_role) then
            execute format('revoke all on student_progress, mock_attempts from %I', api_role);
            execute format('revoke all on function student_id() from %I', api_role);
        end if;
    end loop;
end
$$;
