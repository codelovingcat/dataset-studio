-- Private buckets. Only the Storage HTTP API writes actual objects.
insert into storage.buckets(id,name,public,file_size_limit,allowed_mime_types) values
 ('studio-raw','studio-raw',false,15728640,array['application/octet-stream']),
 ('studio-processed','studio-processed',false,50000000,array['application/json']),
 ('studio-approved','studio-approved',false,50000000,array['application/zip']);

-- Only registered assets can be shared. A creator may inspect unlinked staging uploads.
create function studio_cloud.object_linked(b text, p text) returns boolean
language sql stable security definer set search_path='' as $$
 select auth.uid() is not null and exists (
 select 1 from studio_cloud.assets a where a.bucket=b and a.path=p)
$$;
revoke execute on function studio_cloud.object_linked(text,text) from public,anon;
grant execute on function studio_cloud.object_linked(text,text) to authenticated;

create policy studio_objects_insert on storage.objects for insert to authenticated
 with check (name ~ '^[0-9a-f-]{36}/[0-9a-f-]{36}$' and split_part(name,'/',1)=(select auth.uid())::text
 and case bucket_id
   when 'studio-raw' then (select studio_cloud.app_role()) in ('owner','contributor')
   when 'studio-processed' then (select studio_cloud.app_role()) in ('owner','contributor','reviewer')
   when 'studio-approved' then (select studio_cloud.app_role())='owner'
   else false end);
create policy studio_objects_read on storage.objects for select to authenticated
 using (bucket_id in ('studio-raw','studio-processed','studio-approved')
 and case when bucket_id='studio-approved' then (select studio_cloud.app_role()) in ('owner','engineer')
 else (select studio_cloud.app_role()) in ('owner','contributor','reviewer') end
 and (split_part(name,'/',1)=(select auth.uid())::text or studio_cloud.object_linked(bucket_id,name)));
create policy studio_abandoned_uploads on storage.objects for delete to authenticated
 using (bucket_id in ('studio-raw','studio-processed','studio-approved') and
 split_part(name,'/',1)=(select auth.uid())::text and (select studio_cloud.app_role()) is not null
 and not studio_cloud.object_linked(bucket_id,name));
-- Published and linked files never have update/delete policies.
