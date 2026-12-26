-- Single private team. The public Data API exposes only the invoker gateway.
create schema studio_cloud;
revoke all on schema studio_cloud from public, anon, authenticated;
grant usage on schema studio_cloud to authenticated;

create table studio_cloud.members (
 id uuid primary key references auth.users(id) on delete restrict,
 name text not null check(length(btrim(name)) between 1 and 80),
 role text not null check(role in ('owner','reviewer','contributor','engineer')),
 active boolean not null default true,
 created_at timestamptz not null default now()
);
create unique index studio_one_owner on studio_cloud.members(role) where role='owner';
create table studio_cloud.server_keys (
 digest text primary key check(length(digest)=64),
 created_at timestamptz not null default now()
);
create table studio_cloud.invites (
 digest text primary key check(length(digest)=64),
 role text not null check(role in ('owner','reviewer','contributor','engineer')),
 issued_by uuid references studio_cloud.members(id),
 expires_at timestamptz not null default (now()+interval '24 hours'),
 check((role='owner')=(issued_by is null))
);
create index studio_inviter on studio_cloud.invites(issued_by);
create table studio_cloud.datasets (
 id uuid primary key,
 title text not null check(length(title) between 1 and 140),
 kind text not null check(kind in ('question','curriculum','instruction','text','preference')),
 author uuid not null references studio_cloud.members(id),
 revision integer not null check(revision>0),
 summary jsonb not null,
 current_asset uuid not null,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now()
);
create index studio_dataset_author on studio_cloud.datasets(author);
create index studio_dataset_updated on studio_cloud.datasets(updated_at desc);
create table studio_cloud.assets (
 id uuid primary key,
 dataset_id uuid not null references studio_cloud.datasets(id),
 uploaded_by uuid not null references studio_cloud.members(id),
 bucket text not null check(bucket in ('studio-raw','studio-processed','studio-approved')),
 path text not null,
 revision integer not null check(revision>0),
 name text not null check(length(name) between 1 and 240),
 digest text not null check(digest ~ '^[0-9a-f]{64}$'),
 created_at timestamptz not null default now(),
 unique(bucket,path),unique(dataset_id,id),
 check(path=uploaded_by::text||'/'||id::text)
);
create unique index studio_no_repeat_source on studio_cloud.assets(dataset_id,digest) where bucket='studio-raw';
create index studio_asset_uploader on studio_cloud.assets(uploaded_by);
alter table studio_cloud.datasets add constraint studio_current_asset_fk foreign key(id,current_asset)
 references studio_cloud.assets(dataset_id,id) deferrable initially deferred;
create index studio_asset_current on studio_cloud.datasets(id,current_asset);
create table studio_cloud.releases (
 id uuid primary key,
 dataset_id uuid not null references studio_cloud.datasets(id),
 asset_id uuid not null,
 revision integer not null,
 version integer not null,
 details jsonb not null,
 published_by uuid not null references studio_cloud.members(id),
 created_at timestamptz not null default now(),
 unique(dataset_id,revision), unique(dataset_id,version),
 foreign key(dataset_id,asset_id) references studio_cloud.assets(dataset_id,id)
);
create index studio_release_publisher on studio_cloud.releases(published_by);
create index studio_release_asset on studio_cloud.releases(dataset_id,asset_id);
create table studio_cloud.experiments (
 id uuid primary key default gen_random_uuid(),
 release_id uuid not null references studio_cloud.releases(id),
 member_id uuid not null references studio_cloud.members(id),
 model text not null, platform text not null, strategy text not null,
 checkpoint text not null, metrics text not null,
 created_at timestamptz not null default now()
);
create index studio_experiment_release on studio_cloud.experiments(release_id);
create index studio_experiment_member on studio_cloud.experiments(member_id);
create table studio_cloud.audit_events (
 id uuid primary key default gen_random_uuid(),
 member_id uuid not null references studio_cloud.members(id),
 dataset_id uuid references studio_cloud.datasets(id),
 happened timestamptz not null default now(),
 action text not null, detail text not null
);
create index studio_audit_by_time on studio_cloud.audit_events(happened desc);
create index studio_audit_member on studio_cloud.audit_events(member_id);
create index studio_audit_dataset on studio_cloud.audit_events(dataset_id);

alter table studio_cloud.members enable row level security;
alter table studio_cloud.invites enable row level security;
alter table studio_cloud.server_keys enable row level security;
alter table studio_cloud.datasets enable row level security;
alter table studio_cloud.assets enable row level security;
alter table studio_cloud.releases enable row level security;
alter table studio_cloud.experiments enable row level security;
alter table studio_cloud.audit_events enable row level security;
revoke all on all tables in schema studio_cloud from public,anon,authenticated;

-- Dashboard SQL editor only. Hashes are stored, installation secrets are returned once.
create function studio_cloud.new_installation() returns jsonb
language plpgsql security invoker set search_path='' as $$
declare
 secret text:=encode(extensions.gen_random_bytes(32),'hex');
 setup text;
begin
 perform pg_advisory_xact_lock(506012);
 insert into studio_cloud.server_keys(digest) values(encode(sha256(convert_to(secret,'UTF8')),'hex'));
 if not exists(select 1 from studio_cloud.members) then
   setup:=encode(extensions.gen_random_bytes(32),'hex');
   insert into studio_cloud.invites(digest,role,expires_at)
   values(encode(sha256(convert_to(setup,'UTF8')),'hex'),'owner',now()+interval '24 hours');
 end if;
 return jsonb_build_object('STUDIO_SUPABASE_SERVER_TOKEN',secret,'STUDIO_SETUP_CODE',setup);
