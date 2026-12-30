-- Passages for hybrid retrieval. Run in Supabase: SQL Editor -> New query -> paste -> Run. Safe to run more than once.
-- Rows live only for the length of one run. Anything left behind is cleared after a day.

create extension if not exists vector;

create table if not exists public.sourcewright_chunks (
  run_id     uuid        not null,
  position   integer     not null,
  url        text        not null,
  content    text        not null,
  embedding  vector(1536) not null,            -- text-embedding-3-small
  search     tsvector generated always as (to_tsvector('english', content)) stored,
  created_at timestamptz not null default now(),
  primary key (run_id, position)
);
alter table public.sourcewright_chunks enable row level security;
-- One run has a few hundred passages at most, so both searches are exact within that run.
create index if not exists sourcewright_chunks_created on public.sourcewright_chunks (created_at);

-- Vector search and keyword search, combined by reciprocal rank fusion.
create or replace function public.sourcewright_hybrid_search(
  p_run uuid, p_query text, p_embedding vector(1536), p_limit integer default 20)
returns table ("position" integer, url text, content text, score double precision)
language sql
set search_path = public, extensions
as $$
  with words as (
    -- any of the words may match, where plainto_tsquery on its own would require all of them
    select nullif(replace(plainto_tsquery('english', p_query)::text, '&', '|'), '')::tsquery as q
  ),
  by_vector as (
    select c.position, row_number() over (order by c.embedding <=> p_embedding, c.position) as rank
    from sourcewright_chunks c where c.run_id = p_run
  ),
  by_words as (
    select c.position, row_number() over (order by ts_rank_cd(c.search, w.q) desc, c.position) as rank
    from sourcewright_chunks c, words w where c.run_id = p_run and c.search @@ w.q
  )
  select c.position, c.url, c.content,
         coalesce(1.0 / (60 + v.rank), 0) + coalesce(1.0 / (60 + k.rank), 0) as score
  from sourcewright_chunks c
  join by_vector v on v.position = c.position
  left join by_words k on k.position = c.position
  where c.run_id = p_run
  order by score desc, c.position
  limit p_limit;
$$;

create or replace function public.sourcewright_chunks_purge()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  delete from public.sourcewright_chunks where created_at < now() - interval '1 day';
  return null;
end;
$$;

drop trigger if exists sourcewright_chunks_purge on public.sourcewright_chunks;
create trigger sourcewright_chunks_purge after insert on public.sourcewright_chunks
  for each statement execute function public.sourcewright_chunks_purge();

-- Only the server (service key) may use these.
revoke all on function public.sourcewright_hybrid_search(uuid, text, vector, integer) from public, anon, authenticated;
grant execute on function public.sourcewright_hybrid_search(uuid, text, vector, integer) to service_role;
grant select, insert, delete on public.sourcewright_chunks to service_role;
