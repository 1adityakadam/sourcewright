-- Rate limit counters. Run in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run more than once.
-- Replace sourcewright with the same prefix as APP in limits.py.

create table if not exists public.sourcewright_usage (
  bucket       text        not null,          -- hashed address, or "site"
  window_start timestamptz not null,
  used         integer     not null default 0,
  primary key (bucket, window_start)
);
alter table public.sourcewright_usage enable row level security;

-- Returns 0 and counts the units, or returns which limit (1, 2, 3) would be passed and counts nothing.
create or replace function public.sourcewright_take(p_buckets text[], p_windows integer[], p_limits integer[], p_units integer)
returns integer
language plpgsql
set search_path = public
as $$
declare
  i integer;
  start_at timestamptz;
  have integer;
begin
  perform pg_advisory_xact_lock(hashtext('sourcewright_take'));
  for i in 1 .. array_length(p_buckets, 1) loop
    start_at := to_timestamp(floor(extract(epoch from now()) / p_windows[i]) * p_windows[i]);
    select used into have from public.sourcewright_usage where bucket = p_buckets[i] and window_start = start_at;
    if coalesce(have, 0) + p_units > p_limits[i] then
      return i;
    end if;
  end loop;
  for i in 1 .. array_length(p_buckets, 1) loop
    start_at := to_timestamp(floor(extract(epoch from now()) / p_windows[i]) * p_windows[i]);
    insert into public.sourcewright_usage (bucket, window_start, used) values (p_buckets[i], start_at, p_units)
    on conflict (bucket, window_start) do update set used = public.sourcewright_usage.used + excluded.used;
  end loop;
  delete from public.sourcewright_usage where window_start < now() - interval '2 days';
  return 0;
end;
$$;

-- Only the server (service key) may call it. Postgres lets everyone run new functions unless this is removed.
revoke all on function public.sourcewright_take(text[], integer[], integer[], integer) from public, anon, authenticated;
grant execute on function public.sourcewright_take(text[], integer[], integer[], integer) to service_role;
