-- THE PLAN · daily to-do plan (OREN 5.0 RTK)
create table if not exists plan_tasks (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  day date not null,
  text text not null,
  done boolean not null default false,
  done_at timestamptz,
  top boolean not null default false,
  position double precision not null default 0,
  created_at timestamptz not null default now()
);
create index if not exists plan_tasks_user_day on plan_tasks (user_id, day);
alter table plan_tasks enable row level security;
drop policy if exists "own plan" on plan_tasks;
create policy "own plan" on plan_tasks for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
