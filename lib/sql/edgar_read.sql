-- Edgar live page: admins may read the bot's tables with their own login (the bot itself writes with the service key)
alter table edgar_bot_status enable row level security;
alter table edgar_trades     enable row level security;
alter table edgar_signals    enable row level security;
alter table edgar_equity     enable row level security;
drop policy if exists "admins read edgar_bot_status" on edgar_bot_status;
create policy "admins read edgar_bot_status" on edgar_bot_status for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', auth.jwt() -> 'user_metadata' ->> 'role') = 'admin');
drop policy if exists "admins read edgar_trades" on edgar_trades;
create policy "admins read edgar_trades" on edgar_trades for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', auth.jwt() -> 'user_metadata' ->> 'role') = 'admin');
drop policy if exists "admins read edgar_signals" on edgar_signals;
create policy "admins read edgar_signals" on edgar_signals for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', auth.jwt() -> 'user_metadata' ->> 'role') = 'admin');
drop policy if exists "admins read edgar_equity" on edgar_equity;
create policy "admins read edgar_equity" on edgar_equity for select to authenticated
  using (coalesce(auth.jwt() -> 'app_metadata' ->> 'role', auth.jwt() -> 'user_metadata' ->> 'role') = 'admin');
