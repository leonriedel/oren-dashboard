-- OREN desktop widget · read-only access to THE PLAN with a secret key (run once in the Supabase SQL editor)
-- The key itself is never stored, only its fingerprint. A new key replaces the old one.

create table if not exists widget_tokens (
  token_hash text primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  created_at timestamptz not null default now()
);
alter table widget_tokens enable row level security;   -- no policies: only the two functions below can touch it

create or replace function create_widget_token() returns text
language plpgsql security definer set search_path = public as $$
declare t text := replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '');
begin
  if auth.uid() is null then raise exception 'not signed in'; end if;
  delete from widget_tokens where user_id = auth.uid();
  insert into widget_tokens (token_hash, user_id) values (encode(sha256(convert_to(t, 'utf8')), 'hex'), auth.uid());
  return t;
end $$;
revoke all on function create_widget_token() from public, anon;
grant execute on function create_widget_token() to authenticated;

create or replace function widget_plan(p_token text, p_day date) returns json
language plpgsql security definer set search_path = public as $$
declare uid uuid;
begin
  select w.user_id into uid from widget_tokens w where w.token_hash = encode(sha256(convert_to(coalesce(p_token, ''), 'utf8')), 'hex');
  if uid is null then return null; end if;
  return json_build_object(
    'day', p_day,
    'tasks', coalesce((select json_agg(json_build_object('id', t.id, 'text', t.text, 'done', t.done, 'top', t.top) order by t.top desc, t.done, t.position)
                       from plan_tasks t where t.user_id = uid and t.day = p_day), '[]'::json),
    'earlier', (select count(*) from plan_tasks t where t.user_id = uid and t.day < p_day and not t.done),
    'deadlines', coalesce((select json_agg(json_build_object('id', d.id, 'title', d.title, 'due', d.due, 'amount', d.amount, 'days', d.due - p_day) order by d.due)
                           from (select * from deadlines x where x.user_id = uid and not x.done and x.due <= p_day + 14 order by x.due limit 6) d), '[]'::json)
  );
end $$;
revoke all on function widget_plan(text, date) from public;
grant execute on function widget_plan(text, date) to anon, authenticated;
