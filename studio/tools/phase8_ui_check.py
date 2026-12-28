"""Isolated UI checks for Phase 8. Talks only to the isolated Studio port."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8791"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd() / "phase8-shots"
OUT.mkdir(parents=True, exist_ok=True)


def api(path, data=None):
    req = urllib.request.Request(BASE + path, data=None if data is None else json.dumps(data).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.loads(res.read().decode())


def shot(page, name):
    page.screenshot(path=str(OUT / name), full_page=False)


def open_director(page):
    page.goto(BASE, wait_until="domcontentloaded")
    page.evaluate("() => { const s = document.getElementById('welcome-splash'); if (s) { s.hidden = true; s.setAttribute('aria-hidden','true'); } }")
    try:
        page.wait_for_selector("#hardware-onboarding[open]", timeout=4000)
        page.click("#hardware-later")
    except Exception:
        pass
    page.click("#ws-director", no_wait_after=True)
    page.wait_for_selector("#film-workspace [data-shot]", timeout=20000)


def produce_once(page):
    if not page.query_selector("#director-take-row"):
        page.click("#film-workspace [data-shot='s1']")
    page.wait_for_selector("#director-take-row", timeout=10000)
    if not page.query_selector("[data-take-produce]"):
        page.click("[data-take-new]")
    page.wait_for_selector("[data-take-produce]", timeout=10000)
    page.click("[data-new-mode='camera']")
    page.wait_for_selector("[data-framing]", timeout=10000)
    page.locator("[data-framing]").first.click()
    page.click("[data-take-produce]")
    page.wait_for_timeout(800)


def main():
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        open_director(page)
        page.evaluate("""async () => {
          const film = await fetch('/api/cinema').then(r => r.json());
          film.continuum_grouping = 'cuts';
          await fetch('/api/cinema', {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(film)});
        }""")
        page.reload(wait_until="domcontentloaded")
        open_director(page)
        before = api("/api/cinema")
        selected = next(s["selected_job"] for s in before["shots"] if s["id"] == "s1")
        logged = len(api("/api/test/produce-log")["requests"])
        api("/api/test/fail-next", {})
        produce_once(page)
        status = page.locator(".director-take-status").inner_text()
        results.append(("retry-error", "Hata" in status or "failed" in status.lower() or "Fake" in status or "produce" in status.lower()))
        log = api("/api/test/produce-log")
        results.append(("fail-no-job", len(log["requests"]) == logged))
        produce_once(page)
        page.wait_for_timeout(500)
        log = api("/api/test/produce-log")
        results.append(("one-click-one-request", len(log["requests"]) == logged + 1))
        req = log["requests"][-1]
        results.append(("camera-and-scope", req["shot_id"] == "s1" and "s1" in req["scene_ids"]))
        after = api("/api/cinema")
        still = next(s["selected_job"] for s in after["shots"] if s["id"] == "s1")
        results.append(("selection-unchanged", still == selected))
        if not page.query_selector("#director-take-row"):
            page.click("#film-workspace [data-shot='s1']")
        page.wait_for_selector("[data-take-preview]", timeout=10000)
        alt = page.locator("[data-take-preview]").nth(1)
        alt_id = alt.get_attribute("data-take-preview")
        alt.click()
        preview_src = page.locator("#player").get_attribute("src") or ""
        results.append(("preview-without-select", bool(alt_id) and alt_id in preview_src))
        after_preview = api("/api/cinema")
        results.append(("preview-not-persisted", next(s["selected_job"] for s in after_preview["shots"] if s["id"] == "s1") == selected))
        # chapter job
        page.evaluate("""async () => {
          const film = await fetch('/api/cinema').then(r => r.json());
          film.continuum_grouping = 'chapter';
          await fetch('/api/cinema', {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(film)});
        }""")
        page.reload(wait_until="domcontentloaded")
        open_director(page)
        produce_once(page)
        log = api("/api/test/produce-log")
        chapter = log["requests"][-1]
        results.append(("chapter-scope", chapter.get("grouping") == "chapter" and len(chapter.get("scene_ids") or []) >= 1))

        # classic 1366 visibility
        page.evaluate("() => { localStorage.setItem('h3-ui-style','modern'); localStorage.setItem('h3-theme','orange'); }")
        page.reload(wait_until="domcontentloaded")
        page.set_viewport_size({"width": 1366, "height": 768})
        open_director(page)
        page.click("#film-workspace [data-shot='s1']")
        page.wait_for_selector("[data-take-use]", timeout=10000)
        boxes = page.evaluate("""() => {
          const ids = ['#player', '#director-take-row', '[data-take-use]'];
          return ids.map(sel => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return {sel, top:r.top, bottom:r.bottom, left:r.left, right:r.right}; });
        }""")
        visible = all(b and b["top"] >= 0 and b["bottom"] <= 768 and b["bottom"] > b["top"] for b in boxes)
        results.append(("classic-1366-together", visible))
        shot(page, "classic-1366-tr.png")
        nav = page.evaluate("""() => { const m = document.querySelector('.topbar .menu'); const r = m.getBoundingClientRect(); return r.right <= window.innerWidth + 1; }""")
        results.append(("nav-not-clipped", nav or bool(page.query_selector("#nav-overflow-btn"))))
        page.evaluate("() => localStorage.setItem('h3-ui-style','h3-v2')")
        page.reload(wait_until="domcontentloaded")
        open_director(page)
        if not page.query_selector("#director-take-row"):
            page.click("#film-workspace button[data-shot='s1']")
        page.wait_for_selector("[data-take-use]", timeout=10000)
        v2boxes = page.evaluate("""() => ['#player', '#director-take-row', '[data-take-use]', '#v2-inspector .v2-inspector-tabs', '#v2-inspector .cinema-shot-produce'].map(sel => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return {sel, top:r.top, bottom:r.bottom}; })""")
        results.append(("v2-1366-together", all(b and b["top"] >= 0 and b["bottom"] <= 768 and b["bottom"] > b["top"] for b in v2boxes)))
        shot(page, "h3-v2-1366-tr.png")

        page.evaluate("""async () => {
          const film = await fetch('/api/cinema').then(r => r.json());
          film.continuum_grouping = 'cuts';
          await fetch('/api/cinema', {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(film)});
        }""")
        for style in ("modern", "h3-v2"):
            page.evaluate(f"() => localStorage.setItem('h3-ui-style', '{style}')")
            for lang in ("tr", "en"):
                page.evaluate(f"() => localStorage.setItem('h3-lang', '{lang}')")
                for w, h in ((1366, 768), (1920, 1080), (2560, 1308)):
                    page.set_viewport_size({"width": w, "height": h})
                    page.reload(wait_until="domcontentloaded")
                    open_director(page)
                    page.evaluate(f"() => window.setH3Lang && window.setH3Lang('{lang}')")
                    page.wait_for_timeout(300)
                    if not page.query_selector("#director-take-row"):
                        page.click("#film-workspace [data-shot='s1']")
                    page.wait_for_selector("#director-take-row", timeout=10000)
                    page.wait_for_timeout(400)
                    shot(page, f"{style}-{w}x{h}-{lang}.png")
        # style switch preserves draft text
        page.set_viewport_size({"width": 1366, "height": 768})
        page.evaluate("() => localStorage.setItem('h3-ui-style','modern')")
        page.reload(wait_until="domcontentloaded")
        open_director(page)
        page.click("#film-workspace [data-shot='s3']")
        page.wait_for_selector(".director-shot-prompt", timeout=10000)
        page.fill(".director-shot-prompt", "Taslak korunur")
        page.click("#btn-settings")
        page.click("#settings-tab-appearance")
        page.wait_for_selector("#view-settings:not(.hidden)", timeout=10000)
        page.locator("#studio-theme-settings [data-style-choice='h3-v2']").scroll_into_view_if_needed()
        page.wait_for_selector("#studio-theme-settings [data-style-choice='h3-v2']", state="visible", timeout=10000)
        page.click("#studio-theme-settings [data-style-choice='h3-v2']")
        page.wait_for_timeout(400)
        theme = page.evaluate("() => document.documentElement.dataset.theme")
        results.append(("v2-indigo", theme == "indigo"))
        page.click("#studio-theme-settings [data-style-return]")
        page.wait_for_timeout(300)
        restored = page.evaluate("() => document.documentElement.dataset.uiStyle + ':' + document.documentElement.dataset.theme")
        results.append(("return-classic", restored.startswith("modern:orange")))
        text = page.locator(".director-shot-prompt").input_value()
        results.append(("draft-kept", "Taslak" in text))
        browser.close()
    print(json.dumps({"results": results, "boxes": boxes, "chapter": chapter, "out": str(OUT)}, ensure_ascii=False, indent=2))
    if not all(ok for _, ok in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
