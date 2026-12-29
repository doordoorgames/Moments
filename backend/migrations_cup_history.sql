-- Applied to production on 2026-12-29. Which Cup questions each admin has already had.
create table if not exists public.cup_history (admin_key text not null, game text not null, entry text not null,
  seen_at timestamptz not null default now(), primary key (admin_key, game, entry));
alter table public.cup_history enable row level security;
revoke all on public.cup_history from anon, authenticated;
grant all on public.cup_history to service_role;
