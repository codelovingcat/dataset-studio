-- An old access token must stay invalid even after a disabled account is re-enabled.
alter table studio_cloud.members add column valid_after timestamptz;
create function studio_cloud.expire_old_sessions() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 if old.active and not new.active then
   new.valid_after:=clock_timestamp();
 end if;
 return new;
end
$$;
revoke execute on function studio_cloud.expire_old_sessions() from public,anon,authenticated;
create trigger studio_members_session_cutoff before update of active on studio_cloud.members
 for each row execute function studio_cloud.expire_old_sessions();

create or replace function studio_cloud.app_role() returns text
language sql stable security definer set search_path='' as $$
 select m.role from studio_cloud.members m join auth.sessions s on s.user_id=m.id
 where s.id=(auth.jwt()->>'session_id')::uuid and m.id=auth.uid() and m.active
 and (m.valid_after is null or s.created_at>m.valid_after)
 and studio_cloud.verified()
$$;
create policy no_client_access on studio_cloud.server_keys as restrictive for all
 to authenticated,anon using(false) with check(false);
