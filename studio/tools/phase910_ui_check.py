"""Isolated Phase 9.10 Director playback checks. Talks only to the isolated port."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8820"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd() / "phase910-shots"
OUT.mkdir(parents=True, exist_ok=True)
LIVE = ("42003", "8188", "42000")


def api(path, data=None):
    req = urllib.request.Request(
        BASE + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read().decode())


def player_state(page):
    return page.evaluate(
        """() => {
          const video = document.getElementById('player');
          const clock = document.getElementById('director-clock');
          const note = document.getElementById('director-media-note');
          return {
            src: video ? (video.currentSrc || video.getAttribute('src') || '') : '',
            time: video ? video.currentTime : 0,
            paused: video ? video.paused : true,
            width: video ? video.videoWidth : 0,
            film: clock ? Number(clock.dataset.filmSeconds || 0) : 0,
            clock: clock ? clock.textContent : '',
            note: note && !note.hidden ? note.textContent : '',
            cards: document.querySelectorAll('#film-workspace [data-shot]').length,
            playing: document.querySelector('#film-workspace [data-shot].is-playing, #cinema-shots .cinema-shot.is-playing')?.dataset?.shot
              || document.querySelector('#film-workspace [data-shot].is-playing, #cinema-shots .cinema-shot.is-playing')?.dataset?.id
              || '',
            editOn: document.getElementById('director-play-edit')?.classList.contains('on') || false,
            promptOpen: !!document.querySelector('#cinema-shots .cinema-shot.is-selected .director-shot-prompt:not([hidden])'),
          };
        }"""
    )


def prepare(page, style, language, theme):
    page.route("**/*", lambda route: route.abort() if any(port in route.request.url for port in LIVE) else route.continue_())
    page.add_init_script(
        f"localStorage.setItem('h3-ui-style', '{style}'); localStorage.setItem('h3-lang', '{language}'); localStorage.setItem('h3-theme', '{theme}'); localStorage.setItem('h3-v2-theme', 'indigo');"
    )
    page.goto(BASE, wait_until="domcontentloaded")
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
    page.click("#ws-director", no_wait_after=True)
    page.wait_for_selector("#film-workspace [data-shot]", timeout=20000)
    page.wait_for_selector("#director-play-edit", timeout=10000)


def seek_film(page, seconds):
    page.evaluate(
        """(seconds) => {
          const scrub = document.getElementById('director-scrub');
          scrub.value = String(seconds);
          scrub.dispatchEvent(new Event('input', { bubbles: true }));
        }""",
        seconds,
    )
    page.wait_for_timeout(250)


def main():
    report = {"checks": [], "transitions": []}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for style, theme, language in (("modern", "orange", "tr"), ("h3-v2", "indigo", "en")):
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            prepare(page, style, language, theme)
            tag = f"{style}-{language}"
            page.screenshot(path=str(OUT / f"{tag}-open.png"))
            state = player_state(page)
            print(tag, "open", state, flush=True)
            report["checks"].append((tag + "-default-edit", state["editOn"] and state["cards"] >= 6))
            report["checks"].append((tag + "-duration", "00:30" in state["clock"] or state["clock"].endswith("00:30")))
            label = page.locator("#director-play-edit").inner_text()
            report["checks"].append((tag + "-label", ("Kurgu" in label) if language == "tr" else ("Edit" in label)))
            page.click("#director-play")
            page.wait_for_function(
                """() => Number(document.getElementById('director-clock')?.dataset?.filmSeconds || 0) > 1.2""",
                timeout=15000,
            )
            early = player_state(page)
            report["checks"].append((tag + "-playing", early["width"] > 0 and early["time"] > 0.4))
            page.wait_for_function(
                """() => Number(document.getElementById('director-clock')?.dataset?.filmSeconds || 0) >= 24.6""",
                timeout=40000,
            )
            before = player_state(page)
            page.wait_for_function(
                """() => Number(document.getElementById('director-clock')?.dataset?.filmSeconds || 0) >= 25.3""",
                timeout=10000,
            )
            after = player_state(page)
            report["transitions"].append({"tag": tag, "before": before, "after": after})
            same_file = before["src"] == after["src"] and "src-link" in after["src"]
            no_wrap = after["time"] > 4.5
            report["checks"].append((tag + "-linked-no-wrap", same_file and no_wrap))
            page.click("#director-play")
            page.wait_for_timeout(200)
            seek_film(page, 27)
            jumped = player_state(page)
            report["transitions"].append({"tag": tag + "-seek27", "state": jumped})
            report["checks"].append((tag + "-seek-27", "src-link" in jumped["src"] and abs(jumped["time"] - 7) < 0.8 and jumped["paused"]))
            page.click("#director-restart")
            page.wait_for_timeout(400)
            restarted = player_state(page)
            report["checks"].append((tag + "-restart", restarted["film"] < 1.5 and "src-1" in restarted["src"]))
            page.click("#director-play")
            page.wait_for_timeout(200)
            seek_film(page, 8)
            page.click("#film-workspace [data-shot='c1']")
            page.wait_for_selector("#director-take-row", timeout=10000)
            before_preview = player_state(page)
            alt = page.locator("[data-take-preview='src-alt']")
            if alt.count():
                alt.click()
                page.wait_for_timeout(500)
                page.click("[data-take-return]")
                page.wait_for_timeout(400)
                returned = player_state(page)
                report["checks"].append((tag + "-preview-return", abs(returned["film"] - before_preview["film"]) < 1.2))
                alt.click()
                page.wait_for_timeout(300)
                page.click("[data-take-use]")
                page.wait_for_timeout(600)
                film = api("/api/cinema")
                chosen = next(shot["selected_job"] for shot in film["shots"] if shot["id"] == "c1")
                report["checks"].append((tag + "-use-take", chosen == "src-alt"))
                original = page.locator("[data-take-preview='src-1']")
                if original.count():
                    original.click()
                    page.wait_for_timeout(250)
                    page.click("[data-take-use]")
                    page.wait_for_timeout(400)
            else:
                report["checks"].append((tag + "-preview-return", False))
                report["checks"].append((tag + "-use-take", False))
            page.evaluate("""() => {
              const title = document.getElementById('cinema-title');
              if (title) { title.value = 'Phase 910 saved'; title.dispatchEvent(new Event('input', { bubbles: true })); title.dispatchEvent(new Event('change', { bubbles: true })); }
              document.getElementById('btn-cinema-save')?.click();
            }""")
            page.wait_for_timeout(500)
            page.reload(wait_until="domcontentloaded")
            prepare(page, style, language, theme)
            saved = api("/api/cinema")
            reopened = player_state(page)
            report["checks"].append((tag + "-save-open", saved.get("title") == "Phase 910 saved" and reopened["cards"] >= 6 and reopened["width"] >= 0))
            page.evaluate("""() => {
              const chapter = document.querySelector("#film-workspace [data-chapter='B']");
              if (chapter) chapter.click();
              const card = document.querySelector("#film-workspace [data-shot='missing-1'], #cinema-shots .cinema-shot[data-id='missing-1']");
              if (card) card.click();
            }""")
            page.wait_for_timeout(500)
            missing = player_state(page)
            skip = page.locator("#director-media-skip")
            retry = page.locator("#director-media-retry")
            report["checks"].append((tag + "-missing", bool(missing["note"]) and skip.count() > 0 and retry.count() > 0))
            print(tag, "missing", missing, flush=True)
            page.screenshot(path=str(OUT / f"{tag}-missing.png"))
            page.close()
            (OUT / "ui_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        browser.close()
    (OUT / "ui_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    failed = [name for name, ok in report["checks"] if not ok]
    print(json.dumps({"failed": failed, "checks": report["checks"], "transitions": report["transitions"]}, indent=2))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
