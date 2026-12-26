import os
import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from studio.api import create_app
from studio.cloud import Cloud, Member


class CloudTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(
            os.environ,
            STUDIO_BACKEND="supabase",
            STUDIO_ORIGIN="",
            STUDIO_DATABASE_URL="",
            STUDIO_SUPABASE_URL="https://example.supabase.co",
            STUDIO_SUPABASE_PUBLISHABLE_KEY="sb_publishable_example",
            STUDIO_SUPABASE_SERVER_TOKEN="x" * 40,
        )
        env.start()
        self.addCleanup(env.stop)

    def test_fail_closed(self):
        with patch.dict(os.environ, STUDIO_SUPABASE_SERVER_TOKEN=""):
            with self.assertRaises(RuntimeError):
                create_app()

    def test_session_never_sends_access_or_server_token_to_browser(self):
        app = create_app()
        paths = []

        def handler(req):
            paths.append(req.url.path)
            if req.url.path.startswith("/auth/"):
                self.assertNotIn("x-studio-server", req.headers)
                return httpx.Response(
                    200,
                    json={
                        "access_token": "private-access",
                        "refresh_token": "private-refresh",
                        "expires_in": 3600,
                    },
                )
            self.assertEqual(req.headers["Authorization"], "Bearer private-access")
            self.assertEqual(req.headers["x-studio-server"], "x" * 40)
            return httpx.Response(200, json={"id": "example", "role": "engineer", "name": "Test"})

        app.state.cloud.http.close()
        app.state.cloud.http = httpx.Client(
            base_url=app.state.cloud.url, transport=httpx.MockTransport(handler)
        )
        with TestClient(app, headers={"X-Studio": "1"}) as c:
            r = c.post(
                "/api/auth/login",
                json={"login": "test@example.invalid", "password": "dummy-test-password"},
            )
            self.assertEqual(r.status_code, 200)
            self.assertIn("HttpOnly", r.headers["set-cookie"])
            r = c.get("/api/session")
            self.assertTrue(r.json()["supabase"])
            self.assertNotIn("private-", r.text)
            self.assertNotIn("x" * 40, r.text)
            self.assertEqual(c.get("/api/datasets").status_code, 403)
            self.assertEqual(c.post("/api/logout").status_code, 200)
            self.assertIsNone(c.get("/api/session").json()["user"])
            self.assertIn("/auth/v1/logout", paths)

    def test_upload_lookup_never_stages_duplicate_or_overwrites_edits(self):
        app = create_app()
        cloud = app.state.cloud
        user = Member({"id": "test", "role": "owner"}, "fixture")
        with (
            TestClient(app, headers={"X-Studio": "1"}) as client,
            patch.object(cloud, "actor", return_value=user),
            patch.object(cloud, "rpc") as rpc,
            patch.object(cloud, "request") as storage,
        ):
            rpc.side_effect = [None, {"ok": True}]
            created = client.post("/api/datasets", data={"demo": True})
            self.assertEqual(created.status_code, 200, created.text)
            lookup, upload = rpc.call_args_list
            self.assertEqual(lookup.args[1], "lookup_upload")
            self.assertEqual(lookup.kwargs["digest"], upload.kwargs["assets"][0]["digest"])
            self.assertEqual(lookup.kwargs["answer_digest"], "")
            self.assertTrue(upload.kwargs["prevent_duplicate"])
            storage.reset_mock()
            rpc.side_effect = [created.json()]
            repeated = client.post("/api/datasets", data={"demo": True})
            self.assertEqual(repeated.json(), {**created.json(), "reused": True})
            storage.assert_not_called()

    def test_corrupted_storage_content_fails(self):
        c = Cloud()
        self.addCleanup(c.http.close)
        with patch.object(c, "request", return_value=b"changed"), self.assertRaises(HTTPException) as e:
            c.read(
                Member({}, "fixture"), dict(bucket="studio-approved", path="example", digest="0" * 64)
            )
        self.assertEqual(e.exception.status_code, 409)
