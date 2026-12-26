"""Optional local UI regression. Run python -m tests.browser_status with Playwright Chromium."""

import json
import os
import socket
import tempfile
import threading
import time
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

from studio.api import create_app


def exercise(page):
    cdp = page.context.new_cdp_session(page)

    def assert_live(role, message):
        nodes = cdp.send("Accessibility.getFullAXTree")["nodes"]
        regions = [n for n in nodes if n.get("role", {}).get("value") == role and not n["ignored"]]
        assert len(regions) == 1, regions
        properties = {p["name"]: p["value"]["value"] for p in regions[0]["properties"]}
        assert properties["live"] == ("polite" if role == "status" else "assertive")
        assert properties["atomic"]
        if role == "status":
            assert regions[0]["name"]["value"] in {"İşlem durumu", "Pencere işlem durumu"}
        if message:
            assert any(
                message in n["name"]["value"]
                for n in nodes
                if n.get("parentId") == regions[0]["nodeId"] and "name" in n
            ), message

    page.locator("#auth [name=name]").fill("Test")
    page.locator("#auth [name=login]").fill("owner")
    page.locator("#auth [name=password]").fill("LocalFixture123")
    assert_live("status", "")
    pending = []
    page.route("**/api/auth/join", lambda route: pending.append(route))
    page.locator("#auth [type=submit]").click()
    expect(page.locator("#notice")).to_have_text("İşleniyor…")
    assert_live("status", "İşleniyor…")
    pending.pop().continue_()
    expect(page.locator("#notice")).to_have_text("İşlem tamamlandı.")
    assert_live("status", "İşlem tamamlandı.")
    page.locator("[data-act=upload]").first.click()
    page.locator("#upload [type=submit]").click()
    expect(page.locator("dialog [role=alert]")).not_to_be_empty()
    assert_live("alert", page.locator("dialog [role=alert]").inner_text())
    code = "\r\nif True:\r\n    print('a  b')\r\n\t# 𝑥²  \r\n"
    page.locator("#upload [name=file]").set_input_files(
        {
            "name": "lesson.jsonl",
            "mimeType": "application/json",
            "buffer": json.dumps({"soru": "Ne yazar?", "cevap": "a  b", "çözüm": code}).encode(),
        }
    )
    page.route(
        "**/api/datasets",
        lambda route: pending.append(route) if route.request.method == "POST" else route.continue_(),
    )
    page.locator("#upload [type=submit]").click()
    expect(page.locator("dialog [role=status]")).to_have_text("İşleniyor…")
    assert_live("status", "İşleniyor…")
    pending.pop().continue_()
    expect(page.locator("#notice")).to_contain_text("1 kayıt hazırlandı")
    assert_live("status", "1 kayıt hazırlandı")
    page.locator("[data-act=open]").first.click()
    expect(page.locator("#edit [name=solution]")).to_have_value(code.replace("\r\n", "\n"))
    page.locator("#edit [name=topic]").fill("Python")
    with page.expect_request("**/edit/*") as edit:
        page.locator("#edit [type=submit]").click()
    assert edit.value.post_data_json["data"]["solution"] == code
    expect(page.locator("#notice")).to_contain_text("Kaydedildi")
    assert_live("status", "Kaydedildi")
    expect(page.locator("#notice")).to_be_empty(timeout=6000)
    assert_live("status", "")


def main():
    with (
        tempfile.TemporaryDirectory() as root,
        socket.socket() as sock,
        patch.dict(os.environ, STUDIO_SETUP_CODE="", STUDIO_ORIGIN="", STUDIO_AI_URL=""),
    ):
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(root), log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
                page = browser.new_page()
                page.set_default_timeout(5000)
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.02)
                page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}")
                exercise(page)
                browser.close()
                print("PASS: live status, modal progress, errors, upload and editor round trip")
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
