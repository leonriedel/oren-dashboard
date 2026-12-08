-- OREN desktop widgets, part 2 · bot status (no money figures) and a key check for mail and calendar
-- Run once in the Supabase SQL editor, after widget.sql.

create or replace function widget_check(p_token text) returns boolean
language sql security definer set search_path = public as $$
  select exists (select 1 from widget_tokens w where w.token_hash = encode(sha256(convert_to(coalesce(p_token, ''), 'utf8')), 'hex'));
$$;
revoke all on function widget_check(text) from public;
grant execute on function widget_check(text) to anon, authenticated;

create or replace function widget_bots(p_token text) returns json
language plpgsql security definer set search_path = public as $$
begin
  if not widget_check(p_token) then return null; end if;
  return json_build_object(
    'edgar', (select json_build_object('heartbeat', s.last_heartbeat, 'mode', s.mode) from edgar_bot_status s where s.id = 1),
    'edgar_open', (select count(*) from edgar_trades t where t.dry_run = false and t.closed_at is null and t.opened_at >= '2026-12-01T00:00:00Z'),
    'waldemar', (select json_build_object('ts', w.ts, 'live', w.live, 'pairs', w.pairs) from waldemar_status w where w.id = 1)
  );
end $$;
revoke all on function widget_bots(text) from public;
grant execute on function widget_bots(text) to anon, authenticated;
