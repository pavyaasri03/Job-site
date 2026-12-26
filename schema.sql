begin;
create table if not exists public.careeros_jobs (
    id bigint primary key,
    url text,
    title text not null,
    company text not null,
    status text not null
);
alter table public.careeros_jobs enable row level security;
revoke all on public.careeros_jobs from public, anon, authenticated, service_role;
grant select, insert, update on public.careeros_jobs to service_role;
commit;
