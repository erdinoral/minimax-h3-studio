(() => {
  const STORAGE_PREFIX = "h3.welcomeSplash:";
  const VIDEO_SRC = "/static/welcome/pixel-coffee-girl-short.mp4";
  const MAX_MS = 45000;

  const splash = document.getElementById("welcome-splash");
  const video = document.getElementById("welcome-splash-video");
  if (!splash || !video) return;

  let cleaned = false;
  let watchdog = null;

  function storageKey(id) {
    return STORAGE_PREFIX + id;
  }

  function alreadyPlayed(id) {
    try {
      return localStorage.getItem(storageKey(id)) === "1";
    } catch {
      return false;
    }
  }

  function markPlayed(id) {
    try {
      localStorage.setItem(storageKey(id), "1");
    } catch {
      /* private mode / quota */
    }
  }

  function cleanup() {
    if (cleaned) return;
    cleaned = true;
    if (watchdog) {
      clearTimeout(watchdog);
      watchdog = null;
    }
    try {
      video.pause();
    } catch {
      /* ignore */
    }
    try {
      video.removeAttribute("src");
      video.load();
    } catch {
      /* ignore */
    }
    splash.hidden = true;
    splash.setAttribute("aria-hidden", "true");
  }

  function armWatchdog(ms) {
    if (watchdog) clearTimeout(watchdog);
    watchdog = setTimeout(cleanup, Math.max(1500, Math.min(MAX_MS, ms)));
  }

  async function playClaimed(sessionId) {
    if (cleaned || alreadyPlayed(sessionId)) return;
    // Claim before play so refresh / second tab cannot replay mid-clip.
    markPlayed(sessionId);

    splash.hidden = false;
    splash.setAttribute("aria-hidden", "false");
    video.controls = false;
    video.loop = false;
    video.autoplay = true;
    video.playsInline = true;
    video.muted = false;
    video.disablePictureInPicture = true;
    video.setAttribute("controlsList", "nodownload nofullscreen noremoteplayback");
    video.setAttribute("disablePictureInPicture", "");
    video.src = VIDEO_SRC;

    video.addEventListener("ended", cleanup, { once: true });
    video.addEventListener("error", cleanup, { once: true });
    video.addEventListener("abort", cleanup, { once: true });
    armWatchdog(MAX_MS);

    const tighten = () => {
      const d = Number(video.duration);
      if (Number.isFinite(d) && d > 0) armWatchdog(Math.ceil(d * 1000) + 2500);
    };
    if (video.readyState >= 1) tighten();
    else video.addEventListener("loadedmetadata", tighten, { once: true });

    try {
      await video.play();
    } catch {
      // Browser blocked unmuted autoplay — mute silently, no permission UI.
      video.muted = true;
      try {
        await video.play();
      } catch {
        cleanup();
      }
    }
  }

  async function playOnce(sessionId) {
    if (!sessionId || alreadyPlayed(sessionId)) return;

    if (navigator.locks && typeof navigator.locks.request === "function") {
      try {
        await navigator.locks.request(
          `h3-welcome-splash-${sessionId}`,
          { ifAvailable: true },
          async (lock) => {
            if (!lock) return;
            await playClaimed(sessionId);
          }
        );
        return;
      } catch {
        /* fall through to claim fallback */
      }
    }

    try {
      if (alreadyPlayed(sessionId)) return;
      const claimKey = storageKey(sessionId) + ":claim";
      const token = `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
      localStorage.setItem(claimKey, token);
      await new Promise((r) => setTimeout(r, 40));
      if (localStorage.getItem(claimKey) !== token || alreadyPlayed(sessionId)) return;
    } catch {
      if (alreadyPlayed(sessionId)) return;
    }
    await playClaimed(sessionId);
  }

  async function boot() {
    try {
      const h = await fetch("/api/health").then((r) => (r.ok ? r.json() : null));
      const id = h && h.startup_session_id;
      if (!id) return;
      await playOnce(String(id));
    } catch {
      /* health unavailable — show normal player */
    }
  }

  void boot();
})();
