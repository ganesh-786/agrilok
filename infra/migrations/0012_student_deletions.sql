-- A deleted account stays deleted (ADR-0017).
--
-- "Delete the kept copy" removed the rows and signed the browser out, but an
-- access token is valid until it expires whatever Supabase is told. A save
-- already on its way when the student pressed delete carried such a token, so
-- it wrote the row back, under an account the student could no longer reach
-- (seen in the browser tests, 2026-11-28).
--
-- Deleting now leaves a marker for the account, and the database refuses every
-- later write for it. A browser that turns keeping on again gets a new
-- account, so a marked one is never needed again. The marker holds the random
-- account id and a time, nothing about the student or what they studied.
--
-- It is enforced here, not in the API's queries, because a check made by the
-- API can pass a moment before the delete commits. Each trigger first takes
-- one lock per account, so a save and a delete never overlap: whichever comes
-- second sees what the first one did.

create table student_deletions (
    student_id uuid primary key,
    deleted_at timestamptz not null default now()
);

alter table student_deletions enable row level security;
alter table student_deletions force row level security;

-- A student can mark and see their own account. There is no update or delete
-- policy: a marker is never taken back.
create policy student_deletions_select on student_deletions
    for select to agrilok_student using (student_id = student_id());
create policy student_deletions_insert on student_deletions
    for insert to agrilok_student with check (student_id = student_id());

grant select, insert on student_deletions to agrilok_student;

-- Held until the transaction ends. The extra number keeps these locks apart
-- from any other advisory lock in the database.
create function lock_student(id uuid) returns void
    language sql volatile
    set search_path = pg_catalog
as $$
    select pg_advisory_xact_lock(hashtextextended(id::text, 12))
$$;

create function refuse_deleted_student() returns trigger
    language plpgsql volatile
    set search_path = pg_catalog
as $$
begin
    perform public.lock_student(new.student_id);
    -- A new statement, so it sees a delete that committed while we waited.
    if exists (select 1 from public.student_deletions d where d.student_id = new.student_id) then
        raise exception 'this account was deleted' using errcode = 'PD410';
    end if;
    return new;
end
$$;

create function lock_student_deletion() returns trigger
    language plpgsql volatile
    set search_path = pg_catalog
as $$
begin
    perform public.lock_student(new.student_id);
    return new;
end
$$;

create trigger student_progress_refuse_deleted
    before insert or update on student_progress
    for each row execute function refuse_deleted_student();
create trigger mock_attempts_refuse_deleted
    before insert or update on mock_attempts
    for each row execute function refuse_deleted_student();
create trigger student_deletions_lock
    before insert on student_deletions
    for each row execute function lock_student_deletion();

grant execute on function lock_student(uuid) to agrilok_student;

-- As for the tables of migration 0011: nothing for the Data API's roles.
do $$
declare
    api_role text;
begin
    foreach api_role in array array['anon', 'authenticated'] loop
        if exists (select 1 from pg_roles where rolname = api_role) then
            execute format('revoke all on student_deletions from %I', api_role);
            execute format('revoke all on function lock_student(uuid) from %I', api_role);
        end if;
    end loop;
end
$$;
