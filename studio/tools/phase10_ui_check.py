"""Isolated Phase 10 Director UI checks. Talks only to the isolated port."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8821"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd() / "phase10-shots"
OUT.mkdir(parents=True, exist_ok=True)
LIVE = ("42003", "8188", "42000")


def api(path, data=None, method=None):
    req = urllib.request.Request(
        BASE + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
        method=method or ("POST" if data is not None else "GET"),
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read().decode())


def prepare(page, style, language, width):
    page.set_viewport_size({"width": width, "height": 900})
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
    page.click("#ws-director")
    page.wait_for_timeout(400)
    page.evaluate(
        """() => {
          const landing = document.getElementById('btn-open-cinema-landing');
          const open = document.getElementById('btn-open-cinema');
          const visible = (el) => !!(el && el.offsetParent !== null);
          if (visible(landing)) landing.click();
          else if (visible(open)) open.click();
        }"""
    )
    page.wait_for_timeout(800)
    applied = page.evaluate("() => document.documentElement.dataset.uiStyle || ''")
    if applied != style:
        raise RuntimeError(f"ui style {applied} != {style}")


def open_takes(page):
    page.wait_for_selector("#film-workspace [data-shot]", timeout=15000)
    page.locator("#film-workspace [data-shot]").first.click()
    page.wait_for_selector("#director-take-row", timeout=10000)
    page.locator("[data-take-new]").first.click()
    page.wait_for_selector("[data-new-mode='seed_scan']", timeout=8000)
    page.locator("[data-new-mode='seed_scan']").first.click()
    page.wait_for_selector("[data-new-mode='seed_scan'].selected", timeout=8000)
    page.locator("[data-new-count='3']").first.click()
    page.wait_for_selector("[data-new-count='3'].selected", timeout=8000)
    page.wait_for_selector(".director-take-plan", timeout=8000)
    page.wait_for_function(
        "() => ((document.querySelector('.director-take-plan') || {}).textContent || '').includes('1011')",
        timeout=8000,
    )


def reveal_beta57(page, style):
    if style == "h3-v2":
        expert = page.locator("[data-v2-density='expert']")
        if expert.count():
            expert.click()
            page.wait_for_timeout(200)
        production = page.locator("#v2-inspector [data-v2-tab='production']")
        if production.count():
            production.evaluate("el => el.click()")
            page.wait_for_timeout(200)
        advanced = page.locator(".v2-setup-menu[data-v2-kind='advanced']")
        if advanced.count():
            page.evaluate(
                """() => {
                  const menu = document.querySelector('.v2-setup-menu[data-v2-kind="advanced"]');
                  if (menu) { menu.hidden = false; menu.open = true; }
                }"""
            )
            page.wait_for_timeout(200)
    if style != "h3-v2":
        toggle = page.locator("#director-advanced-toggle")
        if toggle.count() and toggle.is_visible():
            expanded = toggle.get_attribute("aria-expanded")
            if expanded != "true":
                toggle.click()
                page.wait_for_timeout(200)
    wrap = page.locator("#cinema-beta57-wrap")
    return wrap.count() > 0 and wrap.first.is_visible()


def main() -> int:
    health = api("/api/health") if True else {}
    isolation = api("/api/test/produce-log")
    comfy = str((isolation.get("isolation") or {}).get("comfy") or "")
    if any(port in comfy for port in LIVE) or any(port in BASE for port in LIVE):
        raise RuntimeError("refusing to talk to a live port")
    film = api("/api/cinema")
    results = []
    with sync_playwright() as play:
        browser = play.chromium.launch(headless=True)
        for style, label in (("modern", "classic"), ("h3-v2", "v2")):
            for language in ("tr", "en"):
                for width in (1366, 1920):
                    page = browser.new_page()
                    tag = f"{label}-{language}-{width}"
                    prepare(page, style, language, width)
                    open_takes(page)
                    page.locator("#director-take-row").scroll_into_view_if_needed()
                    page.screenshot(path=str(OUT / f"{tag}-takes.png"), full_page=False)
                    beta_visible = reveal_beta57(page, style)
                    page.locator(".director-take-plan").scroll_into_view_if_needed()
                    page.screenshot(path=str(OUT / f"{tag}.png"), full_page=False)
                    scan_text = page.locator("[data-new-mode='seed_scan']").inner_text() if page.locator("[data-new-mode='seed_scan']").count() else ""
                    same_ok = page.locator("[data-new-mode='same_angle']").count() > 0
                    camera_ok = page.locator("[data-new-mode='camera']").count() > 0
                    director_ok = page.locator("[data-new-mode='director']").count() > 0
                    summary = page.locator(".director-take-plan").inner_text() if page.locator(".director-take-plan").count() else ""
                    takes = page.locator("[data-take-preview]").count()
                    use_ok = page.locator("[data-take-use]").count() > 0
                    reproduce_ok = page.locator("[data-take-reproduce]").count() > 0
                    seed_text = page.locator(".director-take-card small").first.inner_text() if page.locator(".director-take-card small").count() else ""
                    seed_visible = page.evaluate(
                        """() => {
                          const small = document.querySelector('.director-take-card small');
                          return !!(small && getComputedStyle(small).display !== 'none' && /Seed\\s+\\d+/.test(small.textContent || ''));
                        }"""
                    )
                    overflow = page.evaluate(
                        "() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2"
                    )
                    results.append({
                        "tag": tag,
                        "scan": scan_text,
                        "same_angle": same_ok,
                        "camera": camera_ok,
                        "director": director_ok,
                        "summary": summary,
                        "takes": takes,
                        "use": use_ok,
                        "reproduce": reproduce_ok,
                        "seed_text": seed_text,
                        "beta57": beta_visible,
                        "overflow": overflow,
                        "film_id": film.get("film_id"),
                    })
                    missing = []
                    if not scan_text or not same_ok or not camera_ok or not director_ok:
                        missing.append("seed scan menu")
                    if "3" not in summary or ("10" not in summary):
                        missing.append("scope summary")
                    if language == "en" and "aday" in summary:
                        missing.append("english summary")
                    if not beta_visible:
                        missing.append("beta57")
                    if takes < 1 or not use_ok:
                        missing.append("take cards")
                    if not seed_visible or "Seed" not in seed_text:
                        missing.append("seed status")
                    if overflow:
                        missing.append("overflow")
                    if missing:
                        page.screenshot(path=str(OUT / f"{tag}-missing.png"), full_page=True)
                        raise RuntimeError(f"{tag}: {', '.join(missing)} ({scan_text!r}, {summary!r})")
                    page.close()
        browser.close()
    print(json.dumps({"ok": True, "results": results, "health": health.get("ok", True)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