end
$$;

-- Authenticated sessions are checked live. Neither names nor user_metadata confer a role.
create function studio_cloud.verified() returns boolean
language sql stable security definer set search_path='' as $$
 select auth.uid() is not null and exists(
   select 1 from auth.sessions s join auth.users u on u.id=s.user_id
   where s.id=(auth.jwt()->>'session_id')::uuid and s.user_id=auth.uid()
   and (s.not_after is null or s.not_after>now()) and u.email_confirmed_at is not null
   and u.deleted_at is null and not u.is_anonymous and (u.banned_until is null or u.banned_until<now()))
$$;
create function studio_cloud.app_role() returns text
language sql stable security definer set search_path='' as $$
 select m.role from studio_cloud.members m where m.id=auth.uid() and m.active and studio_cloud.verified()
$$;
create function studio_cloud.trusted() returns boolean
language sql stable security definer set search_path='' as $$
 select auth.uid() is not null and exists(
  select 1 from studio_cloud.server_keys where digest=encode(sha256(convert_to(
    current_setting('request.headers',true)::jsonb->>'x-studio-server','UTF8')),'hex'))
$$;
-- A user without membership can redeem exactly one code. The role comes only from invites.
create function studio_cloud.redeem(code_hash text, display_name text) returns void
language plpgsql security definer set search_path='' as $$
declare assigned text;
begin
 if not studio_cloud.trusted() or not studio_cloud.verified() then
   raise insufficient_privilege;
 end if;
 perform pg_advisory_xact_lock(506012);
 delete from studio_cloud.invites where digest=code_hash and expires_at>now() returning role into assigned;
 if assigned is null or (assigned='owner' and exists(select 1 from studio_cloud.members))
   then raise exception using errcode='42501',message='invite'; end if;
 insert into studio_cloud.members(id,name,role) values(auth.uid(),btrim(display_name),assigned);
 if assigned='owner' then delete from studio_cloud.invites where role='owner'; end if;
 insert into studio_cloud.audit_events(member_id,action,detail) values(auth.uid(),'Üyelik oluşturuldu',assigned);
end
$$;
revoke execute on all functions in schema studio_cloud from public,anon,authenticated;
grant execute on function studio_cloud.verified(),studio_cloud.app_role(),
 studio_cloud.trusted(),studio_cloud.redeem(text,text) to authenticated;

grant select,update(active,role) on studio_cloud.members to authenticated;
grant insert on studio_cloud.invites to authenticated;
grant select,insert,update on studio_cloud.datasets to authenticated;
grant select,insert on studio_cloud.assets,studio_cloud.releases,studio_cloud.audit_events,
 studio_cloud.experiments to authenticated;
create policy team_read on studio_cloud.members for select to authenticated
 using ((select studio_cloud.app_role()) is not null);
create policy owner_manage on studio_cloud.members for update to authenticated
 using ((select studio_cloud.app_role())='owner' and role<>'owner' and (select studio_cloud.trusted()))
 with check (role<>'owner' and (select studio_cloud.app_role())='owner');
create policy owner_invite on studio_cloud.invites for insert to authenticated
 with check ((select studio_cloud.app_role())='owner' and issued_by=(select auth.uid()) and role<>'owner' and (select studio_cloud.trusted()));
create policy team_catalog on studio_cloud.datasets for select to authenticated
 using ((select studio_cloud.app_role()) is not null);
create policy writers_create on studio_cloud.datasets for insert to authenticated
 with check ((select studio_cloud.app_role()) in ('owner','contributor') and author=(select auth.uid()) and (select studio_cloud.trusted()));
create policy team_rev on studio_cloud.datasets for update to authenticated
 using ((select studio_cloud.app_role()) in ('owner','contributor','reviewer') and (select studio_cloud.trusted()))
 with check ((select studio_cloud.app_role()) in ('owner','contributor','reviewer') and (select studio_cloud.trusted()));
create policy assets_read on studio_cloud.assets for select to authenticated using (
 case when bucket='studio-approved' then (select studio_cloud.app_role()) in ('owner','engineer')
 else (select studio_cloud.app_role()) in ('owner','contributor','reviewer') end);
create policy assets_create on studio_cloud.assets for insert to authenticated with check (
 uploaded_by=(select auth.uid()) and (select studio_cloud.trusted()) and
 case bucket when 'studio-approved' then (select studio_cloud.app_role())='owner'
 when 'studio-raw' then (select studio_cloud.app_role()) in ('owner','contributor')
 else (select studio_cloud.app_role()) in ('owner','contributor','reviewer') end);
create policy releases_catalog on studio_cloud.releases for select to authenticated
 using ((select studio_cloud.app_role()) is not null);
create policy release_owner on studio_cloud.releases for insert to authenticated
 with check (published_by=(select auth.uid()) and (select studio_cloud.app_role())='owner' and (select studio_cloud.trusted()));
create policy experiments_read on studio_cloud.experiments for select to authenticated
 using ((select studio_cloud.app_role()) in ('owner','engineer'));
create policy experiments_create on studio_cloud.experiments for insert to authenticated
 with check ((select studio_cloud.app_role()) in ('owner','engineer') and member_id=(select auth.uid()) and (select studio_cloud.trusted()));
create policy audit_read on studio_cloud.audit_events for select to authenticated
 using ((select studio_cloud.app_role())='owner');
create policy audit_log on studio_cloud.audit_events for insert to authenticated
 with check ((select studio_cloud.app_role()) is not null and member_id=(select auth.uid()) and (select studio_cloud.trusted()));
-- No API read policy for invitation hashes or installation secrets.
