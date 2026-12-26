"""Optional local UI regression. Run python -m tests.browser_status with Playwright Chromium."""

import json
import os
import re
import socket
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import uvicorn
from playwright.sync_api import expect, sync_playwright

from studio.api import create_app


def exercise_static_host(browser):
    """Use the published web/ layout and intercept every request locally."""
    site = "https://dataset-studio.turkishtechcommunity.com"
    web = Path(__file__).resolve().parents[1] / "web"
    for status in (200, 404):
        page = browser.new_page()
        assets = set()

        def serve(route):
            url = route.request.url
            if url == site + "/api/session":
                return route.fulfill(status=status, path=web / "index.html")
            path = urlsplit(url).path
            if path not in {"/", "/mark.svg", "/style.css", "/ui.js", "/batch.js", "/app.js", "/actions.js"}:
                return route.abort()
            assets.add(path)
            return route.fulfill(path=web / (path[1:] or "index.html"))

        page.route("**/*", serve)
        page.goto(site + "/")
        expect(page.get_by_role("heading", name="Dataset Studio açılamadı")).to_be_visible(timeout=7000)
        expect(page.get_by_role("button", name="Yeniden dene")).to_be_visible()
        assert page.url == site + "/"
        assert {"/style.css", "/ui.js", "/app.js", "/batch.js", "/actions.js"} <= assets
        page.close()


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
    page.get_by_role("button", name="Kılavuz", exact=True).click()
    expect(page.get_by_role("heading", name="Yöntem 1 — Şablon ve harici yapay zekâ")).to_be_visible()
    expect(page.get_by_role("heading", name="Yöntem 2 — Ham dosyayı doğrudan işle")).to_be_visible()
    expect(page.locator(".workflowDiagram")).to_have_count(2)
    expect(page.locator(".workflowDiagram").nth(0).locator("li")).to_have_count(8)
    expect(page.locator(".workflowDiagram").nth(1).locator("li")).to_have_count(7)
    expect(page.get_by_role("link", name="Colab’ı aç")).to_have_attribute("href", "https://colab.research.google.com/")
    expect(page.get_by_role("link", name="Kaggle’ı aç")).to_have_attribute("href", "https://www.kaggle.com/code")
    expect(page.get_by_role("link", name="Model içe aktarma rehberi")).to_be_visible()
    page.get_by_role("button", name="Kapat", exact=True).click()
    page.locator("[data-act=upload]").first.click()
    expect(page.get_by_text("Ham kaynak dosyanı ve şablonu kullandığın yapay zekâya birlikte ekle.")).to_be_visible()
    expect(page.locator("#preparationTools a").first).to_have_attribute("href", "/api/template/question")
    page.locator("#upload [name=kind]").select_option("curriculum")
    expect(page.locator('#preparationTools a[href$="?format=jsonl"]')).to_have_attribute(
        "href", "/api/template/curriculum?format=jsonl"
    )
    page.get_by_role("button", name="Hazır promptu göster").click()
    prompt = page.get_by_role("textbox", name="Hazır veri hazırlama promptu")
    expect(prompt).to_be_visible()
    assert "learning_outcome" in prompt.input_value()
    assert "curriculum_version" in prompt.input_value()
    expect(page.get_by_role("button", name="Promptu kopyala")).to_be_visible()
    page.locator("#upload [name=kind]").select_option("question")
    expect(page.locator("#preparationTools .preparedPrompt")).to_be_hidden()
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


def exercise_review(page):
    page.unroute("**/api/datasets")
    # The preceding fixture has one row missing permission and subject.
    page.locator('a.nav[href="#sets"]').click()
    expect(page.locator("#collection tbody tr")).to_have_count(1)
    page.locator('#collection a.dataset').click()
    expect(page.locator('[data-key="rights"]')).to_have_text("İzin eksik 1")
    page.get_by_role("link", name="Hazır prompt").click()
    expect(page.locator("#main .preparedPrompt")).to_be_visible()
    assert "question_text" in page.locator("#main .preparedPrompt textarea").input_value()
    page.locator('#main a[href="#prompts/curriculum"]').click()
    expect(page.locator("#main .preparedPrompt")).to_be_visible()
    expect(page.locator("#main .preparedPrompt textarea")).to_have_value(re.compile("learning_outcome"))
    page.locator('a.nav[href="#sets"]').click()
    page.locator("[data-act=demo]").click()
    expect(page.locator("#records tbody tr")).to_have_count(6)
    demo_url = page.url
    page.locator('a.nav[href="#sets"]').click()
    page.locator("[data-act=demo]").click()
    expect(page.locator("#notice")).to_contain_text("Mevcut set açıldı")
    expect(page).to_have_url(demo_url)
    expect(page.locator("#records tbody tr")).to_have_count(6)
    page.locator('a.nav[href="#sets"]').click()
    expect(page.locator("#collection tbody tr")).to_have_count(2)
    page.locator('.stats a[href="#review"]').click()
    expect(page.locator("#collection tbody tr")).to_have_count(1)
    page.locator("#collection a.dataset").click()
    expect(page.locator("#records tbody tr")).to_have_count(4)
    expect(page.locator(".tab.on")).to_have_text("Onay bekleyen 4")
    page.locator("#records .textbtn").first.click()
    page.locator('#decision input[name="checked"]').check()
    page.get_by_role("button", name="Yönetici olarak onayla").click()
    expect(page.locator("#records tbody tr")).to_have_count(3)
    expect(page.locator(".tab.on")).to_have_text("Onay bekleyen 3")
    page.locator('[data-act=filter][data-key=issues]').click()
    expect(page.locator("#records tbody tr")).to_have_count(2)
    page.locator("#records .textbtn").last.click()
    page.locator('#edit textarea[name="solution"]').fill("21 / 3 = 7")
    page.locator('#edit [type=submit]').click()
    expect(page.locator("#decision [data-act=approved]")).to_be_visible()
    page.get_by_role("button", name="Kapat", exact=True).click()
    page.locator('a.nav[href="#sets"]').click()
    expect(page.locator("#collection tbody tr")).to_have_count(2)
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator('#collection [data-act=archiveDraft]').click()
    expect(page.locator("#collection tbody tr")).to_have_count(1)
    page.locator("[data-act=archivedDrafts]").click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("[data-act=restoreDraft]").click()
    expect(page.locator("#collection tbody tr")).to_have_count(2)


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
                exercise_static_host(browser)
                page = browser.new_page()
                page.set_default_timeout(5000)
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.02)
                # A static host can fall back to HTML with HTTP 200 for a missing API.
                page.route(
                    "**/api/session",
                    lambda route: route.fulfill(status=200, content_type="text/html", body="<html></html>"),
                    times=1,
                )
                page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}")
                expect(page.get_by_role("heading", name="Dataset Studio açılamadı")).to_be_visible()
                expect(page.locator("#auth")).to_have_count(0)
                page.get_by_role("button", name="Yeniden dene").click()
                exercise(page)
                exercise_review(page)
                browser.close()
                print("PASS: status, prompts, upload, editing, repeat demo, filters, owner approval, archive and restore")
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
