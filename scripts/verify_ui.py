"""Opt-in browser verification against an isolated, real local HTTP service.

Run from the repository root:
    GI_RUN_BROWSER_TESTS=1 python scripts/verify_ui.py

Install the browser extra and Chromium first. GI_CHROMIUM_PATH can point to an
existing Chromium executable. GI_UI_OUTPUT_DIR optionally keeps screenshots in
a chosen directory. No external model endpoint is contacted by this script.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    if os.environ.get("GI_RUN_BROWSER_TESTS") != "1":
        print("SKIP: set GI_RUN_BROWSER_TESTS=1 to run the real Chromium workflow.")
        return 0
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as exc:
        raise SystemExit("Install game-intelligence[browser] and Chromium to run UI verification.") from exc
    from game_intelligence.server import make_server

    # Tests must never use an operator's configured model endpoint or credentials.
    model_environment = {key: os.environ.pop(key) for key in list(os.environ) if key.startswith("GI_MODEL_")}
    output = Path(os.environ.get("GI_UI_OUTPUT_DIR") or tempfile.mkdtemp(prefix="gi-ui-result-")).resolve()
    output.mkdir(parents=True, exist_ok=True)
    page_errors: list[str] = []
    browser = None
    server = None
    thread = None
    try:
        with tempfile.TemporaryDirectory(prefix="gi-ui-data-") as data_dir:
            server = make_server(data_dir, port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            with sync_playwright() as playwright:
                launch = {"headless": True, "args": ["--no-sandbox"]}
                if os.environ.get("GI_CHROMIUM_PATH"):
                    launch["executable_path"] = os.environ["GI_CHROMIUM_PATH"]
                browser = playwright.chromium.launch(**launch)
                page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
                page.set_default_timeout(12000)
                page.on("pageerror", lambda error: page_errors.append(str(error)))

                def navigate(view: str) -> None:
                    page.locator(f'nav a[href="#{view}"]').click()
                    expect(page.locator("main h1")).to_be_visible()
                    expect(page.locator(".error-card")).to_have_count(0)

                def close_dialog() -> None:
                    page.get_by_role("button", name="关闭对话框", exact=True).click()
                    expect(page.locator("dialog")).to_have_count(0)

                def import_file(name: str, raw: bytes, kind: str = "") -> None:
                    page.get_by_role("button", name="导入资料", exact=True).first.click()
                    page.locator('input[type="file"]').set_input_files({"name": name, "mimeType": "application/octet-stream", "buffer": raw})
                    page.get_by_label("资料类型", exact=True).select_option(kind)
                    page.get_by_role("button", name="导入并检查", exact=True).click()
                    expect(page.locator("dialog")).to_have_count(0)
                    expect(page.get_by_role("button", name=name, exact=True)).to_be_visible()

                def run_tool(name: str) -> None:
                    tool = page.locator(".tool-card").filter(has=page.get_by_role("heading", name=name, exact=True))
                    tool.get_by_role("button", name="打开工具", exact=True).click()

                page.goto(origin, wait_until="networkidle")
                page.get_by_role("button", name="打开原创示例", exact=True).click()
                expect(page.locator(".research-banner")).to_contain_text("回声之门")
                demo_project_id = page.locator("#project-select").input_value()
                for view in ("evidence", "mechanisms", "experiments", "adapters", "knowledge", "reports"):
                    navigate(view)
                expect(page.locator(".report-preview")).to_contain_text("回声之门")
                with page.expect_download() as event:
                    page.locator(".export-item").filter(has_text="JSON 研究包").click()
                assert json.loads(Path(event.value.path()).read_text(encoding="utf-8"))

                page.get_by_role("button", name="＋ 新建研究", exact=True).click()
                expect(page.locator('dialog input[name="name"]')).to_be_focused()
                page.get_by_label("研究名称").fill("浏览器回归研究")
                page.get_by_label("游戏 / 样本名称").fill("原创门样本")
                page.get_by_label("研究问题").fill("充能后激活是否开门？")
                page.get_by_role("button", name="创建研究", exact=True).click()
                expect(page.locator("dialog")).to_have_count(0)
                expect(page.locator(".research-banner")).to_contain_text("浏览器回归研究")
                project_id = page.locator("#project-select").input_value()

                navigate("evidence")
                page.get_by_role("button", name="添加记录", exact=True).click()
                page.get_by_label("记录标题").fill("观察 A")
                page.get_by_label("记录类型").select_option("observation")
                page.get_by_label("具体位置").fill("原创门样本 第一次操作")
                page.locator('textarea[name="content"]').fill('{"after":"open"}')
                page.get_by_role("button", name="保存证据", exact=True).click()
                expect(page.locator("dialog")).to_have_count(0)
                expect(page.get_by_role("button", name="观察 A", exact=True)).to_be_visible()

                observation_bytes = b'{"after":"open","steps":["charge","activate"]}'
                import_file("observation.json", observation_bytes, "observation")
                page.get_by_role("button", name="observation.json", exact=True).click()
                expect(page.locator("dialog")).to_contain_text("观察记录")
                with page.expect_download() as event:
                    page.get_by_role("link", name="下载原始文件", exact=True).click()
                assert Path(event.value.path()).read_bytes() == observation_bytes
                close_dialog()

                png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII=")
                import_file("sample.png", png)
                page.get_by_role("button", name="sample.png", exact=True).click()
                page.wait_for_function("() => document.querySelector('.artifact-preview img')?.naturalWidth > 0")
                assert page.locator(".artifact-preview img").evaluate("img => img.naturalWidth") == 1
                close_dialog()

                navigate("mechanisms")
                page.get_by_role("button", name="添加机制", exact=True).first.click()
                page.get_by_label("机制名称").fill("充能门")
                page.get_by_label("依据类型").select_option("observed")
                page.get_by_label("机制描述").fill("充能并激活之后门处于 open 状态。")
                page.get_by_role("checkbox").first.check()
                page.get_by_role("button", name="保存机制", exact=True).click()
                expect(page.locator("dialog")).to_have_count(0)
                page.get_by_role("button", name="建立假设", exact=True).click()
                page.get_by_label("待检验的解释").fill("充能保留至激活")
                page.get_by_label("替代解释").fill("充能经过等待会清除")
                page.get_by_role("button", name="保存假设", exact=True).click()
                expect(page.locator("dialog")).to_have_count(0)
                page.get_by_role("button", name="设计实验", exact=True).click()
                page.get_by_label("实验名称").fill("实际开门对照")
                page.get_by_label("实验类型").select_option("observation")
                # Direct mechanism observations and hypothesis observations have different targets.
                page.get_by_label("关联假设", exact=True).select_option("")
                evidence_id = page.locator('select[name="param_evidence"] option').filter(has_text="观察 A").get_attribute("value")
                page.get_by_label("实际观察记录", exact=True).select_option(evidence_id)
                page.get_by_label("结果字段路径", exact=True).fill("/after")
                page.get_by_label("预期结果", exact=True).fill("open")
                expect(page.get_by_label("证据中的实际结果", exact=True)).to_have_value("open")
                page.get_by_role("button", name="创建实验", exact=True).click()
                expect(page.locator("dialog")).to_have_count(0)
                page.get_by_role("button", name="运行实验", exact=True).click()
                expect(page.get_by_text("依据实际观察", exact=True)).to_be_visible()

                navigate("mechanisms")
                page.get_by_role("button", name="机制记录 · 1", exact=True).click()
                expect(page.get_by_text("获得支持", exact=True)).to_be_visible()
                page.get_by_role("button", name="模型分析", exact=True).click()
                expect(page.locator("dialog")).to_contain_text("GI_MODEL_BASE_URL")
                close_dialog()

                navigate("adapters")
                run_tool("本地静态检查")
                file_select = page.get_by_label("输入文件", exact=True)
                file_select.select_option(label="observation.json")
                assert json.loads(page.locator('textarea[name="payload"]').input_value())["evidence_id"] == file_select.input_value()
                page.get_by_role("button", name="运行并保存回执", exact=True).click()
                expect(page.locator("dialog")).to_have_count(0)
                expect(page.locator(".table-card")).to_contain_text("static")

                run_tool("Playwright 浏览器观察")
                expect(page.get_by_label("目标页面地址", exact=True)).to_have_value(f"{origin}/fixture/index.html")
                page.get_by_role("button", name="运行并保存回执", exact=True).click()
                expect(page.locator("dialog")).to_have_count(0, timeout=60000)
                workspace = page.request.get(f"{origin}/api/projects/{project_id}/workspace").json()
                browser_runs = [run for run in workspace["runs"] if run["provider"] == "playwright"]
                assert browser_runs and browser_runs[-1]["status"] == "succeeded", browser_runs
                screenshot_evidence = next(item for item in workspace["evidence"] if item.get("metadata", {}).get("media_type") == "image/png")
                navigate("evidence")
                page.get_by_role("button", name=screenshot_evidence["title"], exact=True).click()
                page.wait_for_function("() => document.querySelector('.artifact-preview img')?.naturalWidth > 0")
                page.screenshot(path=str(output / "evidence-preview.png"), full_page=True)
                close_dialog()
                page.get_by_role("button", name="核验完整性", exact=True).click()
                expect(page.locator("dialog")).to_contain_text('"ok": true')
                close_dialog()

                navigate("knowledge")
                page.get_by_label("搜索机制知识库", exact=True).fill("充能门")
                expect(page.locator(".knowledge-card")).to_have_count(1)
                navigate("reports")
                expect(page.locator(".report-preview")).to_contain_text("充能门")
                for label, extension in (("Markdown", "md"), ("HTML 阅读版", "html"), ("JSON 研究包", "json"), ("研发交接包", "json"), ("素材清单 CSV", "csv")):
                    with page.expect_download() as event:
                        page.locator(".export-item").filter(has=page.get_by_role("heading", name=label, exact=True)).click()
                    raw = Path(event.value.path()).read_bytes()
                    assert raw, f"Empty {label} export"
                    if extension == "json":
                        assert json.loads(raw)
                    elif extension == "csv":
                        assert len(list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))) > 1
                    elif extension == "html":
                        assert b"<!doctype html>" in raw.lower()

                page.locator("#project-select").select_option(demo_project_id)
                expect(page.locator(".report-preview")).to_contain_text("回声之门")
                page.locator("#project-select").select_option(project_id)
                expect(page.locator(".report-preview")).to_contain_text("充能门")
                navigate("overview")
                expect(page.locator(".research-banner")).to_contain_text("浏览器回归研究")
                page.get_by_role("button", name="编辑研究", exact=True).click()
                expect(page.get_by_label("游戏 / 样本名称")).to_be_disabled()
                expect(page.get_by_label("平台", exact=True)).to_be_disabled()
                expect(page.get_by_label("目标版本", exact=True)).to_be_disabled()
                expect(page.get_by_label("研究问题")).to_be_enabled()
                page.get_by_role("button", name="取消", exact=True).click()
                expect(page.locator("dialog")).to_have_count(0)
                expect(page.locator("#toast-region .toast")).to_have_count(0, timeout=10000)
                page.screenshot(path=str(output / "desktop.png"), full_page=True)

                page.set_viewport_size({"width": 390, "height": 844})
                expect(page.locator("#sidebar")).to_be_hidden()
                page.wait_for_function("() => document.querySelector('#sidebar').getBoundingClientRect().right <= 0")
                assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"), "Mobile horizontal overflow"
                page.screenshot(path=str(output / "mobile.png"), full_page=True)
                page.get_by_role("button", name="展开导航", exact=True).click()
                page.get_by_role("button", name="关闭导航", exact=True).click()
                expect(page.get_by_role("button", name="展开导航", exact=True)).to_be_focused()
                page.get_by_role("button", name="展开导航", exact=True).click()
                navigate("evidence")
                expect(page.locator("#sidebar")).to_be_hidden()
                expect(page.get_by_role("button", name="展开导航", exact=True)).to_have_attribute("aria-expanded", "false")
                opener = page.get_by_role("button", name="添加记录", exact=True)
                opener.click()
                expect(page.locator('dialog input[name="title"]')).to_be_focused()
                page.keyboard.press("Escape")
                expect(page.locator("dialog")).to_have_count(0)
                expect(opener).to_be_focused()
                assert not page_errors, page_errors
                result = {"status": "passed", "page_errors": page_errors, "mobile_horizontal_overflow": False,
                          "checked": ["first-run demo", "seven views", "project creation and switching", "evidence note",
                                      "file import with observation kind", "original bytes download", "safe image preview",
                                      "mechanism and hypothesis", "direct observation experiment", "model unavailable state",
                                      "static adapter", "real browser adapter", "integrity", "knowledge search", "five exports",
                                      "project target lock", "desktop and mobile layout", "mobile navigation close", "native dialog focus and Escape"],
                          "screenshots": str(output)}
                (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                browser.close()
                browser = None
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
            server = None
        return 0
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=3)
        os.environ.update(model_environment)


if __name__ == "__main__":
    raise SystemExit(main())
