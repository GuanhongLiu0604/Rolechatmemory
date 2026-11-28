"""Real Chromium regression: candidate delete clicks, stale refusal, and retry.

Run from any directory with the project's .venv Python. Only synthetic records in
TemporaryDirectory are changed. No app import, models, real data, or screenshots.
A single owned Streamlit child is always terminated and reaped before returning.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
CHARACTER = "browser_delete_fixture"
FIRST = "浏览器测试候选甲：喜欢合成音乐"
SECOND = "浏览器测试候选乙：喜欢合成绘画"
ACTIVE = "浏览器测试正式事实：喜欢合成阅读"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=ROOT / "tests/browser_delete_clicks_result.json")
    args = parser.parse_args()
    output = args.output.resolve()
    # A misdirected report path must never overwrite application data or sources.
    if output.suffix != ".json" or output == ROOT / "style.css" or any(
        output.is_relative_to(ROOT / name) for name in ("data", "uploads", ".streamlit")
    ):
        parser.error("--output must be a JSON report outside data/uploads/.streamlit")
    report = {"ok": False, "fixture": "synthetic temporary book", "checks": [],
              "model_calls": 0, "screenshots": 0, "server_reaped": False,
              "listener_closed": False, "browser_closed": False}
    stage = "setup"
    child = None
    browser = None
    port = None
    exit_code = 1
    try:
        from playwright.sync_api import sync_playwright, expect

        with tempfile.TemporaryDirectory(prefix="memory-delete-browser-") as temp:
            temporary = Path(temp)
            data_dir = temporary / "data"
            # Import the store only; never import app.py or access st.secrets.
            sys.path.insert(0, str(ROOT))
            import memory_store as store
            old_data_dir = store.DATA_DIR
            store.DATA_DIR = data_dir
            try:
                initial = [
                    {"id": "fixture_legacy_a", "text": FIRST, "history": []},
                    {"id": "fixture_legacy_b", "text": SECOND, "history": []},
                    {"id": "fixture_active", "text": ACTIVE, "status": "active",
                     "authority": "user_stated", "history": []},
                ]
                store.save_memories(CHARACTER, initial)
                book = data_dir / f"memory_{CHARACTER}.json"

                def raw():
                    return json.loads(book.read_text(encoding="utf-8"))

                def by_id(records, ident):
                    return next(record for record in records if record["id"] == ident)

                # Copy production CSS, but import the production panel directly.
                (temporary / "style.css").write_text(
                    (ROOT / "style.css").read_text(encoding="utf-8"), encoding="utf-8")
                (temporary / "secrets.toml").write_text("", encoding="utf-8")
                entry = temporary / "fixture.py"
                entry.write_text(
                    "from pathlib import Path\nimport sys\n"
                    f"sys.path.insert(0, {str(ROOT)!r})\n"
                    "import streamlit as st\nimport memory_store\nimport memory_view\n"
                    f"memory_store.DATA_DIR = Path({str(data_dir)!r})\n"
                    "st.set_page_config(layout='wide')\n"
                    "st.markdown('<style>' + Path('style.css').read_text(encoding='utf-8') + '</style>', unsafe_allow_html=True)\n"
                    "with st.container(key='memory_scroll'):\n"
                    f"    memory_view.render_panel(memory_store.load_memories({CHARACTER!r}), character={CHARACTER!r})\n",
                    encoding="utf-8")
                with socket.socket() as reservation:
                    reservation.bind(("127.0.0.1", 0))
                    port = reservation.getsockname()[1]
                origin = f"http://127.0.0.1:{port}"
                # No provider credentials are inherited by the isolated child.
                env = {key: value for key, value in os.environ.items() if key in {
                    "PATH", "HOME", "TMPDIR", "TEMP", "TMP", "LANG", "LC_ALL",
                    "SYSTEMROOT", "VIRTUAL_ENV", "PLAYWRIGHT_BROWSERS_PATH"}}
                env["PYTHONUNBUFFERED"] = "1"
                child = subprocess.Popen(
                    [sys.executable, "-m", "streamlit", "run", str(entry),
                     "--server.address", "127.0.0.1", "--server.port", str(port),
                     "--server.headless", "true", "--server.fileWatcherType", "none",
                     "--browser.gatherUsageStats", "false", "--client.toolbarMode", "minimal",
                     "--secrets.files", str(temporary / "secrets.toml")],
                    cwd=temporary, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    stage = "server readiness"
                    deadline = time.monotonic() + 35
                    while True:
                        if child.poll() is not None:
                            raise AssertionError("isolated Streamlit exited before readiness")
                        try:
                            with urllib.request.urlopen(origin + "/_stcore/health", timeout=1) as response:
                                if response.status == 200:
                                    break
                        except (OSError, TimeoutError):
                            pass
                        if time.monotonic() >= deadline:
                            raise AssertionError("isolated Streamlit readiness deadline")
                        threading.Event().wait(0.1)
                    with sync_playwright() as playwright:
                        try:
                            browser = playwright.chromium.launch(headless=True)
                            context = browser.new_context(viewport={"width": 1280, "height": 900})
                            # Production CSS may reference fonts; never request external resources.
                            context.route("**/*", lambda route: route.continue_()
                                          if route.request.url.startswith(origin + "/") else route.abort())
                            page = context.new_page()
                            page.set_default_timeout(12000)
                            page.goto(origin, wait_until="domcontentloaded")
                            panel = page.locator(".st-key-memory_scroll")
                            expect(panel.locator(".mem-text", has_text=FIRST)).to_be_visible()
                            expect(page.locator('[data-testid="stException"]')).to_have_count(0)

                            def card(text):
                                # Nearest real production card containing its review expander.
                                return panel.locator(".mem-text", has_text=text).locator(
                                    "xpath=ancestor::div[.//*[@data-testid='stExpander']][1]")

                            def expand(text):
                                target = card(text)
                                details = target.locator('[data-testid="stExpander"] details')
                                if details.get_attribute("open") is None:
                                    details.locator("summary").click()
                                return target

                            def assert_armed(target):
                                expect(target.get_by_role("button", name="确认删除候选", exact=True)).to_be_visible()
                                expect(target.get_by_role("button", name="取消删除", exact=True)).to_be_visible()
                                for label in ("保留待审", "确认采用", "删除候选"):
                                    expect(target.get_by_role("button", name=label, exact=True)).to_have_count(0)

                            stage = "first arm is read-only"
                            before = book.read_bytes()
                            first = expand(FIRST)
                            first.get_by_role("button", name="删除候选", exact=True).click()
                            assert_armed(card(FIRST))
                            assert book.read_bytes() == before, "arm unexpectedly wrote book"
                            report["checks"].append("first_arm_byte_identical")
                            stage = "first confirm deletes only its candidate"
                            card(FIRST).get_by_role("button", name="确认删除候选", exact=True).click()
                            archive = panel.get_by_text("处理记录（1）", exact=True)
                            expect(archive).to_be_visible()
                            expect(panel.locator(".mem-text", has_text=FIRST)).not_to_be_visible()
                            after_first = raw()
                            assert by_id(after_first, "fixture_legacy_a")["status"] == "deleted"
                            assert by_id(after_first, "fixture_legacy_b") == initial[1]
                            assert by_id(after_first, "fixture_active") == initial[2]
                            archive.click()
                            expect(panel.locator(".mem-text", has_text=FIRST)).to_be_visible()
                            archived_card = panel.locator('[data-testid="stExpander"]').filter(
                                has=page.locator(".mem-text", has_text=FIRST))
                            expect(archived_card).to_have_count(1)
                            expect(archived_card.get_by_role("button")).to_have_count(0)
                            expect(archived_card.get_by_text("处理候选", exact=True)).to_have_count(0)
                            archive.click()
                            report["checks"].append("first_deleted_archive_only_others_unchanged")

                            stage = "second arm is read-only"
                            before = book.read_bytes()
                            expand(SECOND).get_by_role("button", name="删除候选", exact=True).click()
                            assert_armed(card(SECOND))
                            assert book.read_bytes() == before
                            stage = "stale confirm refuses inline and disarms"
                            external = deepcopy(raw())
                            by_id(external, "fixture_active")["reason"] = "synthetic unrelated external review"
                            store.save_memories(CHARACTER, external)
                            external_bytes = book.read_bytes()
                            card(SECOND).get_by_role("button", name="确认删除候选", exact=True).click()
                            target = card(SECOND)
                            inline_error = target.locator('[data-testid="stAlert"]')
                            expect(inline_error).to_be_visible()
                            expect(inline_error).to_contain_text("记忆已更新")
                            expect(target.get_by_role("button", name="确认删除候选", exact=True)).to_have_count(0)
                            expect(target.get_by_role("button", name="删除候选", exact=True)).to_be_visible()
                            assert book.read_bytes() == external_bytes, "stale confirmation wrote book"
                            assert by_id(raw(), "fixture_legacy_b").get("status") != "deleted"
                            report["checks"].append("stale_refused_byte_identical_inline_error_disarmed")

                            stage = "fresh rearm and confirm recover"
                            target.get_by_role("button", name="删除候选", exact=True).click()
                            assert_armed(card(SECOND))
                            assert book.read_bytes() == external_bytes
                            card(SECOND).get_by_role("button", name="确认删除候选", exact=True).click()
                            archive = panel.get_by_text("处理记录（2）", exact=True)
                            expect(archive).to_be_visible()
                            expect(panel.locator(".mem-text", has_text=SECOND)).not_to_be_visible()
                            final = raw()
                            assert by_id(final, "fixture_legacy_b")["status"] == "deleted"
                            assert by_id(final, "fixture_legacy_a") == by_id(external, "fixture_legacy_a")
                            assert by_id(final, "fixture_active") == by_id(external, "fixture_active")
                            archive.click()
                            for text in (FIRST, SECOND):
                                expect(panel.locator(".mem-text", has_text=text)).to_be_visible()
                            archived = panel.locator('[data-testid="stExpander"]').filter(
                                has=page.locator(".mem-text", has_text=SECOND))
                            expect(archived.get_by_role("button")).to_have_count(0)
                            expect(panel.get_by_text("处理候选", exact=True)).to_have_count(0)
                            expect(panel.locator(".mem-text", has_text=ACTIVE)).to_be_visible()
                            expect(page.locator('[data-testid="stException"]')).to_have_count(0)
                            report["checks"].append("fresh_retry_deleted_archive_only_others_unchanged")
                            report["final_statuses"] = {r["id"]: r.get("status") for r in final}
                            report["ok"] = True
                            exit_code = 0
                        finally:
                            if browser is not None:
                                browser.close()
                                report["browser_closed"] = True
                finally:
                    if child.poll() is None:
                        child.terminate()
                        try:
                            child.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            child.kill()
                            child.wait(timeout=5)
                    else:
                        child.wait()
                    report["server_reaped"] = child.poll() is not None
            finally:
                store.DATA_DIR = old_data_dir
    except Exception as error:
        # Deliberately omit page/server dumps, credentials, paths and arbitrary text.
        report["failure"] = {"stage": stage, "exception_type": type(error).__name__}
        print(f"FAIL at {stage}: {type(error).__name__}", file=sys.stderr)
    finally:
        if port is not None:
            with socket.socket() as probe:
                probe.settimeout(1)
                report["listener_closed"] = probe.connect_ex(("127.0.0.1", port)) != 0
        if not all(report[key] for key in ("server_reaped", "listener_closed", "browser_closed")):
            report["ok"] = False
            exit_code = 1
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
