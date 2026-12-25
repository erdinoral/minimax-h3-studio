"""Isolated Phase 9 UI checks. Talks only to the isolated Studio port."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8791"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd() / "phase9-shots"
OUT.mkdir(parents=True, exist_ok=True)


def api(path, data=None):
    req = urllib.request.Request(
        BASE + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read().decode())


def prepare(page, style, language, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.add_init_script(
        f"localStorage.setItem('h3-ui-style', '{style}'); localStorage.setItem('h3-lang', '{language}');"
    )
    page.goto(BASE, wait_until="domcontentloaded")
    page.evaluate(
        f"() => {{ localStorage.setItem('h3-ui-style', '{style}'); localStorage.setItem('h3-lang', '{language}'); }}"
    )
    page.reload(wait_until="domcontentloaded")
    page.evaluate(
        """() => {
          const splash = document.getElementById('welcome-splash');
          if (splash) { splash.hidden = true; splash.setAttribute('aria-hidden', 'true'); }
        }"""
    )
    try:
        page.wait_for_selector("#hardware-onboarding[open]", timeout=2500)
        page.click("#hardware-later")
    except Exception:
        pass
    page.click("#lang-toggle")
    page.click(f"#lang-menu [data-lang='{language}']")
    page.click("#ws-scene")
    page.wait_for_selector("#btn-prompt-rewrite", timeout=15000)
    applied_style = page.evaluate("() => document.documentElement.dataset.uiStyle || ''")
    if applied_style != style:
        raise RuntimeError(f"ui style {applied_style} != {style}")


def rewrite_flow(page, tag):
    original = "Yağmurda Ada arkadan gelen sesi duyar."
    page.fill("#prompt", original)
    page.click("#btn-prompt-rewrite")
    page.wait_for_selector("#rewrite-task-menu button[data-task='to_h3']", timeout=8000)
    page.click("#rewrite-task-menu button[data-task='to_h3']")
    page.wait_for_selector("#director-plan-dialog:not(.hidden)", timeout=15000)
    page.wait_for_function(
        "() => (document.getElementById('director-plan-compiled') || {}).value",
        timeout=15000,
    )
    page.screenshot(path=str(OUT / f"{tag}-preview.png"), full_page=False)
    page.click("#director-plan-cancel")
    page.wait_for_function(
        "() => document.getElementById('director-plan-dialog').classList.contains('hidden')",
        timeout=8000,
    )
    if page.input_value("#prompt") != original:
        raise RuntimeError(f"{tag}: cancel changed the prompt")
    page.click("#btn-prompt-rewrite")
    page.click("#rewrite-task-menu button[data-task='camera']")
    page.wait_for_selector("#director-plan-apply", timeout=15000)
    page.wait_for_function(
        "() => (document.getElementById('director-plan-stage') || {}).textContent.includes('Onay') || (document.getElementById('director-plan-stage') || {}).textContent.includes('Awaiting') || (document.getElementById('director-plan-compiled') || {}).value",
        timeout=15000,
    )
    compiled = page.input_value("#director-plan-compiled")
    page.click("#director-plan-apply")
    page.wait_for_timeout(600)
    applied_prompt = page.input_value("#prompt")
    page.screenshot(path=str(OUT / f"{tag}-applied.png"), full_page=False)
    page.evaluate("() => document.getElementById('director-plan-dialog').classList.remove('hidden')")
    page.click("#director-plan-undo")
    page.wait_for_timeout(600)
    restored_prompt = page.input_value("#prompt")
    page.screenshot(path=str(OUT / f"{tag}-undo.png"), full_page=False)
    return {
        "tag": tag,
        "cancel_kept_prompt": True,
        "apply_changed": bool(compiled) and applied_prompt == compiled and applied_prompt != original,
        "undo_restored": restored_prompt == original,
        "compiled_has_source_scene": "courier" not in compiled.lower() and "yağmurda" in compiled.lower(),
        "buttons": page.evaluate("() => document.getElementById('director-plan-apply')?.textContent || ''"),
        "ui_style": page.evaluate("() => document.documentElement.dataset.uiStyle || ''"),
    }


def main():
    results = []
    combos = [
        ("modern", "tr", 1366, 768),
        ("modern", "en", 1920, 1080),
        ("h3-v2", "tr", 1366, 768),
        ("h3-v2", "en", 1920, 1080),
    ]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        for style, language, width, height in combos:
            context = browser.new_context(viewport={"width": width, "height": height})
            page = context.new_page()
            prepare(page, style, language, width, height)
            tag = f"{style}-{language}-{width}"
            results.append(rewrite_flow(page, tag))
            page.click("#btn-director-llm-tab")
            page.wait_for_timeout(400)
            page.screenshot(path=str(OUT / f"{tag}-director.png"), full_page=False)
            context.close()
        browser.close()
    (OUT / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    if not all(item["apply_changed"] and item["undo_restored"] for item in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
