import json
import os
import secrets
import threading
import time
from collections import defaultdict
from contextlib import asynccontextmanager, nullcontext
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import assistance, ingest, package, templates, topic_batch, custom_schema
from .cloud import Cloud, identifier
from .db import Store, check_password, now, password, sha, uid
from .excel import MEDIA as XLSX_MEDIA
from .quality import LABELS, bind_split, inspect, lock_keys, overview

ROOT = Path(__file__).resolve().parents[1]
OWNER = ("owner",)
WRITER = ("owner", "contributor")
REVIEW = ("owner", "reviewer")
READER = (*WRITER, "reviewer")
ENGINEER = ("owner", "engineer")
ROLES = {
    "owner": "Yönetici",
    "contributor": "Hazırlayan",
    "reviewer": "İnceleyen",
    "engineer": "AI mühendisi",
}
DEMO = """ders;konu;soru;cevap;çözüm;zorluk
Matematik;Üslü ifadeler;2³ kaçtır?;8;2 × 2 × 2 = 8.;Kolay
Matematik;Denklemler;2x + 6 = 18 ise x kaçtır?;6;İki taraftan 6 çıkarınca 2x = 12 olur. İkiye bölersek x = 6.;Orta
Matematik;Oran;Bir saatte 60 km yol alan araç aynı hızla 3 saatte kaç km gider?;180;Yol, hız ile zamanın çarpımıdır. 60 × 3 = 180 km.;Kolay
Matematik;Kesirler;1/2 ile 1/4 toplamı kaçtır?;3/4;Ortak paydayı 4 seçelim. 2/4 + 1/4 = 3/4.;Orta
Matematik;Tam sayılar;18 + 9?;28;18 ile 9 toplanır.;Kolay
Matematik;Denklemler;3x = 21 ise x kaçtır?;7;;Kolay
"""


def require(ok, message, code=400):
    if not ok:
        raise HTTPException(code, message)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def get_dataset(db, did, revision=None):
    d = db.one("SELECT * FROM datasets WHERE id=?", did)
    require(d, "Veri seti bulunamadı.", 404)
    require(revision is None or d["revision"] == revision, "Bu set değişti. Sayfayı yenileyin.", 409)
    d.update(json.loads(d.pop("payload")))
    d["summary"] = overview(inspect(d))
    return d


def serialized(d):
    d["summary"] = overview(inspect(d))
    d["summary"]["owner_approvals"] = package.owner_approval_count(d["rows"])
    if d.get("archived"):
        d["summary"]["archived"] = True
    rows = [
        {k: v for k, v in r.items() if k not in {"errors", "warnings", "number", "keys", "split", "curriculum_alignment"}}
        for r in d["rows"]
    ]
    body = dump({"rows": rows, "locks": d["locks"], "lock_version": d.get("lock_version", 0),
                 "archived": bool(d.get("archived"))})
    require(len(body) < 32_000_000, "Veri seti çok büyük. Yeni bir set oluşturun.")
    return body


def save(db, d, advance=True):
    body = serialized(d)
    d["revision"] += int(advance)
    d["updated_at"] = now()
    db.sql(
        "UPDATE datasets SET revision=?, updated_at=?, payload=?, summary=? WHERE id=?",
        d["revision"],
        d["updated_at"],
        body,
        dump(d["summary"]),
        d["id"],
    )


def restore_history(db, cloud, user, d, count):
    """One-time upgrade on the owner's next publish, without changing old ZIPs."""
    if not count or d.get("lock_version") == 1:
        return
    did = d["id"]
    if cloud:
        releases = [x for x in cloud.rpc(user, "releases") if x["dataset_id"] == did]
    else:
        releases = db.all("SELECT id, digest FROM releases WHERE dataset_id=?", did)
    require(len(releases) == count, "Önceki sürümler doğrulanamadı.", 409)
    for item in releases:
        if cloud:
            blob = cloud.read(user, cloud.rpc(user, "download", target=item["id"]))
        else:
            blob = db.one("SELECT content FROM releases WHERE id=? AND dataset_id=?", item["id"], did)[
                "content"
            ]
        require(sha(blob) == item["digest"], "Eski sürümün dosya özeti uyuşmadı.", 409)
        package.recover_locks(d["locks"], d["kind"], blob)
    inspect(d)


def locate(d, rid):
    r = next((x for x in d["rows"] if x["id"] == rid), None)
    require(r, "Kayıt bulunamadı.", 404)
    return r


def as_file(body, name, media):
    return Response(
        content=body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )


class Auth(BaseModel):
    name: str = Field("", max_length=80)
    login: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=10, max_length=200)
    invite: str = Field("", max_length=250)


class Version(BaseModel):
    revision: int
    parquet: bool = False


class Edit(Version):
    data: dict[str, str]
    rights: bool
    split: str = Field("", max_length=20)
    ai_used: bool = False


class ApplySuggestions(Version):
    changes: dict[str, dict[str, str]] = Field(min_length=1, max_length=10)


class DraftUpdate(Version):
    source_id: str = Field("", max_length=100)
    confirm: bool = False
    source_type: str = Field("unknown", max_length=30)
    permission_basis: str = Field("", max_length=500)


class TopicExport(Version):
    confirm: bool = False


