-- Comptes de l'observatoire : sélections enregistrées par chaque utilisateur.
-- À exécuter une fois dans Supabase (SQL Editor). Le script peut être relancé sans risque.
-- Les comptes eux-mêmes (adresses, mots de passe chiffrés) sont gérés par Supabase dans le schéma auth.

create table if not exists public.selections (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users (id) on delete cascade,
  nom        text not null check (char_length(btrim(nom)) between 1 and 80),
  territoire text not null check (char_length(territoire) <= 60),
  axes       integer[] not null check (cardinality(axes) between 1 and 60),
  cartes     text[] not null default '{}' check (cardinality(cartes) <= 400),
  cree_le    timestamptz not null default now()
);
create index if not exists selections_user_id_idx on public.selections (user_id, cree_le desc);

-- La clé de l'application est publique : ce sont ces règles qui protègent les données.
alter table public.selections enable row level security;

revoke all on public.selections from anon, authenticated;
grant select, delete on public.selections to authenticated;
grant insert (nom, territoire, axes, cartes) on public.selections to authenticated;

drop policy if exists "lire ses selections" on public.selections;
create policy "lire ses selections" on public.selections
  for select to authenticated using ((select auth.uid()) = user_id);

drop policy if exists "ajouter ses selections" on public.selections;
create policy "ajouter ses selections" on public.selections
  for insert to authenticated with check ((select auth.uid()) = user_id);

drop policy if exists "supprimer ses selections" on public.selections;
create policy "supprimer ses selections" on public.selections
  for delete to authenticated using ((select auth.uid()) = user_id);

-- 50 sélections au plus par compte
create or replace function public.limiter_selections() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(hashtext(new.user_id::text)); -- deux ajouts simultanés ne passent pas la limite
  if (select count(*) from public.selections where user_id = new.user_id) >= 50 then
    raise exception 'limite_selections' using errcode = 'P0001';
  end if;
  return new;
end $$;
revoke all on function public.limiter_selections() from public, anon, authenticated;

drop trigger if exists limiter_selections on public.selections;
create trigger limiter_selections before insert on public.selections
  for each row execute function public.limiter_selections();

-- Droit à l'effacement : chacun peut supprimer son propre compte, et lui seul.
-- Ses sélections partent avec lui (on delete cascade).
create or replace function public.supprimer_mon_compte() returns void
language sql security definer set search_path = '' as $$
  delete from auth.users where id = (select auth.uid());
$$;
revoke all on function public.supprimer_mon_compte() from public, anon;
grant execute on function public.supprimer_mon_compte() to authenticated;

notify pgrst, 'reload schema';
