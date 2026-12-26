-- Same API and grants, with a read-only source lookup and a distinct owner approval gate.
create index if not exists studio_raw_digest on studio_cloud.assets(digest,dataset_id,revision)
 where bucket='studio-raw';

-- Only this bounded, non-dynamic command surface is visible in the Data API.
-- Every call requires a valid Supabase Auth session AND the server-side installation token.
create or replace function public.studio_api(op text, args jsonb default '{}'::jsonb)
returns jsonb language plpgsql security invoker set search_path='' as $$
declare
 actor uuid:=auth.uid();
 who text;
 did uuid:=(args->>'did')::uuid;
 rev int:=(args->>'revision')::int;
 ver int;
 item jsonb;
 incoming text[];
 result jsonb;
 label text;
 extra text:=coalesce(args->>'detail','');
 target uuid:=(args->>'target')::uuid;
begin
 if not studio_cloud.trusted() or not studio_cloud.verified() then
    raise exception using errcode='42501',message='session';
 end if;
 if op='redeem' then
    perform studio_cloud.redeem(args->>'digest',args->>'name');
 end if;
 who:=studio_cloud.app_role();
 if who is null then raise exception using errcode='42501',message='membership'; end if;
 -- One raw document and its optional answer key are stored in the same revision.
 -- Recheck under a transaction lock before inserting in case uploads raced.
 if who in ('owner','contributor') and (op='lookup_upload' or
    (op='upload' and rev=0 and args->>'prevent_duplicate'='true')) then
   if op='lookup_upload' then
     incoming:=array_remove(array[args->>'digest',nullif(args->>'answer_digest','')],null);
   else
     select array_agg(value->>'digest' order by pos) into incoming
       from jsonb_array_elements(args->'assets') with ordinality as x(value,pos)
       where value->>'bucket'='studio-raw';
     perform pg_advisory_xact_lock(hashtextextended(incoming[1],0));
   end if;
   select jsonb_build_object('id',d.id,'summary',d.summary) into result
     from studio_cloud.assets a join studio_cloud.datasets d on d.id=a.dataset_id
     where d.kind=args->>'kind' and not coalesce((d.summary->>'archived')::boolean,false)
       and a.bucket='studio-raw' and a.digest=incoming[1]
       and (select coalesce(array_agg(b.digest),array[]::text[]) from studio_cloud.assets b
            where b.dataset_id=d.id and b.bucket='studio-raw' and b.revision=a.revision
            and b.id<>a.id) = incoming[2:2]
     order by d.updated_at desc,d.id limit 1;
   if op='lookup_upload' then return result; end if;
   if result is not null then raise exception using errcode='PT409',message='duplicate_upload'; end if;
 end if;
 if op in ('me','redeem') then
   return (select jsonb_build_object('id',id,'role',role,'name',name) from studio_cloud.members where id=actor);
 elsif op='team' then
   return (select coalesce(jsonb_agg(m order by m.created_at),'[]') from studio_cloud.members m);
 elsif op='releases' then
   return (select coalesce(jsonb_agg(x order by x.created_at desc),'[]') from (
     select r.id,r.dataset_id,r.version,r.revision,r.details,r.created_at,d.title,d.kind,
            coalesce(a.digest,'') digest from studio_cloud.releases r
     join studio_cloud.datasets d on d.id=r.dataset_id
     left join studio_cloud.assets a on a.id=r.asset_id) x);
 elsif op='datasets' and who in ('owner','contributor','reviewer') then
   return (select coalesce(jsonb_agg(x order by x.updated_at desc),'[]') from (
     select d.id,d.title,d.kind,d.revision,d.updated_at,d.summary,m.name,
       (select count(*) from studio_cloud.releases r where r.dataset_id=d.id) versions
     from studio_cloud.datasets d join studio_cloud.members m on m.id=d.author) x);
 elsif op='dataset' and who in ('owner','contributor','reviewer') then
   return (select to_jsonb(d)||jsonb_build_object('entry',to_jsonb(a),'sources',
      (select coalesce(jsonb_agg(jsonb_build_object('id',s.id,'name',s.name,'digest',s.digest,'created_at',s.created_at)
       order by s.created_at),'[]') from studio_cloud.assets s where s.dataset_id=did and s.bucket='studio-raw'),
      'versions',(select count(*) from studio_cloud.releases r where r.dataset_id=did))
    from studio_cloud.datasets d join studio_cloud.assets a on a.id=d.current_asset where d.id=did);
 elsif op='source' and who in ('owner','contributor','reviewer') then
   return (select to_jsonb(a) from studio_cloud.assets a where a.id=target and a.bucket='studio-raw');
 elsif op='audit' and who='owner' then
   return (select coalesce(jsonb_agg(x order by x.happened desc),'[]') from (
     select a.*,m.name,d.title from studio_cloud.audit_events a join studio_cloud.members m on m.id=a.member_id
     left join studio_cloud.datasets d on d.id=a.dataset_id order by a.happened desc limit 300) x);
 elsif op='experiments' and who in ('owner','engineer') then
   return (select coalesce(jsonb_agg(x order by x.created_at desc),'[]') from (
     select e.*,m.name,r.version,d.title from studio_cloud.experiments e join studio_cloud.members m on m.id=e.member_id
     join studio_cloud.releases r on r.id=e.release_id join studio_cloud.datasets d on d.id=r.dataset_id) x);
 elsif op='invite' and who='owner' then
   insert into studio_cloud.invites(digest,role,issued_by) values(args->>'digest',args->>'role',actor);
   label:='Davet oluşturuldu'; extra:=args->>'role';
 elsif op in ('toggle','role') and who='owner' then
   update studio_cloud.members set
     active=case when op='toggle' then not active else active end,
     role=case when op='role' then args->>'role' else role end
     where id=target and role<>'owner' and id<>actor;
   if not found then raise insufficient_privilege; end if;
   label:='Üye güncellendi'; extra:=target::text||' · '||coalesce(args->>'role','erişim');
 elsif op='download' and who in ('owner','engineer') then
   select r.dataset_id,to_jsonb(a)||jsonb_build_object('version',r.version) into did,result
     from studio_cloud.releases r join studio_cloud.assets a on a.id=r.asset_id where r.id=target;
   if not found then return null; end if;
   label:='Paket istendi'; extra:=target::text;
 elsif op='experiment' and who in ('owner','engineer') then
   select dataset_id into strict did from studio_cloud.releases where id=target;
   insert into studio_cloud.experiments(release_id,member_id,model,platform,strategy,checkpoint,metrics)
   values(target,actor,args->>'model',args->>'platform',args->>'strategy',args->>'checkpoint',args->>'metrics');
   label:='Deney kaydedildi'; extra:=args->>'model';
 elsif op='suggest' and who in ('owner','contributor') then
   label:='AI önerisi istendi';
 elsif (op in ('upload','edit','fill') and who in ('owner','contributor'))
    or (op='review' and who in ('owner','reviewer')) or (op='publish' and who='owner') then
   if op='upload' and rev=0 then
     insert into studio_cloud.datasets(id,title,kind,author,revision,summary,current_asset)
      values(did,args->>'title',args->>'kind',actor,1,args->'summary',(args->>'processed')::uuid);
     rev:=1;
   else
     -- Compare-and-swap protects simultaneous editors. Release locks also update the pointer.
     update studio_cloud.datasets set revision=revision+case when op='publish' then 0 else 1 end,
       summary=args->'summary',updated_at=now(),current_asset=(args->>'processed')::uuid
       where id=did and revision=rev and current_asset=(args->>'parent')::uuid returning revision into rev;
     if not found then raise exception using errcode='PT409',message='stale'; end if;
   end if;
   for item in select value from jsonb_array_elements(args->'assets') loop
     if item->>'bucket'='studio-approved' and op<>'publish' then raise insufficient_privilege; end if;
     if item->>'bucket'='studio-raw' and op<>'upload' then raise insufficient_privilege; end if;
     if not exists(select 1 from storage.objects o where o.bucket_id=item->>'bucket'
          and o.name=item->>'path' and o.owner_id=actor::text) then
       raise exception using errcode='PT409',message='missing_object';
     end if;
     insert into studio_cloud.assets(id,dataset_id,uploaded_by,bucket,path,revision,name,digest)
      values((item->>'id')::uuid,did,actor,item->>'bucket',item->>'path',rev,item->>'name',item->>'digest');
   end loop;
   if not exists(select 1 from studio_cloud.assets where id=(args->>'processed')::uuid
     and dataset_id=did and bucket='studio-processed' and revision=rev) then raise insufficient_privilege; end if;
   if op='publish' then
     select coalesce(max(version),0)+1 into ver from studio_cloud.releases where dataset_id=did;
     if (args->'details'->>'version')::int<>ver or not coalesce((
         (args->'details'->>'gate'='independent_review'
          and coalesce((args->'details'->>'owner_approvals')::int,0)=0)
         or (args->'details'->>'gate'='owner_review'
          and (args->'details'->>'owner_approvals')::int between 1 and (args->'summary'->>'approved')::int)
       ),false)
       or (args->'summary'->>'issues')::int<>0 or (args->'summary'->>'pending')::int<>0
       or (args->'summary'->>'approved')::int<1 or not exists(
       select 1 from studio_cloud.assets where id=(args->>'approved')::uuid and dataset_id=did
       and bucket='studio-approved' and revision=rev) then raise insufficient_privilege; end if;
     insert into studio_cloud.releases(id,dataset_id,asset_id,revision,version,details,published_by)
      values(target,did,(args->>'approved')::uuid,rev,ver,args->'details',actor);
   end if;
   label:=case op when 'publish' then 'Sürüm oluşturuldu' when 'review' then 'Akademik karar'
      when 'upload' then 'Kaynak eklendi' when 'fill' then 'Eksik alanlar tamamlandı' else 'Düzenlendi' end;
 else
   raise insufficient_privilege;
 end if;
 insert into studio_cloud.audit_events(member_id,dataset_id,action,detail)
 values(actor,did,label,extra);
 return coalesce(result,'{"ok":true}'::jsonb);
end
$$;
revoke execute on function public.studio_api(text,jsonb) from public,anon,authenticated;
grant execute on function public.studio_api(text,jsonb) to authenticated;
notify pgrst, 'reload schema';