class TopicSuggestion(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    topic_id: str = Field("", max_length=250)


class TopicImport(Version):
    dataset_id: str = Field(min_length=1, max_length=100)
    catalog_version: str = Field(min_length=1, max_length=80)
    suggestions: list[TopicSuggestion] = Field(max_length=3000)
    confirm: bool = False


class SchemaCompile(BaseModel):
    definition: dict
    records: list[dict] = Field(min_length=1, max_length=3000)


class Decision(Version):
    decision: str
    ids: list[str] = Field(min_length=1, max_length=3000)
    note: str = Field("", max_length=800)
    checked: bool = False
    original_checked: bool = False
    owner_approval: bool = False


class Run(BaseModel):
    model: str = Field(min_length=1, max_length=140)
    platform: str = Field(min_length=1, max_length=80)
    strategy: str = Field(min_length=1, max_length=120)
    checkpoint: str = Field("", max_length=250)
    metrics: str = Field("", max_length=1000)


def create_app(root=None):
    mode = "local" if root is not None else os.getenv("STUDIO_BACKEND", "local")
    if mode not in ("local", "supabase"):
        raise RuntimeError("STUDIO_BACKEND yalnızca local veya supabase olabilir.")
    cloud = Cloud() if mode == "supabase" else None

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            if cloud:
                cloud.http.close()

    app = FastAPI(
        title="Dataset Studio", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.state.cloud = cloud
    store = None if cloud else Store(root)

    def unit(write=False):
        return nullcontext() if cloud else store.open(write)

    def read_set(db, user, did, revision=None):
        d = cloud.load(user, did, revision) if cloud else get_dataset(db, did, revision)
        require(not d.get("archived"), "Bu taslak arşivlendi.", 404)
        return d

    web = ROOT / "web"
    origin = os.getenv("STUDIO_ORIGIN", "").rstrip("/")
    challenge = os.getenv("STUDIO_SETUP_CODE", "")
    if origin and (not origin.startswith("https://") or (not cloud and len(challenge) < 20)):
        raise RuntimeError("HTTPS için STUDIO_ORIGIN ve güçlü bir STUDIO_SETUP_CODE gerekli.")
    failures = defaultdict(list)
    lock = threading.Lock()
    parquet_enabled = bool(find_spec("pyarrow"))
    ai = os.getenv("STUDIO_AI_MODEL") if os.getenv("STUDIO_AI_URL") else None

    @app.middleware("http")
    async def boundary(request, call_next):
        host = request.headers.get("host", "")
        if (origin and host != urlsplit(origin).netloc) or (
            not origin and request.url.hostname not in ("localhost", "127.0.0.1", "testserver", "::1")
        ):
            return JSONResponse({"detail": "Geçersiz sunucu adresi."}, 403)
        if request.method not in ("GET", "HEAD"):
            if request.headers.get("x-studio") != "1" or request.headers.get(
                "origin", origin or "http://" + host
            ) != (origin or "http://" + host):
                return JSONResponse({"detail": "İstek kaynağı doğrulanamadı."}, 403)
            if "content-length" not in request.headers:
                return JSONResponse({"detail": "İstek boyutu gerekli."}, 411)
            if (
                not request.headers.get("content-length", "0").isdigit()
                or int(request.headers.get("content-length", 0)) > ingest.LIMIT + 100000
            ):
                return JSONResponse({"detail": "Dosya 15 MB sınırını aşıyor."}, 413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(ValueError)
    async def bad_data(request, exc):
        return JSONResponse({"detail": str(exc)[:300]}, 422)

    def actor(request: Request):
        if cloud:
            return cloud.actor(request)
        with store.open() as db:
            user = db.one(
                """SELECT m.id,m.name,m.role FROM sessions s JOIN members m ON m.id=s.member_id
                             WHERE s.token=? AND s.expires_at>? AND m.active=1""",
                sha(request.cookies.get("studio", "")),
                int(time.time()),
            )
        require(user, "Giriş gerekli.", 401)
        return user

    def allow(roles):
        def permitted(user=Depends(actor)):
            require(user["role"] in roles, "Bu işlem için yetkiniz yok.", 403)
            return user

        return Depends(permitted)

    @app.get("/api/session")
    def session(request: Request):
        initial = False
        if not cloud:
            with store.open() as db:
                initial = not db.one("SELECT id FROM members LIMIT 1")
        try:
            user = actor(request)
        except HTTPException as exc:
            if exc.status_code not in (401, 403):
                raise
            user = None
        return dict(
            initial=initial,
            protected=bool(challenge),
            user=user,
            roles=ROLES,
            labels=LABELS,
            kinds=ingest.KINDS,
            formats=package.FORMATS,
            ai=ai if user else None,
            ai_host=urlsplit(os.getenv("STUDIO_AI_URL", "")).hostname if user and ai else None,
            prompt=assistance.VERSION,
            parquet=parquet_enabled,
            postgres=bool(cloud or store.url),
            supabase=bool(cloud),
        )

    @app.post("/api/auth/{mode}")
    def authenticate(mode: str, body: Auth, request: Request):
        login = body.login.strip().casefold()
        require(len(login) >= 3, "Kullanıcı adı en az 3 karakter olmalı.")
        key = request.client.host if request.client else "local"
        with lock:
            failures[key] = [t for t in failures[key] if t > time.time() - 60]
            require(len(failures[key]) < 15, "Bir dakika sonra tekrar deneyin.", 429)
            failures[key].append(time.time())
        if cloud:
            response = cloud.login(mode, body, bool(origin))
            with lock:
                if failures[key]:
                    failures[key].pop()
            return response
        with store.open(True) as db:
            user = db.one("SELECT * FROM members WHERE login=? AND active=1", login)
            if mode == "login":
                require(
                    user and check_password(body.password, user["password_hash"]),
                    "Kullanıcı adı veya parola hatalı.",
                    401,
                )
            else:
                require(mode == "join" and body.name.strip(), "Adınızı yazın.")
                if db.one("SELECT id FROM members LIMIT 1"):
                    invite = db.one(
                        "SELECT * FROM invites WHERE token=? AND expires_at>?",
                        sha(body.invite),
                        int(time.time()),
                    )
                    require(invite, "Geçerli bir ekip daveti gerekiyor.", 403)
                    role = invite["role"]
                    db.sql("DELETE FROM invites WHERE token=?", invite["token"])
                else:
                    require(
                        not challenge
                        or secrets.compare_digest(challenge.encode(), body.invite.encode()),
                        "Kurulum kodu geçersiz.",
                        403,
                    )
                    role = "owner"
                require(
                    not db.one("SELECT id FROM members WHERE login=?", login),
                    "Bu kullanıcı adı kullanımda.",
                    409,
                )
                user = dict(id=uid(), name=body.name.strip(), role=role)
                db.sql(
                    "INSERT INTO members VALUES(?,?,?,?,?,?,?)",
                    user["id"],
                    user["name"],
                    login,
                    password(body.password),
                    role,
                    1,
                    now(),
                )
                db.audit(user, "Üyelik oluşturuldu", ROLES[role])
            token = db.login(user)
            with lock:
                if failures[key]:
                    failures[key].pop()
            db.audit(user, "Oturum açıldı", user["name"])
        response = JSONResponse({"ok": True})
        response.set_cookie(
            "studio", token, max_age=43200, httponly=True, secure=bool(origin), samesite="strict"
        )
        return response

    @app.post("/api/logout")
    def logout(request: Request):
        if cloud:
            return cloud.logout(request)
        with store.open(True) as db:
            db.sql("DELETE FROM sessions WHERE token=?", sha(request.cookies.get("studio", "")))
        response = JSONResponse({"ok": True})
        response.delete_cookie("studio")
        return response

    @app.get("/api/team")
    def team(user=Depends(actor)):
        if cloud:
            return cloud.rpc(user, "team")
        with store.open() as db:
            return db.all("SELECT id,name,role,active,created_at FROM members ORDER BY created_at")

    @app.post("/api/invite/{role}")
    def invite(role: str, user=allow(OWNER)):
        require(role in ROLES and role != "owner", "Geçersiz rol.")
        code = secrets.token_urlsafe(24)
        if cloud:
            cloud.rpc(user, "invite", role=role, digest=sha(code))
            return {"code": code}
        with store.open(True) as db:
            db.sql(
                "INSERT INTO invites VALUES(?,?,?,?)",
                sha(code),
                role,
                int(time.time()) + 86400,
                user["id"],
            )
            db.audit(user, "Davet oluşturuldu", ROLES[role])
        return {"code": code}

    @app.post("/api/team/{mid}/toggle")
    def toggle(mid: str, user=allow(OWNER)):
        if cloud:
            return cloud.rpc(user, "toggle", target=mid)
        with store.open(True) as db:
            require(
                mid != user["id"] and db.one("SELECT id FROM members WHERE id=? AND role<>'owner'", mid),
                "Bu üye devre dışı bırakılamaz.",
            )
            db.sql("UPDATE members SET active=1-active WHERE id=?", mid)
            db.sql("DELETE FROM sessions WHERE member_id=?", mid)
            db.audit(user, "Üye durumu değişti", mid)
        return {"ok": True}

    @app.post("/api/team/{mid}/role/{role}")
    def role_change(mid: str, role: str, user=allow(OWNER)):
        require(role in ROLES and role != "owner" and mid != user["id"], "Geçersiz rol.")
        if cloud:
            return cloud.rpc(user, "role", target=mid, role=role)
        with store.open(True) as db:
            require(
                db.one("SELECT id FROM members WHERE id=? AND role<>'owner'", mid),
                "Üye bulunamadı.",
                404,
            )
            db.sql("UPDATE members SET role=? WHERE id=?", role, mid)
            db.sql("DELETE FROM sessions WHERE member_id=?", mid)
            db.audit(user, "Rol değişti", mid + " · " + role)
        return {"ok": True}

    @app.get("/api/audit")
    def audit(user=allow(OWNER)):
        if cloud:
            return cloud.rpc(user, "audit")
        with store.open() as db:
            return db.all("""SELECT a.*,m.name,d.title FROM audit_events a JOIN members m ON m.id=a.member_id
                             LEFT JOIN datasets d ON d.id=a.dataset_id ORDER BY a.happened DESC LIMIT 300""")

    def upgrade_summary(summary):
        # Old summaries already contain disjoint rejected, erroneous and
        # approved-without-errors counts. Derive ready pending without reading
        # any processed snapshot or writing a new dataset revision.
        if "pending_total" not in summary:
            summary["pending_total"] = summary["pending"]
            summary["pending"] = max(0, summary["total"] - summary["rejected"]
                                     - summary["issues"] - summary["approved"])
        return summary

    @app.get("/api/datasets")
    def datasets(archived: bool = False, user=allow(READER)):
        require(not archived or user["role"] == "owner", "Arşiv yöneticiye özeldir.", 403)
        if cloud:
            data = [d for d in cloud.rpc(user, "datasets") if bool(d["summary"].get("archived")) == archived]
            for d in data:
                d["summary"] = upgrade_summary(d["summary"])
            return data
        with store.open() as db:
            data = db.all("""SELECT d.id,d.title,d.kind,d.revision,d.updated_at,d.summary,m.name,
                         (SELECT count(*) FROM releases WHERE dataset_id=d.id) AS versions
                         FROM datasets d JOIN members m ON m.id=d.author ORDER BY d.updated_at DESC""")
            for d in data:
                d["summary"] = upgrade_summary(json.loads(d["summary"]))
        return [d for d in data if bool(d["summary"].get("archived")) == archived]

    @app.get("/api/template/{kind}")
    def template(kind: str, format: str = "csv", user=allow(READER)):
        require(kind in ingest.KINDS, "Tür geçersiz.")
        require(format in ("csv", "csv-example", "jsonl", "xlsx", "xlsx-example"), "Geçersiz şablon biçimi.")
        content, ext, media = templates.download(kind, format)
        suffix = "-example" if format in ("csv-example", "xlsx-example", "jsonl") else ""
        return as_file(content, kind + suffix + "." + ext, media)

    @app.get("/api/template/{kind}/prompt")
    def preparation_prompt(kind: str, user=allow(READER)):
        require(kind in ingest.KINDS, "Tür geçersiz.")
        return {"version": templates.VERSION, "prompt": templates.prompt(kind)}

    @app.get("/api/schema/presets")
    def schema_presets(user=allow(OWNER)):
        return custom_schema.presets()

    @app.post("/api/schema/compile")
    def schema_compile(body: SchemaCompile, user=allow(OWNER)):
        return custom_schema.compile_records(body.definition, body.records)

    @app.post("/api/datasets")
    def upload(
        title: str = Form("", max_length=140),
        kind: str = Form("question"),
        file: UploadFile | None = File(None),
        answer_key: UploadFile | None = File(None),
        demo: bool = Form(False),
        rights: bool = Form(False),
        source: str = Form("", max_length=500),
        subject: str = Form("", max_length=150),
        topic: str = Form("", max_length=250),
        program: str = Form("", max_length=80),
        source_type: str = Form("unknown", max_length=30),
        permission_basis: str = Form("", max_length=500),
        grade: str = Form("", max_length=4),
        curriculum_version: str = Form("", max_length=80),
        did: str = Form(""),
        revision: int = Form(0),
        user=allow(WRITER),
    ):
        if demo:
            require(not did, "Örnek veriyi yeni bir sette açın.")
            name, blob, title, kind, source, rights = (
                "ornek.csv",
                DEMO.encode(),
                "TYT Matematik · Örnek",
                "question",
                "Özgün alıştırma",
                True,
            )
        else:
            require(file and file.filename, "Dosya seçin.")
            name, blob = (
                Path(file.filename.replace("\\", "/")).name[:240],
                file.file.read(ingest.LIMIT + 1),
            )
        require(source_type in ("unknown", "original", "synthetic", "open", "licensed"), "Kaynak türü geçersiz.")
        if demo:
            source_type = "original"
        if rights and source_type in ("open", "licensed"):
            require(permission_basis.strip(), "Lisansı veya izin dayanağını belirtin.")
        ref = source.strip() or name
        rows = ingest.parse(
            name,
            blob,
            kind,
            dict(
                source_ref=ref,
                subject="" if kind == "question" and ingest.key(subject) in ("karma", "otomatik") else subject,
                topic="" if ingest.key(topic) in ("karma", "otomatik") else topic,
                program=program,
                grade=grade,
                curriculum_version=curriculum_version,
            ),
        )
        supplemental = None
        if answer_key and answer_key.filename:
            require(
                not demo and kind == "question",
                "Cevap anahtarı yalnızca soru setlerinde kullanılabilir.",
            )
            key_name = Path(answer_key.filename.replace("\\", "/")).name[:240]
            key_blob = answer_key.file.read(ingest.LIMIT + 1)
            require(
                len(blob) + len(key_blob) <= ingest.LIMIT,
                "İki dosyanın toplamı 15 MB sınırını aşmamalı.",
            )
            ingest.match_answers(rows, key_name, key_blob)
            supplemental = (identifier() if cloud else uid(), key_name, sha(key_blob), key_blob)
        sid, checksum = (identifier() if cloud else uid()), sha(blob)
        for r in rows:
            r.update(
                rights=rights,
                source_type=source_type,
                permission_basis=permission_basis.strip(),
                source_sha=checksum,
                source=sid,
                editors=[user["id"]],
                answer_sha=supplemental[2] if supplemental else "",
            )
        if cloud:
            if did:
                d = read_set(None, user, did, revision)
                require(kind == d["kind"], "Aynı türde dosya ekleyin.")
            else:
                existing = cloud.rpc(user, "lookup_upload", kind=kind, digest=checksum,
                                     answer_digest=supplemental[2] if supplemental else "")
                if existing:
                    return {**existing, "reused": True}
                did = identifier()
                d = dict(
                    id=did,
                    title=title.strip() or Path(name).stem[:140],
                    kind=kind,
                    rows=[],
                    locks={},
                    revision=0,
                    sources=[],
                )
            sources = [(sid, name, blob)]
            if supplemental:
                sources.append((supplemental[0], supplemental[1], supplemental[3]))
            digests = {x["digest"] for x in d["sources"]}
            for _, _, content in sources:
                require(sha(content) not in digests, "Bu dosya daha önce eklendi.", 409)
                digests.add(sha(content))
            require(
                len(rows) + len(d["rows"]) <= ingest.MAX_ROWS, "Bir sette en fazla 3.000 kayıt olabilir."
            )
            d["rows"].extend(rows)
            cloud.save(user, d, "upload", f"{name} · {len(rows)} kayıt", sources=sources)
            return {"id": did, "summary": d["summary"]}
        with store.open(True) as db:
            if did:
                d = read_set(db, user, did, revision)
                require(kind == d["kind"], "Aynı türde dosya ekleyin.")
                require(
                    not db.one("SELECT id FROM sources WHERE dataset_id=? AND digest=?", did, checksum),
                    "Bu dosya daha önce eklendi.",
                    409,
                )
                require(
                    len(rows) + len(d["rows"]) <= ingest.MAX_ROWS,
                    "Bir sette en fazla 3.000 kayıt olabilir.",
                )
            else:
                # Store serializes writers in both SQLite and PostgreSQL.
                candidates = db.all(
                    """SELECT d.id,d.summary FROM datasets d JOIN sources s ON d.id=s.dataset_id
                       WHERE d.kind=? AND s.digest=? ORDER BY d.updated_at DESC, d.id""",
                    kind, checksum,
                )
                for item in candidates:
                    summary = json.loads(item["summary"])
                    if summary.get("archived"):
                        continue
                    payload = db.one("SELECT payload FROM datasets WHERE id=?", item["id"])
                    if any(r["source_sha"] == checksum and
                           r.get("answer_sha", "") == (supplemental[2] if supplemental else "")
                           for r in json.loads(payload["payload"])["rows"]):
                        return {"id": item["id"], "summary": upgrade_summary(summary), "reused": True}
                did = uid()
                title = title.strip() or Path(name).stem[:140]
                db.sql(
                    "INSERT INTO datasets VALUES(?,?,?,?,?,?,?,?,?)",
                    did,
                    title,
                    kind,
                    user["id"],
                    now(),
                    now(),
                    0,
                    "{}",
                    "{}",
                )
                d = dict(id=did, kind=kind, rows=[], locks={}, revision=0)
            d["rows"].extend(rows)
            db.sql(
                "INSERT INTO sources VALUES(?,?,?,?,?,?,?)",
                sid,
                did,
                name,
                checksum,
                blob,
                user["id"],
                now(),
            )
            if supplemental:
                key_id, key_name, key_sha, key_blob = supplemental
                require(
                    not db.one("SELECT id FROM sources WHERE dataset_id=? AND digest=?", did, key_sha),
                    "Cevap anahtarı daha önce eklendi.",
                    409,
                )
                db.sql(
                    "INSERT INTO sources VALUES(?,?,?,?,?,?,?)",
                    key_id,
                    did,
                    key_name,
                    key_sha,
                    key_blob,
                    user["id"],
                    now(),
                )
            save(db, d)
            db.audit(user, "Kaynak eklendi", f"{name} · {len(rows)} kayıt", did)
        return {"id": did, "summary": d["summary"]}

    @app.get("/api/datasets/{did}")
    def dataset(did: str, user=allow(READER)):
        if cloud:
            d = read_set(None, user, did)
            d.pop("locks")
            return d
        with store.open() as db:
            d = read_set(db, user, did)
            d.pop("locks")
            d["sources"] = db.all(
                "SELECT id,name,digest,created_at FROM sources WHERE dataset_id=?", did
            )
            return d

    @app.post("/api/datasets/{did}/archive")
    def archive(did: str, body: DraftUpdate, user=allow(OWNER)):
        require(body.confirm, "Taslağı kaldırmayı onaylayın.")
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            versions = d["versions"] if cloud else db.one(
                "SELECT count(*) AS n FROM releases WHERE dataset_id=?", did
            )["n"]
            require(not versions and not any(r["state"] == "approved" for r in d["rows"]),
                    "Onaylı kayıt veya yayımlanmış paket içeren set kaldırılamaz.", 409)
            d["archived"] = True
            if cloud:
                cloud.save(user, d, "edit", "Taslak arşivlendi")
            else:
                save(db, d)
                db.audit(user, "Taslak arşivlendi", "Ham kaynak ve geçmiş korundu", did)
        return {"ok": True}

    @app.post("/api/datasets/{did}/restore")
    def restore(did: str, body: DraftUpdate, user=allow(OWNER)):
        require(body.confirm, "Geri yüklemeyi onaylayın.")
        with unit(True) as db:
            d = cloud.load(user, did, body.revision) if cloud else get_dataset(db, did, body.revision)
            require(d.get("archived"), "Bu set arşivde değil.", 409)
            d["archived"] = False
            if cloud:
                cloud.save(user, d, "edit", "Taslak arşivden geri yüklendi")
            else:
                save(db, d)
                db.audit(user, "Taslak geri yüklendi", "", did)
        return {"ok": True}

    @app.post("/api/datasets/{did}/self-check/{rid}")
    def self_check(did: str, rid: str, body: DraftUpdate, user=allow(OWNER)):
        require(body.confirm, "Öz kontrolü doğrulayın.")
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            r = locate(d, rid)
            require(r["state"] == "pending" and not r["errors"] and user["id"] in r["editors"],
                    "Yalnızca kendi hazırladığınız hatasız taslakta öz kontrol yapılabilir.", 409)
            r["self_checked"] = user["id"]
            if cloud:
                cloud.save(user, d, "edit", "Yönetici öz kontrolü (bağımsız onay değil) · " + rid)
            else:
                save(db, d)
                db.audit(user, "Yönetici öz kontrolü", rid, did)
        return {"ok": True}

    @app.post("/api/datasets/{did}/infer-topics")
    def infer_topics(did: str, body: Version, user=allow(WRITER)):
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            require(d["kind"] == "question", "Otomatik konu önerisi soru setleri içindir.")
            changed = 0
            for r in d["rows"]:
                if r["state"] != "pending":
                    continue
                patch = ingest.infer_question_metadata(r["data"])
                if not patch:
                    continue
                r["data"].update(patch)
                r.pop("self_checked", None)
                r["inferred_fields"] = sorted(set(r.get("inferred_fields", ())) | set(patch))
                if user["id"] not in r["editors"]:
                    r["editors"].append(user["id"])
                changed += 1
            if changed:
                if cloud:
                    cloud.save(user, d, "edit", f"{changed} kayda yerel konu önerisi")
                else:
                    save(db, d)
                    db.audit(user, "Konu önerileri tamamlandı", str(changed), did)
            missing = sum(r["state"] == "pending" and not r["data"]["topic"].strip() for r in d["rows"])
        return {"changed": changed, "missing": missing}

    @app.post("/api/datasets/{did}/topic-batch")
    def export_topic_batch(did: str, body: TopicExport, user=allow(WRITER)):
        require(body.confirm, "Dışarı aktarma ve kaynak paylaşım iznini doğrulayın.")
        with unit() as db:
            d = read_set(db, user, did, body.revision)
            require(d["kind"] == "question", "Konu sınıflandırma soru setleri içindir.")
            return topic_batch.export(d)

    @app.post("/api/datasets/{did}/topic-batch/preview")
    def preview_topic_batch(did: str, body: TopicImport, user=allow(WRITER)):
        require(body.dataset_id == did, "Öneri dosyası farklı veri setine ait.")
        with unit() as db:
            d = read_set(db, user, did, body.revision)
            require(d["kind"] == "question", "Konu sınıflandırma soru setleri içindir.")
            changes = topic_batch.validate(d, body.catalog_version, [s.model_dump() for s in body.suggestions])
            return {"changes": [{"id": row["id"], "number": row["number"],
                                 "question": row["data"]["question_text"][:240],
                                 **patch} for row, patch in changes]}

    @app.post("/api/datasets/{did}/topic-batch/apply")
    def apply_topic_batch(did: str, body: TopicImport, user=allow(WRITER)):
        require(body.confirm and body.dataset_id == did, "İnceleme onayı ve doğru veri seti gerekli.")
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            require(d["kind"] == "question", "Konu sınıflandırma soru setleri içindir.")
            changes = topic_batch.validate(d, body.catalog_version, [s.model_dump() for s in body.suggestions])
            require(changes, "Uygulanabilir öneri yok.")
            for row, patch in changes:
                row["data"].update(patch)
                row["inferred_fields"] = sorted(set(row.get("inferred_fields", ())) | set(patch))
                row["topic_catalog_version"] = topic_batch.VERSION
                row.pop("self_checked", None)
                if user["id"] not in row["editors"]:
                    row["editors"].append(user["id"])
            detail = f"{topic_batch.VERSION} · {len(changes)} kayıt"
            if cloud:
                cloud.save(user, d, "edit", "Toplu konu önerileri · " + detail)
            else:
                save(db, d)
                db.audit(user, "Toplu konu önerileri", detail, did)
        return {"changed": len(changes)}

    @app.post("/api/datasets/{did}/source-rights")
    def source_rights(did: str, body: DraftUpdate, user=allow(WRITER)):
        require(body.confirm, "Kaynağın kullanım hakkını doğrulayın.")
        require(body.source_id and body.source_type in ("original", "synthetic", "open", "licensed"),
                "Kaynak ve izin dayanağını seçin.")
        if body.source_type in ("open", "licensed"):
            require(body.permission_basis.strip(), "Lisansı veya izin dayanağını belirtin.")
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            rows = [r for r in d["rows"] if r["source"] == body.source_id
                    and r["state"] == "pending" and not r["rights"]]
            require(rows, "Bu kaynağa ait izin bekleyen taslak bulunamadı.", 409)
            for r in rows:
                r.pop("self_checked", None)
                r.update(rights=True, source_type=body.source_type,
                         permission_basis=body.permission_basis.strip())
                if user["id"] not in r["editors"]:
                    r["editors"].append(user["id"])
            detail = f"{body.source_id} · {len(rows)} kayıt · {body.source_type}"
            if cloud:
                cloud.save(user, d, "edit", "Toplu kaynak izin beyanı · " + detail)
            else:
                save(db, d)
                db.audit(user, "Toplu kaynak izin beyanı", detail, did)
        return {"changed": len(rows)}

    @app.get("/api/source/{sid}")
    def original(sid: str, user=allow(READER)):
        with unit() as db:
            s = (
                cloud.source(user, sid)
                if cloud
                else db.one("SELECT name,content FROM sources WHERE id=?", sid)
            )
            require(s, "Kaynak bulunamadı.", 404)
            ext = Path(s["name"]).suffix.lower()
            return as_file(s["content"], "source-" + sid[:8] + ext, "application/octet-stream")

    @app.get("/api/source/{sid}/preview/{page}")
    def preview(sid: str, page: int, user=allow(READER)):
        with unit() as db:
            s = (
                cloud.source(user, sid)
                if cloud
                else db.one("SELECT name,content FROM sources WHERE id=?", sid)
            )
        require(s, "Kaynak bulunamadı.", 404)
        return Response(ingest.preview(s["name"], s["content"], page), media_type="image/png")

    @app.get("/api/datasets/{did}/sheet")
    def review_sheet(did: str, format: str = "csv", user=allow(READER)):
        require(format in ("csv", "xlsx"), "Geçersiz çıktı biçimi.")
        with unit() as db:
            d = read_set(db, user, did)
            if format == "xlsx":
                return as_file(package.review_xlsx(d["rows"], d["kind"]), "review-DRAFT-" + did[:8] + ".xlsx", XLSX_MEDIA)
            return as_file(package.sheet(d["rows"], d["kind"]), "review-" + did[:8] + ".csv", "text/csv")

    @app.post("/api/datasets/{did}/edit/{rid}")
    def edit(did: str, rid: str, body: Edit, user=allow(WRITER)):
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            r = locate(d, rid)
            require(
                body.data.keys() == r["data"].keys()
                and all(len(v) <= 24000 for v in body.data.values()),
                "Alan listesi veya uzunluğu hatalı.",
            )
            # Legacy snapshots have no row key. Preserve an unambiguous match before
            # editing even a rejected row. The owner verifies history at publication.
            if d["locks"] and not d.get("lock_version"):
                keys = lock_keys(d["kind"], rid, r["data"], r.get("lineage_id"))
                matches = {d["locks"][k] for k in keys if k in d["locks"]}
                if len(matches) == 1:
                    d["locks"].setdefault("row:" + rid, matches.pop())
            data = {k: ingest.clean(v, k) for k, v in body.data.items()}
            r.pop("self_checked", None)
            r.pop("owner_approved_by", None)
            r["inferred_fields"] = [k for k in r.get("inferred_fields", []) if data[k] == r["data"][k]]
            r.update(
                data=data,
                rights=body.rights,
                split_hint=body.split,
                state="pending",
                reviewer=None,
                note="",
                original_checked=False,
            )
            if body.ai_used and ai:
                r["ai"] = dict(model=ai, prompt=assistance.VERSION)
            if user["id"] not in r["editors"]:
                r["editors"].append(user["id"])
            if cloud:
                cloud.save(user, d, "edit", rid)
                return {"ok": True}
            save(db, d)
            db.audit(user, "Kayıt düzenlendi", rid, did)
        return {"ok": True}

    @app.post("/api/datasets/{did}/suggest/{rid}")
    def suggest(did: str, rid: str, body: Version, user=allow(WRITER)):
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            r = locate(d, rid)
            require(r["rights"] and ai, "Kaynak izni ve AI bağlantısı gerekli.")
            if cloud:
                cloud.rpc(user, "suggest", did=did, detail=rid)
            else:
                db.audit(user, "AI önerisi istendi", rid, did)
        return assistance.propose(d["kind"], r)

    @app.post("/api/datasets/{did}/fill")
    def fill(did: str, body: ApplySuggestions, user=allow(WRITER)):
        require(ai, "Model ayarı gerekli.")
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            permitted = {"subject", "topic"}
            if d["kind"] == "question":
                permitted.update(("correct_answer", "solution"))
            for rid, patch in body.changes.items():
                r = locate(d, rid)
                require(
                    r["state"] == "pending" and r["rights"] and patch and patch.keys() <= permitted,
                    "Yalnızca izinli taslaklardaki eksik alanlar tamamlanabilir.",
                )
                for k, v in patch.items():
                    require(
                        not r["data"][k].strip() and 0 < len(v) <= 12000 and v.strip(),
                        "Mevcut alanın üzerine yazılamaz. Öneriyi kontrol edin.",
                    )
                    r["data"][k] = ingest.clean(v, k)
                if user["id"] not in r["editors"]:
                    r["editors"].append(user["id"])
                r.pop("self_checked", None)
                r.update(ai=dict(model=ai, prompt=assistance.VERSION), note="", reviewer=None)
            if cloud:
                cloud.save(user, d, "fill", ", ".join(body.changes))
                return {"ok": True}
            save(db, d)
            db.audit(user, "Eksik alanlar dolduruldu", ", ".join(body.changes), did)
        return {"ok": True}

    @app.post("/api/datasets/{did}/review")
    def decide(did: str, body: Decision, user=allow(REVIEW)):
        require(body.decision in ("approved", "rejected", "pending"), "Karar geçersiz.")
        if body.decision == "rejected":
            require(body.note.strip(), "Ret gerekçesini yazın.")
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            selected = set(body.ids)
            records = [r for r in d["rows"] if r["id"] in selected]
            require(len(selected) == len(records), "Kayıt bulunamadı.")
            own_count = 0
            for r in records:
                r.pop("owner_approved_by", None)
                if body.decision == "approved":
                    require(
                        r["method"] != "OCR" or body.original_checked,
                        "OCR metnini asıl görselle karşılaştırıp doğrulayın.",
                    )
                    if user["id"] in r["editors"]:
                        require(user["role"] == "owner" and body.owner_approval,
                                "Kendi kaydınız için açık yönetici onayı gereklidir.", 403)
                        r["owner_approved_by"] = user["id"]
                        own_count += 1
                    require(
                        r["state"] == "pending" and not r["errors"] and body.checked,
                        "Önce hataları giderip akademik kontrolü doğrulayın.",
                    )
                r.pop("self_checked", None)
                r["original_checked"] = bool(body.decision == "approved" and body.original_checked)
                r.update(
                    state=body.decision,
                    note=body.note.strip(),
                    reviewer=user["id"] if body.decision != "pending" else None,
                )
            mode = f" · Yönetici kendi kaydını onayladı ({own_count})" if own_count else ""
            if cloud:
                cloud.save(
                    user,
                    d,
                    "review",
                    body.decision + mode + " · " + body.note + " · " + ", ".join(sorted(selected)),
                )
                return {"ok": True}
            save(db, d)
            db.audit(
                user,
                {"approved": "Onaylandı", "rejected": "Reddedildi", "pending": "Yeniden açıldı"}[
                    body.decision
                ],
                f"{len(records)} kayıt{mode} · {body.note.strip()} · {', '.join(sorted(selected))}",
                did,
            )
        return {"ok": True}

    @app.post("/api/datasets/{did}/release")
    def publish(did: str, body: Version, user=allow(OWNER)):
        with unit(True) as db:
            d = read_set(db, user, did, body.revision)
            if cloud:
                version = d["versions"] + 1
            else:
                version = db.one("SELECT count(*) AS n FROM releases WHERE dataset_id=?", did)["n"] + 1
                require(
                    not db.one(
                        "SELECT id FROM releases WHERE dataset_id=? AND revision=?", did, body.revision
                    ),
                    "Bu sürüm zaten paketlendi.",
                    409,
                )
            require(not body.parquet or parquet_enabled, "Parquet için pyarrow kurulmalı.")
            restore_history(db, cloud, user, d, version - 1)
            rows = [r for r in d["rows"] if r["state"] != "rejected"]
            for r in rows:
                bind_split(d["locks"], r["keys"], r["split"])
            blob, manifest = package.build(d, rows, version, body.parquet)
            d["lock_version"] = 1
            if cloud:
                release = identifier()
                cloud.save(
                    user,
                    d,
                    "publish",
                    f"v{version} · {len(rows)} kayıt",
                    release=(release, blob, manifest),
                )
                return {"id": release}
            save(db, d, advance=False)
            release = uid()
            db.sql(
                "INSERT INTO releases VALUES(?,?,?,?,?,?,?,?,?)",
                release,
                did,
                version,
                d["revision"],
                now(),
                sha(blob),
                dump(manifest),
                blob,
                user["id"],
            )
            db.audit(user, "Sürüm oluşturuldu", f"v{version} · {len(rows)} kayıt", did)
        return {"id": release}

    @app.get("/api/releases")
    def releases(user=Depends(actor)):
        if cloud:
            return cloud.rpc(user, "releases")
        with store.open() as db:
            result = db.all("""SELECT r.id,r.dataset_id,r.revision,r.version,r.details,r.digest,r.created_at,d.title,d.kind
                               FROM releases r JOIN datasets d ON d.id=r.dataset_id ORDER BY r.created_at DESC""")
            for item in result:
                item["details"] = json.loads(item["details"])
            return result

    @app.get("/api/releases/{release}/zip")
    def download(release: str, user=allow(ENGINEER)):
        if cloud:
            item = cloud.rpc(user, "download", target=release)
            data = cloud.read(user, item)
            return as_file(data, f"dataset-{release[:8]}-v{item['version']}.zip", "application/zip")
        with store.open(True) as db:
            item = db.one("SELECT * FROM releases WHERE id=?", release)
            require(item, "Sürüm bulunamadı.", 404)
            require(sha(item["content"]) == item["digest"], "Dosya özeti uyuşmadı.", 409)
            db.audit(user, "Paket indirildi", release, item["dataset_id"])
        return as_file(
            item["content"], f"dataset-{release[:8]}-v{item['version']}.zip", "application/zip"
        )

    @app.get("/api/releases/{release}/xlsx")
    def download_excel(release: str, user=allow(ENGINEER)):
        if cloud:
            item = cloud.rpc(user, "download", target=release)
            require(item, "Sürüm bulunamadı.", 404)
            blob = cloud.read(user, item)
            digest = item["digest"]
        else:
            with store.open(True) as db:
                item = db.one("SELECT * FROM releases WHERE id=?", release)
                require(item, "Sürüm bulunamadı.", 404)
                blob, digest = item["content"], item["digest"]
                require(sha(blob) == digest, "Dosya özeti uyuşmadı.", 409)
                excel = package.release_xlsx(blob, digest)
                db.audit(user, "Onaylı Excel indirildi", release, item["dataset_id"])
                return as_file(excel, f"dataset-{release[:8]}-v{item['version']}-approved.xlsx", XLSX_MEDIA)
        require(sha(blob) == digest, "Dosya özeti uyuşmadı.", 409)
        return as_file(package.release_xlsx(blob, digest),
                       f"dataset-{release[:8]}-v{item['version']}-approved.xlsx", XLSX_MEDIA)

    @app.get("/api/experiments")
    def experiments(user=allow(ENGINEER)):
        if cloud:
            return cloud.rpc(user, "experiments")
        with store.open() as db:
            return db.all("""SELECT e.*,m.name,r.version,d.title FROM experiments e JOIN members m ON m.id=e.member_id
             JOIN releases r ON r.id=e.release_id JOIN datasets d ON d.id=r.dataset_id ORDER BY e.created_at DESC""")

    @app.post("/api/releases/{release}/experiment")
    def experiment(release: str, body: Run, user=allow(ENGINEER)):
        if cloud:
            return cloud.rpc(user, "experiment", target=release, **body.model_dump())
        with store.open(True) as db:
            item = db.one("SELECT dataset_id FROM releases WHERE id=?", release)
            require(item, "Sürüm bulunamadı.", 404)
            db.sql(
                "INSERT INTO experiments VALUES(?,?,?,?,?,?,?,?,?)",
                uid(),
                release,
                user["id"],
                now(),
                body.model,
                body.platform,
                body.strategy,
                body.checkpoint,
                body.metrics,
            )
            db.audit(user, "Deney kaydedildi", body.model, item["dataset_id"])
        return {"ok": True}

    @app.get("/")
    def home():
        return FileResponse(web / "index.html")

    app.mount("/web", StaticFiles(directory=web), name="web")
    # Match Cloudflare's web/ output root. Keep /web for previously cached HTML.
    app.mount("/", StaticFiles(directory=web), name="assets")
    return app
