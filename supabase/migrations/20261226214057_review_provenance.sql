-- Only the trusted Python server reads the private processed snapshot. It derives
-- owner_approvals from reviewer/editor identities on every save. The browser
-- cannot supply this summary. Pin it to the reviewed revision at publication.
create function studio_cloud.guard_owner_approvals() returns trigger
language plpgsql security invoker set search_path='' as $$
declare
 previous integer:=0;
 proposed integer:=coalesce((new.summary->>'owner_approvals')::integer,0);
begin
 if tg_op='INSERT' then
   if proposed<>0 then raise insufficient_privilege; end if;
   return new;
 end if;
 previous:=coalesce((old.summary->>'owner_approvals')::integer,0);
 if proposed<0 or (new.revision=old.revision and proposed<>previous)
    or (proposed>previous and studio_cloud.app_role() is distinct from 'owner') then
   raise insufficient_privilege;
 end if;
 return new;
end
$$;
revoke execute on function studio_cloud.guard_owner_approvals() from public,anon,authenticated;
create trigger check_owner_approvals before insert or update of summary on studio_cloud.datasets
 for each row execute function studio_cloud.guard_owner_approvals();

-- Publishing updates the asset pointer but never advances the reviewed revision.
-- The gate must match the count stored before publication, including legacy zero.
create policy release_review_provenance on studio_cloud.releases as restrictive
 for insert to authenticated with check (
   exists (select 1 from studio_cloud.datasets d
           where d.id=releases.dataset_id and d.revision=releases.revision
           and coalesce((d.summary->>'owner_approvals')::integer,0)
             =coalesce((releases.details->>'owner_approvals')::integer,0)
           and releases.details->>'gate'=case
             when coalesce((d.summary->>'owner_approvals')::integer,0)>0 then 'owner_review'
             else 'independent_review' end)
 );
