-- OREN 5.0 RTK · deadlines register, cash flow and goals (run once in the Supabase SQL editor)

create table if not exists deadlines (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null,
  due date not null,
  amount numeric,
  category text not null default 'sonstiges',
  note text,
  repeat text not null default 'none',          -- none | monthly | quarterly | yearly
  lead_days int not null default 3,             -- how many days before the due date it lands in THE PLAN
  done boolean not null default false,
  done_at timestamptz,
  planned_day date,                             -- the day it was put into THE PLAN
  plan_task_id uuid,
  created_at timestamptz not null default now()
);
create index if not exists deadlines_user_due on deadlines (user_id, done, due);
alter table deadlines enable row level security;
drop policy if exists "own deadlines" on deadlines;
create policy "own deadlines" on deadlines for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());

create table if not exists cash_flow (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  month date,                                   -- first day of the month; null for recurring entries
  label text not null,
  amount_eur numeric not null,                  -- income positive, expense negative
  recurring boolean not null default false,     -- counts every month from created_at on
  created_at timestamptz not null default now()
);
create index if not exists cash_flow_user on cash_flow (user_id, month);
alter table cash_flow enable row level security;
drop policy if exists "own cash flow" on cash_flow;
create policy "own cash flow" on cash_flow for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());

create table if not exists rtk_goals (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  kind text not null default 'milestone',       -- target (monthly income goal) | milestone
  title text not null,
  amount numeric,
  due date,
  done boolean not null default false,
  created_at timestamptz not null default now()
);
alter table rtk_goals enable row level security;
drop policy if exists "own goals" on rtk_goals;
create policy "own goals" on rtk_goals for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
