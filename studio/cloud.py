"""Supabase adapter. Keep access/refresh tokens on one Python server, outside browser storage."""

import json
import os
import secrets
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from fastapi import HTTPException
from fastapi.responses import JSONResponse

from .db import sha
from .quality import inspect, overview

RAW = "studio-raw"
PROCESSED = "studio-processed"
APPROVED = "studio-approved"


def identifier():
    return str(uuid4())


class Member(dict):
    """Only public fields are serialized by FastAPI."""

    def __init__(self, fields, token):
        super().__init__(fields)
        self.token = token


class Session:
    def __init__(self, tokens):
        self.lock = threading.Lock()
        self.end = time.time() + 43200
        self.replace(tokens)

    def replace(self, tokens):
        self.access = tokens["access_token"]
        self.refresh = tokens["refresh_token"]
        self.expiry = time.time() + int(tokens["expires_in"])


class Cloud:
    def __init__(self):
        self.url = os.getenv("STUDIO_SUPABASE_URL", "").rstrip("/")
        self.key = os.getenv("STUDIO_SUPABASE_PUBLISHABLE_KEY", "")
        self.server = os.getenv("STUDIO_SUPABASE_SERVER_TOKEN", "")
        parts = urlsplit(self.url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or not parts.hostname.endswith(".supabase.co")
            or parts.path
            or parts.query
            or parts.username
            or parts.fragment
            or not self.key.startswith("sb_publishable_")
            or len(self.server) < 32
            or os.getenv("STUDIO_DATABASE_URL")
        ):
            raise RuntimeError(
                "Supabase ortam ayarlarını kontrol edin. Aynı anda tek bağlantı modu kullanılabilir."
            )
        self.http = httpx.Client(
            base_url=self.url,
            timeout=60,
            proxy=os.getenv("HTTPS_PROXY") or None,
            headers={"apikey": self.key},
            follow_redirects=False,
        )
        self.sessions = {}
        self.lock = threading.Lock()

    def request(self, method, path, token=None, *, body=None, content=None, mime=None, gateway=False):
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + token
        if gateway:
            headers["x-studio-server"] = self.server
        if mime:
            headers["Content-Type"] = mime
        try:
            result = self.http.request(method, path, headers=headers, json=body, content=content)
        except httpx.HTTPError as exc:
            raise HTTPException(
                503, "Supabase yanıt vermiyor. Veriyi yenileyip tekrar deneyin."
            ) from exc
        if not result.is_success:
            try:
                data = result.json()
            except ValueError:
                data = {}
            msg = data.get("message", "") if isinstance(data, dict) else ""
            if result.status_code == 429:
                raise HTTPException(429, "İstek sınırına ulaşıldı. Biraz bekleyin.")
            if path.startswith("/auth/"):
                raise HTTPException(401, "E-posta, doğrulama veya parola geçersiz. Oturumunu tekrar aç.")
            if result.status_code in (401, 403):
                if msg == "membership":
                    raise HTTPException(403, "Aktif üyelik bulunamadı. İlk girişte davet kodunu kullan.")
                if msg == "invite":
                    raise HTTPException(403, "Kod geçersiz, kullanılmış veya süresi dolmuş.")
                raise HTTPException(result.status_code, "Bu işlem için erişim sağlanamadı.")
            if result.status_code == 409:
                raise HTTPException(409, "Sürüm veya dosya çakışması oluştu. Sayfayı yenile.")
            if result.status_code == 413:
                raise HTTPException(413, "Bulut dosya boyutu sınırı aşıldı.")
            raise HTTPException(
                502, "Supabase işlemi tamamlanamadı. Sunucu ayarları ve kayıtları kontrol edilmeli."
            )
        if method == "GET" and path.startswith("/storage/"):
            return result.content
        return result.json() if result.content else None

    def rpc(self, user, op, **args):
        return self.request(
            "POST", "/rest/v1/rpc/studio_api", user.token, body={"op": op, "args": args}, gateway=True
        )

    def login(self, mode, body, secure):
        if mode not in ("login", "join") or "@" not in body.login:
            raise HTTPException(400, "Geçerli bir e-posta adresi gerekli.")
        credentials = {"email": body.login.strip().lower(), "password": body.password}
        if mode == "join":
            if not body.invite.strip() or not body.name.strip():
                raise HTTPException(400, "İsim ve davet kodu gerekli.")
            tokens = self.request("POST", "/auth/v1/signup", body=credentials)
            if not tokens.get("access_token"):
                return {"confirmation": True}
        else:
            tokens = self.request("POST", "/auth/v1/token?grant_type=password", body=credentials)
        session = Session(tokens)
        member = Member({}, session.access)
        try:
            try:
                self.rpc(member, "me")
            except HTTPException as exc:
                if exc.status_code != 403 or not body.invite.strip():
                    raise
                if not body.name.strip():
                    raise HTTPException(400, "İlk girişte ad soyad ve davet kodu gerekli.")
                self.rpc(member, "redeem", name=body.name.strip(), digest=sha(body.invite.strip()))
        except HTTPException:
            self.logout_remote(session)
            raise
        sid = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v.end > time.time()}
            self.sessions[sha(sid)] = session
        response = JSONResponse({"ok": True})
        response.set_cookie(
            "studio", sid, max_age=43200, httponly=True, secure=secure, samesite="strict"
        )
        return response

    def actor(self, request):
        key = sha(request.cookies.get("studio", ""))
        with self.lock:
            session = self.sessions.get(key)
        if not session or session.end <= time.time():
            raise HTTPException(401, "Oturum açın.")
        with session.lock:
            if session.expiry <= time.time() + 60:
                session.replace(
                    self.request(
                        "POST",
                        "/auth/v1/token?grant_type=refresh_token",
                        body={"refresh_token": session.refresh},
                    )
                )
            member = Member({}, session.access)
        fields = self.rpc(member, "me")
        if not fields:
            raise HTTPException(401, "Üyelik bulunamadı.")
        member.update(fields)
        return member

    def logout_remote(self, session):
        with session.lock:
            try:
                self.request("POST", "/auth/v1/logout?scope=local", session.access)
            except HTTPException:
                # The caller always removes the local session even when revocation is unavailable.
                return False
        return True

    def logout(self, request):
        with self.lock:
            session = self.sessions.pop(sha(request.cookies.get("studio", "")), None)
        revoked = not session or self.logout_remote(session)
        response = JSONResponse({"ok": True, "revoked": revoked})
        response.delete_cookie("studio")
        return response

    def read(self, user, asset):
        if not asset:
            raise HTTPException(404, "Dosya bulunamadı.")
        data = self.request(
            "GET", f"/storage/v1/object/authenticated/{asset['bucket']}/{asset['path']}", user.token
        )
        if sha(data) != asset["digest"]:
            raise HTTPException(409, "Dosya bütünlük kontrolü başarısız oldu.")
        return data

    def source(self, user, sid):
        asset = self.rpc(user, "source", target=sid)
        content = self.read(user, asset)
        return dict(name=asset["name"], content=content)

    def load(self, user, did, revision=None):
        d = self.rpc(user, "dataset", did=did)
        if not d:
            raise HTTPException(404, "Veri seti bulunamadı.")
        if revision is not None and revision != d["revision"]:
            raise HTTPException(409, "Bu set değişti. Sayfayı yenileyin.")
        data = json.loads(self.read(user, d.pop("entry")))
        d.update(rows=data["rows"], locks=data["locks"], lock_version=data.get("lock_version", 0),
                 archived=bool(data.get("archived")))
        d["summary"] = overview(inspect(d))
        if d["archived"]:
            d["summary"]["archived"] = True
        return d

    def save(self, user, d, op, detail, *, sources=(), release=None):
        from .api import serialized

        before = d["revision"]
        snapshot = serialized(d).encode()
        args = dict(
            did=d["id"],
            title=d["title"],
            kind=d["kind"],
            revision=before,
            parent=d.get("current_asset"),
            summary=d["summary"],
            detail=detail,
            assets=[],
        )

        if op == "upload" and not before:
            args["prevent_duplicate"] = True

        def stage(bucket, aid, name, raw, mime):
            path = f"{user['id']}/{aid}"
            if len(raw) > 50_000_000:
                raise HTTPException(413, "Dosya 50 MB sınırını aştı.")
            self.request(
                "POST", f"/storage/v1/object/{bucket}/{path}", user.token, content=raw, mime=mime
            )
            args["assets"].append(dict(id=aid, path=path, name=name, bucket=bucket, digest=sha(raw)))
            return aid

        try:
            for sid, name, blob in sources:
                stage(RAW, sid, name, blob, "application/octet-stream")
            args["processed"] = stage(
                PROCESSED, identifier(), "records.json", snapshot, "application/json"
            )
            if release:
                rid, blob, manifest = release
                args.update(
                    target=rid,
                    details=manifest,
                    approved=stage(APPROVED, identifier(), "release.zip", blob, "application/zip"),
                )
            self.rpc(user, op, **args)
        except HTTPException:
            # Storage policies permit cleanup only for this uploader's unlinked objects.
            for obj in args["assets"]:
                try:
                    self.request(
                        "DELETE",
                        f"/storage/v1/object/{obj['bucket']}",
                        user.token,
                        body={"prefixes": [obj["path"]]},
                    )
                except HTTPException:
                    pass
            raise
