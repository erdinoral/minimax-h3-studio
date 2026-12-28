(() => {
  const ASPECT_BASE = {
    "16:9": [1920, 1080],
    "9:16": [1080, 1920],
    "1:1": [1080, 1080],
    "21:9": [2560, 1080],
    "4:3": [1440, 1080],
  };

  const state = {
    duration: 5,
    quality: "736",
    aspect: "16:9",
    produceMode: "t2v", // t2v | continue | ref | face | v2v | cinema
    newVideoInput: "t2v", // t2v | i2v (both use the FL2VA graph)
    selectedJobId: null,
    clipPrompt: "",
    clipSeed: "",
    continueFrom: null,
    continueSourceManual: false,
    pendingContinueChild: null,
    playerCleared: true,
    jobStatusSnapshot: {},
    jobs: [],
    queueItems: [],
    cinemaShotOpen: {},
    cinemaChapterOpen: {},
    refImages: [], // { name, url }
    continueImages: [],
    faceImages: [],
    v2vVideos: [], // { name, url }
    faceLock: null,
    characterLock: null,
    faceLocks: [],
    characterLocks: [],
    faceScan: [],
    characterScan: [],
    swapAssign: {},
    swapSlots: {},
    v2vImages: [],
    v2vBackground: [],
    v2vKind: "motion", // "motion" | "swap"
    storyboardImages: [],
    cinema: { title: "", script: "", characters: [], locations: [], creatures: [], vehicles: [] },
    cinemaLibrary: { characters: [], locations: [], creatures: [], vehicles: [] },
    cinemaLibraryView: false,
    cinemaSheetRefs: { character: null, location: null, creature: null, vehicle: null },
    cinemaLookRefs: {},
    selectedCharacter: null,
    galleryItems: [],
    galleryLoaded: false,
    galleryKind: "video", // video | photo
    galleryVideoSelectMode: false,
    galleryVideoPickIds: [],
    galleryPhotoSelectMode: false,
    galleryPhotoPickNames: [],
    mergePickIds: [],
    galleryMergeMode: false,
    cinemaStudioMode: "seamless",
    filmMode: true,
    filmPlanBusy: false,
    firstFrameName: null,
    lastFrameName: null,
    refImageSize: "match",
    directorSessionId: null,
    directorReady: false,
    directorBrief: null,
    directorBusy: false,
    directorOnline: false,
    directorOfflineDetail: "",
    prodLane: "scene",
    studioWorkspace: "scene", // scene | director
    musicId: null,
    musicMeta: null,
    musicConcept: "",
    musicLyrics: "",
    musicLyricTimeline: [],
    projectPurpose: null, // short_film | music_video | ad | trailer | social | documentary | explainer | intro | outro
    projectStyle: null, // realistic | anime | disney | game | cgi_3d | comic | illustration | oil_paint | clay | found_footage
    projectSilent: false,
    progressHideTimer: null,
    lastRunningId: null,
    loraId: "",
    loraStrength: 0.75,
    loraApplied: false,
    loraCatalog: [],
    loraDownload: {},
    multishot: false,
    postPass: "",
    vfiModel: null, // null until /api/system reports; "" = no RIFE/FILM model installed
    // Director tabs: per-session chat state
    directorSessions: [], // { id, title, messages: [ {role, content} ] }
    directorSessionCounter: 0,
    directorTab: "chat",
    llmPub: null,
    llmDraftProvider: "",
    llmModelsSeq: 0,
    ollamaModels: [],
    lmstudioModels: [],
    llamacppModels: [],
  };

  let h3AccelerationSaveQueue = Promise.resolve();
  let h3AccelerationLatestSave = Promise.resolve();
  let pendingSpeedSpectrumApply = Promise.resolve(true);
  let pendingDraftLoraApply = Promise.resolve(true);
  let draftLoraRequest = 0;
  // Scene draft uses Pika Flex FL2VA. Motion draft uses the Ref2VA companion.
  // Medium is the older undistilled 12-step recipe and does not take a speed LoRA.
  const DRAFT_LORA_ID = "pika-flex-fl2va";
  const DRAFT_LORA_FILE = "pika_h3_flex_fl2va_comfy_bf16.safetensors";
  const DRAFT_LORA_STEPS = 6;
  const DRAFT_LORA_COMPANION_ID = "pika-flex-ref2va";
  const DRAFT_LORA_COMPANION_FILE = "pika_h3_flex_ref2va_comfy_bf16.safetensors";
  const OLD_DRAFT_LORA_IDS = ["erosmax-beta1-fl2v-4step", "lightx2v-fl2v-4step-v12", "lightx2v-hybrid-r48"];
  const SPEED_LORA_PROFILES = ["draft"];

  function motionDraftActive() {
    return state.studioWorkspace === "motion";
  }

  function draftLoraChoice() {
    return motionDraftActive()
      ? { id: DRAFT_LORA_COMPANION_ID, file: DRAFT_LORA_COMPANION_FILE }
      : { id: DRAFT_LORA_ID, file: DRAFT_LORA_FILE };
  }

  function prepareDraftLora(kind) {
    const request = ++draftLoraRequest;
    if (!SPEED_LORA_PROFILES.includes(kind)) {
      pendingDraftLoraApply = Promise.resolve(true);
      // A speed adapter belongs to its preset, not the next quality profile.
      syncLoraSelection(selectedLoraIds().filter(id => {
        const item = state.loraCatalog.find(row => row.id === id);
        return id !== DRAFT_LORA_ID && id !== DRAFT_LORA_COMPANION_ID && !OLD_DRAFT_LORA_IDS.includes(id) &&
          item?.file !== DRAFT_LORA_FILE && item?.file !== DRAFT_LORA_COMPANION_FILE &&
          !item?.preset && item?.category !== "speed";
      }), false);
      return;
    }
    for (const id of ["steps", "cinema-steps"]) if ($(id)) $(id).value = String(DRAFT_LORA_STEPS);
    ensureCinema().steps = DRAFT_LORA_STEPS;
    pendingDraftLoraApply = (async () => {
      if (!state.loraCatalog.length) await loadLoras();
      const choice = draftLoraChoice();
      const spec = state.loraCatalog.find(item => item.id === choice.id || item.file === choice.file);
      const en = typeof window === "undefined" || window.h3Lang?.() !== "tr";
      if (!spec) throw Error(en
        ? "Draft LoRA not found. Update Studio and try again."
        : "Taslak LoRA bulunamadı. Studio'yu güncelleyip yeniden deneyin.");
      const otherId = choice.id === DRAFT_LORA_ID ? DRAFT_LORA_COMPANION_ID : DRAFT_LORA_ID;
      const companion = state.loraCatalog.find(item => item.id === otherId);
      const ready = await downloadCatalogLora(spec, false);
      if (companion) {
        try {
          await downloadCatalogLora(companion, false);
        } catch (error) {
          // Motion draft cannot fall back to the FL2VA adapter.
          if (motionDraftActive()) throw error;
        }
      }
      if (request !== draftLoraRequest) return true;
      if (!ready?.ready) throw Error(en
        ? "Could not download the Draft LoRA."
        : "Taslak LoRA indirilemedi.");
      const ids = selectedLoraIds().filter(id => {
        const item = state.loraCatalog.find(row => row.id === id);
        return item && item.file !== DRAFT_LORA_FILE && item.file !== DRAFT_LORA_COMPANION_FILE &&
          id !== DRAFT_LORA_ID && id !== DRAFT_LORA_COMPANION_ID &&
          !item.preset && item.category !== "speed";
      });
      // Keep character/style adapters; replace other acceleration adapters.
      if (ids.length >= 5) throw Error(en
        ? "Free one LoRA slot for the Draft LoRA."
        : "Taslak LoRA için bir LoRA seçim yerini boşaltın.");
      syncLoraSelection([...ids, ready.id], false);
      for (const key of ["sampler", "scheduler"]) {
        const select = $(key);
        const value = ready[key] || (key === "sampler" ? "lcm" : "simple");
        if (select) {
          if (![...select.options].some(opt => opt.value === value)) {
            const option = document.createElement("option");
            option.value = value; option.textContent = value; select.appendChild(option);
          }
          select.value = value;
        }
      }
      if (state.cinemaLoaded) await saveCinema(true);
      return true;
    })().catch(error => { toast(String(error.message || error)); return false; });
  }

  async function waitForDraftLora() {
    if (!await pendingDraftLoraApply) {
      const en = typeof window === "undefined" || window.h3Lang?.() !== "tr";
      throw Error(en
        ? "Draft LoRA is not ready; try selecting Draft again."
        : "Taslak LoRA hazır değil; Taslak seçimini tekrar deneyin.");
    }
  }

  function saveH3AccelerationSettings(changes) {
    const request = h3AccelerationSaveQueue.then(async () => {
      const response = await fetch("/api/h3-acceleration", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(changes),
      });
      const result = await response.json();
      if (!response.ok) throw Error(errDetail(result));
      return result;
    });
    h3AccelerationLatestSave = request;
    h3AccelerationSaveQueue = request.then(() => undefined, () => undefined);
    return request;
  }

  const CHROME_FIT_KEY = "h3-chrome-fit";
  function chromeFitEnabled() {
    try {
      const v = localStorage.getItem(CHROME_FIT_KEY);
      if (v === null || v === undefined || v === "") return true;
      return v === "1" || v === "true";
    } catch {
      return true;
    }
  }
  function applyChromeFit(on) {
    const enabled = on !== false;
    document.documentElement.classList.toggle("chrome-fit", enabled);
    document.body.classList.toggle("chrome-fit", enabled);
    const cb = $("settings-chrome-fit");
    if (cb) cb.checked = enabled;
    try {
      localStorage.setItem(CHROME_FIT_KEY, enabled ? "1" : "0");
    } catch {
      /* ignore */
    }
  }
  function syncChromeFitFromStorage() {
    applyChromeFit(chromeFitEnabled());
  }

  function purposeLabel(k) {
    return (typeof window.t === "function" ? window.t("purpose." + k) : k) || k;
  }
  function styleLabel(k) {
    return (typeof window.t === "function" ? window.t("style." + k) : k) || k;
  }
  const PURPOSE_KEYS = [
    "short_film",
    "music_video",
    "ad",
    "product_demo",
    "trailer",
    "social",
    "documentary",
    "explainer",
    "handmade",
    "intro",
    "outro",
  ];
  const CINEMA_PURPOSE_KEYS = ["short_film", "music_video", "ad", "product_demo", "explainer", "handmade", "intro", "outro"];
  // Kept as inert compatibility values while old saved settings are loaded.
  // The public UI no longer exposes this mode.
  const ADULT_LORA_ID = "erosmax-4step";
  const ADULT_PURPOSE = "adult";
  function purposeKeysForUi() {
    return PURPOSE_KEYS.slice();
  }

  function cinemaPurposeLabel(id) {
    const labels = {
      short_film: tt("cinema.production.filmTrailer"),
      music_video: tt("cinema.production.musicVideo"),
      ad: tt("cinema.production.ad"),
      product_demo: purposeLabel("product_demo"),
      intro: tt("cinema.production.intro"),
      outro: tt("cinema.production.outro"),
    };
    return labels[id] || purposeLabel(id);
  }

  function isAdultLoraSpec() { return false; }
  function visibleLoraCatalog() { return state.loraCatalog || []; }
  function isStillLoraSpec(spec) { return !!(spec && (spec.graphs || []).includes("still")); }
  function videoLoraCatalog() { return visibleLoraCatalog().filter((spec) => !isStillLoraSpec(spec)); }

  function setPostPass(v) {
    const raw = String(v || "").trim().toLowerCase();
    const next = raw === "vfi" && state.vfiModel !== "" ? raw : "";
    state.postPass = next;
    document.querySelectorAll(".fps-toggle").forEach((input) => { input.checked = next === "vfi"; });
  }

  function setBackdrop(v) {
    state.backdrop = v === "green" || v === "blue" ? v : "";
    document.querySelectorAll(".backdrop-chips .chip").forEach((b) => {
      b.classList.toggle("on", (b.dataset.backdrop || "") === state.backdrop);
    });
  }

  function syncVfiChips() {
    const on = !!state.vfiModel;
    document.querySelectorAll(".fps-toggle").forEach((input) => {
      input.disabled = !on;
      input.closest(".fps-switch")?.setAttribute("title", tt(on ? "fps.title" : "fps.noModel"));
    });
    if (!on && state.postPass === "vfi") setPostPass("");
  }

  function syncAdultContentUi() {
    const on = !!state.adultContentEnabled;
    document.querySelectorAll(".adult-only").forEach((el) => {
      el.classList.toggle("hidden", !on);
    });
    $("settings-adult-on")?.classList.toggle("hidden", !on);
    $("settings-adult-off")?.classList.toggle("hidden", on);
    const status = $("settings-adult-status");
    if (status) status.textContent = on ? tt("settings.adultOn") : "";
    if (!on) {
      if (state.projectPurpose === ADULT_PURPOSE) {
        state.projectPurpose = null;
        syncProjectChips();
      }
      if (state.loraApplied && (state.loraId === ADULT_LORA_ID || isAdultLoraSpec(appliedLoraSpec()))) {
        if ($("lora-select")) $("lora-select").value = "";
        if ($("cinema-lora-select")) $("cinema-lora-select").value = "";
        state.loraId = "";
        state.loraApplied = false;
        if ($("steps")) $("steps").value = "20";
        if ($("sampler")) $("sampler").value = "res_multistep";
        updateLoraHint();
      }
      const bg = $("bible-genre");
      if (bg && bg.value === ADULT_PURPOSE) bg.value = "short_film";
    }
    fillLoraSelect();
    fillLoraShop();
  }
  window.syncAdultContentUi = syncAdultContentUi;

  async function loadStudioSettings() {
    try {
      const data = await fetch("/api/studio/settings").then((r) => r.json());
      state.adultContentEnabled = !!data.adult_content_enabled;
    } catch (_) {
      state.adultContentEnabled = false;
    }
    syncAdultContentUi();
  }

  async function setAdultContentEnabled(enabled) {
    const on = !!enabled;
    if (on) {
      const ok = !!$("settings-adult-confirm")?.checked;
      if (!ok) {
        toast(tt("settings.adultNeedConfirm"));
        return;
      }
    }
    try {
      const r = await fetch("/api/studio/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ adult_content_enabled: on }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data) || tt("settings.adultSaveFail"));
      state.adultContentEnabled = !!data.adult_content_enabled;
      syncAdultContentUi();
      toast(on ? tt("settings.adultEnabledToast") : tt("settings.adultDisabledToast"));
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  async function applyAdultProductionPreset() {
    setProduceMode("t2v");
    setDuration(5);
    setQuality("736");
    if ($("steps")) $("steps").value = "4";
    const samp = $("sampler");
    if (samp) {
      if (![...samp.options].some((o) => o.value === "er_sde")) {
        const opt = document.createElement("option");
        opt.value = "er_sde";
        opt.textContent = "er_sde";
        samp.appendChild(opt);
      }
      samp.value = "er_sde";
    }
    if ($("prompt-rewriter-enabled")) $("prompt-rewriter-enabled").checked = false;
    if (!state.loraCatalog.length) await loadLoras();
    const sel = $("lora-select");
    if (sel && [...sel.options].some((o) => o.value === ADULT_LORA_ID)) {
      sel.value = ADULT_LORA_ID;
      if ($("cinema-lora-select")) $("cinema-lora-select").value = ADULT_LORA_ID;
    }
    await applyLora();
    toast(tt("toast.adultPreset"));
  }
  const STYLE_KEYS = [
    "realistic",
    "anime",
    "disney",
    "game",
    "cgi_3d",
    "comic",
    "illustration",
    "oil_paint",
    "clay",
    "found_footage",
  ];
  const STYLE_HINT = {
    realistic:
      "photorealistic live-action cinematography, natural skin texture, realistic reflections, film grain",
    anime:
      "high-end Japanese 2D anime cinematic, cel shading, sakuga motion, detailed painted backgrounds — not live-action",
    disney:
      "Disney/Pixar-quality 3D character animation, appealing proportions, subsurface scattering, stylized (not photoreal) faces, studio lighting",
    game:
      "AAA video-game cinematic (Unreal Engine 5), ray-traced lighting, game-character look, cinematic in-engine camera",
    cgi_3d:
      "premium 3D CGI animation, physically based rendering, cinematic studio lighting — not live-action",
    comic:
      "stylized comic-book cinematic, inked linework, graphic color blocking, halftone accents",
    illustration: "illustrated storybook cinematic, painterly 2D, storybook lighting",
    oil_paint: "oil-painting animated cinematic, visible brushstrokes, classical palette",
    clay: "claymation / stop-motion look, tactile clay surfaces, miniature set lighting",
    found_footage: "handheld found-footage documentary camera, natural light, raw texture",
  };

  function queueBtnLabel(n) {
    const count = Number(n) || 0;
    return count ? tf("dir.queueN", { n: String(count) }) : tt("dir.queue");
  }

  function tt(key) {
    return typeof t === "function" ? t(key) : key;
  }
  function tf(key, map) {
    let s = tt(key);
    if (map) {
      Object.keys(map).forEach((k) => {
        s = s.split("{" + k + "}").join(String(map[k]));
      });
    }
    return s;
  }
  function tToast(key, map) {
    toast(tf(key, map || {}));
  }
  function tConfirm(key, map) {
    return confirm(tf(key, map || {}));
  }
  /** Explanations stay out of the layout: hover (1s delay) or click opens, leaving closes. */
  function infoTipHtml(text) {
    const safe = htmlEsc(text);
    return `<button type="button" class="info-tip" aria-label="${safe}">?<span class="info-tip-pop" role="tooltip">${safe}</span></button>`;
  }
  document.addEventListener("click", (e) => {
    const tip = e.target.closest?.(".info-tip");
    document.querySelectorAll(".info-tip.open").forEach((open) => { if (open !== tip) open.classList.remove("open"); });
    if (!tip) return;
    e.preventDefault();
    e.stopPropagation();
    tip.classList.toggle("open");
  }, true);
  document.addEventListener("mouseout", (e) => {
    const tip = e.target.closest?.(".info-tip");
    if (tip && !tip.contains(e.relatedTarget)) tip.classList.remove("open");
  });
  /** Native prompt/confirm garble Turkish on some Windows WebView builds and ignore the app theme. */
  function askDialog({ title, message = "", label = "", value = null, okLabel = tt("film.ws.ok") }) {
    return new Promise((resolve) => {
      const dialog = document.createElement("dialog");
      dialog.className = "film-import-dialog ui-ask-dialog";
      const heading = document.createElement("h2");
      heading.textContent = title;
      dialog.append(heading);
      if (message) {
        const p = document.createElement("p");
        p.textContent = message;
        dialog.append(p);
      }
      let input = null;
      if (value !== null) {
        const field = document.createElement("label");
        field.textContent = label;
        input = document.createElement("input");
        input.type = "text";
        input.value = value;
        field.append(input);
        dialog.append(field);
      }
      const actions = document.createElement("div");
      actions.className = "ui-ask-actions";
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.textContent = tt("cinema.sceneCancel");
      const ok = document.createElement("button");
      ok.type = "button";
      ok.className = "ui-ask-ok";
      ok.textContent = okLabel;
      actions.append(cancel, ok);
      dialog.append(actions);
      let done = false;
      const finish = (result) => {
        if (done) return;
        done = true;
        dialog.close();
        dialog.remove();
        resolve(result);
      };
      const accept = () => finish(input ? input.value : true);
      const reject = () => finish(input ? null : false);
      dialog.addEventListener("cancel", (ev) => { ev.preventDefault(); reject(); });
      cancel.addEventListener("click", reject);
      ok.addEventListener("click", accept);
      input?.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") { ev.preventDefault(); accept(); }
      });
      document.body.append(dialog);
      dialog.showModal();
      if (input) { input.focus(); input.select(); } else ok.focus();
    });
  }
  function uiLang() {
    return typeof h3Lang === "function" ? h3Lang() : "tr";
  }
  function uiLocale(english) {
    return { tr: "tr-TR", fr: "fr-FR", es: "es-ES", de: "de-DE", pl: "pl-PL" }[uiLang()] || english;
  }

  const CINEMA_LOOK_PRESETS = {
    auto: {
      camera: "auto",
      palette: "auto",
      lighting: "auto",
      era: "auto",
      purpose: "auto",
      style: "auto",
      audio: "film",
    },
    feature: {
      camera: "35mm",
      palette: "kodak",
      lighting: "volumetric",
      era: "present",
      purpose: "short_film",
      style: "realistic",
      audio: "film",
    },
    handheld: {
      camera: "handheld",
      palette: "rec709",
      lighting: "natural",
      era: "present",
      purpose: "social",
      style: "realistic",
      audio: "film",
    },
    documentary: {
      camera: "16mm",
      palette: "rec709",
      lighting: "natural",
      era: "present",
      purpose: "documentary",
      style: "realistic",
      audio: "film",
    },
    commercial: {
      camera: "35mm",
      palette: "teal_orange",
      lighting: "studio",
      era: "present",
      purpose: "ad",
      style: "realistic",
      audio: "film",
    },
    music_video: {
      camera: "anamorphic2x",
      palette: "neon",
      lighting: "neon",
      era: "present",
      purpose: "music_video",
      style: "realistic",
      audio: "silent",
    },
    anamorphic: {
      camera: "anamorphic2x",
      palette: "teal_orange",
      lighting: "volumetric",
      era: "present",
      purpose: "short_film",
      style: "realistic",
      audio: "film",
    },
    found_footage: {
      camera: "handheld",
      palette: "bleach",
      lighting: "natural",
      era: "present",
      purpose: "documentary",
      style: "found_footage",
      audio: "film",
    },
    noir: {
      camera: "35mm",
      palette: "noir",
      lighting: "practical",
      era: "present",
      purpose: "short_film",
      style: "realistic",
      audio: "film",
    },
    golden: {
      camera: "35mm",
      palette: "golden_hour",
      lighting: "natural",
      era: "present",
      purpose: "short_film",
      style: "realistic",
      audio: "film",
    },
    retro_80s: {
      camera: "35mm",
      palette: "neon",
      lighting: "neon",
      era: "1980s",
      purpose: "music_video",
      style: "realistic",
      audio: "silent",
    },
    sci_fi_hard: {
      camera: "35mm",
      palette: "cold",
      lighting: "practical",
      era: "near_future",
      purpose: "short_film",
      style: "realistic",
      audio: "film",
    },
    sci_fi_opera: {
      camera: "imax65",
      palette: "bleach",
      lighting: "natural",
      era: "near_future",
      purpose: "short_film",
      style: "realistic",
      audio: "film",
    },
    sci_fi_wasteland: {
      camera: "35mm",
      palette: "warm",
      lighting: "hard_sun",
      era: "near_future",
      purpose: "short_film",
      style: "realistic",
      audio: "film",
    },
    sci_fi_alien: {
      camera: "anamorphic2x",
      palette: "cold",
      lighting: "volumetric",
      era: "near_future",
      purpose: "short_film",
      style: "realistic",
      audio: "film",
    },
    micro_expression: {
      camera: "35mm",
      palette: "rec709",
      lighting: "studio",
      era: "present",
      purpose: "short_film",
      style: "realistic",
      audio: "film",
    },
    product_minimal: {
      camera: "35mm",
      palette: "rec709",
      lighting: "studio",
      era: "present",
      purpose: "commercial",
      style: "realistic",
      audio: "film",
    },
    title_sequence: {
      camera: "35mm",
      palette: "noir",
      lighting: "practical",
      era: "present",
      purpose: "intro",
      style: "realistic",
      audio: "film",
    },
    handdrawn_live: {
      camera: "35mm",
      palette: "pastel",
      lighting: "natural",
      era: "present",
      purpose: "short_film",
      style: "illustration",
      audio: "film",
    },
    cgi_short: {
      camera: "35mm",
      palette: "teal_orange",
      lighting: "studio",
      era: "present",
      purpose: "short_film",
      style: "cgi_3d",
      audio: "film",
    },
    music_video_cool: {
      camera: "steadicam",
      palette: "neon",
      lighting: "neon",
      era: "present",
      purpose: "music_video",
      style: "realistic",
      audio: "silent",
    },
    technical_cutaway: {
      camera: "steadicam",
      palette: "rec709",
      lighting: "studio",
      era: "present",
      purpose: "explainer",
      style: "cgi_3d",
      audio: "film",
    },
    xray: {
      camera: "steadicam",
      palette: "cold",
      lighting: "studio",
      era: "present",
      purpose: "explainer",
      style: "cgi_3d",
      audio: "film",
    },
    blueprint: {
      camera: "steadicam",
      palette: "cold",
      lighting: "studio",
      era: "present",
      purpose: "explainer",
      style: "cgi_3d",
      audio: "film",
    },
  };
  const CINEMA_LOOKS_BY_PURPOSE = {
    auto: null,
    short_film: ["feature", "anamorphic", "noir", "golden", "sci_fi_hard", "sci_fi_opera", "sci_fi_wasteland", "sci_fi_alien", "micro_expression", "handdrawn_live", "cgi_short"],
    music_video: ["music_video", "music_video_cool", "retro_80s"],
    ad: ["commercial", "product_minimal"],
    product_demo: ["product_minimal", "commercial"],
    explainer: ["technical_cutaway", "xray", "blueprint", "product_minimal", "cgi_short"],
    intro: ["title_sequence", "noir", "sci_fi_hard", "sci_fi_opera"],
    outro: ["title_sequence", "noir", "golden"],
  };

  const CINEMA_SETUP_OPTIONS = {
    look: [
      ["auto", "Auto"],
      ["feature", "Feature"],
      ["handheld", "Handheld"],
      ["documentary", "Documentary"],
      ["commercial", "Commercial"],
      ["music_video", "Music video"],
      ["anamorphic", "Anamorphic"],
      ["found_footage", "Found footage"],
      ["noir", "Noir"],
      ["golden", "Golden hour"],
      ["retro_80s", "80s"],
      ["sci_fi_hard", "Sci-fi · deep space"],
      ["sci_fi_opera", "Sci-fi · space opera"],
      ["sci_fi_wasteland", "Sci-fi · wasteland"],
      ["sci_fi_alien", "Sci-fi · alien ecology"],
      ["micro_expression", "Micro-expression"],
      ["product_minimal", "Product minimal"],
      ["title_sequence", "Title sequence"],
      ["handdrawn_live", "Hand-drawn live"],
      ["cgi_short", "3D CGI short"],
      ["music_video_cool", "Music video cool"],
      ["technical_cutaway", "Technical cutaway"],
      ["xray", "X-ray"],
      ["blueprint", "Blueprint"],
    ],
    camera: [
      ["auto", "Auto"],
      ["35mm", "35mm"],
      ["anamorphic2x", "Anamorphic 2x"],
      ["16mm", "16mm"],
      ["imax65", "IMAX 65mm"],
      ["steadicam", "Steadicam"],
      ["handheld", "Handheld"],
      ["drone", "Drone"],
      ["iphone", "iPhone"],
      ["gopro", "GoPro"],
      ["crane", "Crane"],
    ],
    palette: [
      ["auto", "Auto"],
      ["teal_orange", "Teal & orange"],
      ["noir", "Noir"],
      ["warm", "Warm"],
      ["cold", "Cold"],
      ["neon", "Neon"],
      ["pastel", "Pastel"],
      ["bleach", "Bleach bypass"],
      ["golden_hour", "Golden hour"],
      ["kodak", "Kodak"],
      ["rec709", "Rec.709"],
    ],
    lighting: [
      ["auto", "Auto"],
      ["natural", "Natural"],
      ["studio", "Studio"],
      ["neon", "Neon"],
      ["candle", "Candle"],
      ["overcast", "Overcast"],
      ["hard_sun", "Hard sun"],
      ["moonlight", "Moonlight"],
      ["volumetric", "Volumetric"],
      ["practical", "Practical"],
    ],
    era: [
      ["auto", "Auto"],
      ["1920s", "1920s"],
      ["1950s", "1950s"],
      ["1970s", "1970s"],
      ["1980s", "1980s"],
      ["1990s", "1990s"],
      ["2000s", "2000s"],
      ["present", "Present"],
      ["near_future", "Near future"],
      ["medieval", "Medieval"],
      ["ancient", "Ancient"],
    ],
  };
  const CINEMA_SETUP_META = {
    look: { labelKey: "cinema.setup.look", helpKey: "cinema.setup.lookHelp", icon: "🎞" },
    camera: { labelKey: "cinema.setup.camera", helpKey: "cinema.setup.cameraHelp", icon: "📷" },
    palette: { labelKey: "cinema.setup.palette", helpKey: "cinema.setup.paletteHelp", icon: "🎨" },
    lighting: { labelKey: "cinema.setup.lighting", helpKey: "cinema.setup.lightingHelp", icon: "💡" },
    era: { labelKey: "cinema.setup.era", helpKey: "cinema.setup.eraHelp", icon: "📅" },
    purpose: { labelKey: "cinema.setup.purpose", helpKey: "cinema.setup.purposeHelp", icon: "🎬" },
    style: { labelKey: "cinema.setup.style", helpKey: "cinema.setup.styleHelp", icon: "✦" },
  };

  function cinemaId() {
    return (
      (crypto.randomUUID && crypto.randomUUID()) ||
      "c" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8)
    );
  }

  function emptyCinema() {
    return {
      film_id: "",
      updated_at: 0,
      title: "",
      script: "",
      role_script: "",
      shots: [],
      chapters: [],
      setup: {
        look: "auto",
        camera: "auto",
        palette: "auto",
        lighting: "auto",
        era: "auto",
        purpose: "auto",
        style: "auto",
      },
      duration: 5,
      continuum_grouping: 'cuts',
      quality: "736",
      steps: 20,
      seed: -1,
      seed_lock: false,
      lora_selection: [],
      lora_weights: {},
      image_provider: "image_studio",
      audio: {
        mode: "film",
        score_id: "",
        score_name: "",
        voice_lang: "English",
        last_batch: "",
      },
      characters: [],
      locations: [],
      creatures: [],
      vehicles: [],
      studio_mode: "",
      film_rules: { visual_language: "", lighting: "", world_physics: "", camera_axis: "", performance: "", sound: "", audience: "" },
      audience_reveals: [],
    };
  }

  function ensureCinema() {
    const base = emptyCinema();
    state.cinema = { ...base, ...(state.cinema || {}) };
    state.cinema.setup = { ...base.setup, ...(state.cinema.setup || {}) };
    state.cinema.audio = { ...base.audio, ...(state.cinema.audio || {}) };
    // Spoken dialogue defaults to English. EN UI always pins English; TR UI keeps
    // whatever is set (default English) so users can still get pure English clips.
    if (typeof window.h3Lang === "function" && window.h3Lang() !== "tr") {
      state.cinema.audio.voice_lang = "English";
    }
    if (!Array.isArray(state.cinema.shots)) state.cinema.shots = [];
    if (!Array.isArray(state.cinema.chapters)) state.cinema.chapters = [];
    if (state.cinema.role_script == null) state.cinema.role_script = "";
    if (!Array.isArray(state.cinema.characters)) state.cinema.characters = [];
    if (!Array.isArray(state.cinema.locations)) state.cinema.locations = [];
    if (!Array.isArray(state.cinema.creatures)) state.cinema.creatures = [];
    if (!Array.isArray(state.cinema.vehicles)) state.cinema.vehicles = [];
    return state.cinema;
  }

  function cinemaSetupOptions(key) {
    if (key === "purpose") {
      return [["auto", tt("cinema.auto")]].concat(
        CINEMA_PURPOSE_KEYS.map((id) => [id, cinemaPurposeLabel(id)])
      );
    }
    if (key === "style") {
      return [["auto", tt("cinema.auto")]].concat(STYLE_KEYS.map((id) => [id, styleLabel(id)]));
    }
    let rows = CINEMA_SETUP_OPTIONS[key] || [["auto", "Auto"]];
    if (key === "look") {
      const purpose = (ensureCinema().setup || {}).purpose || "auto";
      const allowed = CINEMA_LOOKS_BY_PURPOSE[purpose];
      if (Array.isArray(allowed)) rows = rows.filter(([id]) => id === "auto" || allowed.includes(id));
    }
    return rows.map(([id, fallback]) => {
      if (id === "auto") return [id, tt("cinema.auto")];
      if (key === "look") return [id, tt("cinema.look." + id) || fallback];
      if (key === "era") {
        const k = "cinema.era." + id;
        const v = tt(k);
        return [id, v !== k ? v : fallback];
      }
      return [id, fallback];
    });
  }

  function applyCinemaLookPreset(lookId) {
    const id = CINEMA_LOOK_PRESETS[lookId] ? lookId : "auto";
    const bundle = CINEMA_LOOK_PRESETS[id];
    const c = ensureCinema();
    c.setup = c.setup || {};
    c.setup.look = id;
    c.setup.camera = bundle.camera;
    c.setup.palette = bundle.palette;
    c.setup.lighting = bundle.lighting;
    c.setup.era = bundle.era;
    c.setup.purpose = bundle.purpose;
    c.setup.style = bundle.style;
    if (bundle.audio) cinemaAudio().mode = bundle.audio;
  }

  function cinemaSetupValueLabel(key, id) {
    const found = cinemaSetupOptions(key).find((row) => row[0] === id);
    return (found && found[1]) || tt("cinema.auto");
  }

  function withStyleLock(prompt) {
    const s = state.projectStyle;
    const hint = s && STYLE_HINT[s];
    if (!hint) return prompt;
    const needle = hint.slice(0, 28).toLowerCase();
    if ((prompt || "").toLowerCase().includes(needle)) return prompt;
    return `${(prompt || "").trim()}\n\nVisual style lock: ${hint}. Stay in this look for the whole shot.`;
  }

  const $ = (id) => document.getElementById(id);

  function toast(msg) {
    $("prod-text").textContent = msg;
  }
  window.h3Toast = toast;
  window.h3ErrDetail = (data) => errDetail(data);
  window.h3RefreshJobs = () => refreshJobs();
  /** Open a finished job in the player and show Result (Game tab: the H3 source clip). */
  window.h3PlayJob = (id) => {
    const job = (state.jobs || []).find((j) => j.id === id);
    if (!job) return false;
    selectJob(job);
    showMotionResult();
    return true;
  };

  /** Feedback visible in director dock (prod bar is often off-screen when modal is open). */
  function directorLlmFeedback(msg, kind) {
    const hint = $("llm-prod-hint");
    if (hint && msg) {
      hint.textContent = msg;
      hint.classList.remove("llm-feedback-ok", "llm-feedback-warn", "llm-feedback-err");
      if (kind === "ok") hint.classList.add("llm-feedback-ok");
      if (kind === "warn") hint.classList.add("llm-feedback-warn");
      if (kind === "err") hint.classList.add("llm-feedback-err");
    }
    const st = $("director-status");
    if (st && msg && kind && kind !== "ok") {
      st.textContent = msg.length > 96 ? msg.slice(0, 93) + "…" : msg;
      st.classList.toggle("on", false);
      st.classList.toggle("off", true);
    }
    if (msg) toast(msg);
  }

  async function copyText(text, okMsg) {
    const t = (text == null ? "" : String(text)).trim();
    if (!t) {
      toast(tt("toast.noPrompt"));
      return false;
    }
    try {
      await navigator.clipboard.writeText(t);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = t;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
      } finally {
        ta.remove();
      }
    }
    toast(okMsg || tt("toast.copied"));
    return true;
  }

  function jobVideoSeconds(job) {
    if (job.mode === 'continuum' && Number(job.continuum_chunk_seconds) > 0) {
      const count = job.continuum_prompts?.length || job.native_context_chunks || 1;
      return Number(job.continuum_chunk_seconds) * count;
    }
    return job.duration;
  }

  function jobProductionMeta(job) {
    const en = window.h3Lang?.() !== "tr";
    const bits = [`${jobVideoSeconds(job) || "?"}${tt("sec")} · ${job.width || "?"}×${job.height || "?"} · ${job.mode || "t2v"}`];
    if (job.h3_models?.unet) bits.push(`Model: ${job.h3_models.unet}`);
    if (job.steps != null) bits.push(`${en ? "Steps" : "Adım"}: ${job.steps} · ${job.sampler || ""}`);
    const spectrum = job.effective_spectrum;
    if (spectrum) bits.push(spectrum.enabled ? `Spectrum: ${spectrum.video_blend_weight != null && Number.isFinite(Number(spectrum.video_blend_weight)) ? Math.round(Number(spectrum.video_blend_weight)*100)+'%' : (en?'on':'açık')}` : `Spectrum: ${en?'off':'kapalı'}`);
    if (job.mode === 'continuum') {
      const chunks = job.native_context_chunks || job.continuum_prompts?.length || 1;
      bits.push(`${en ? 'Native sequence' : 'Native sekans'}: ${chunks} × ${job.continuum_chunk_seconds || job.duration || '?'}${tt('sec')}`);
      if (job.continuity_method === 'native_prefix' || job.continuum_resume) bits.push(en ? 'Continuation: saved native context' : 'Devam: kaydedilmiş native bağlam');
      else if (job.continuity_method === 'native_latent_tail') bits.push(en ? 'Native video/audio tail · 22 frames' : 'Doğal görüntü/ses bağlamı · 22 kare');
      else if (job.continue_from) bits.push(en ? 'Between jobs: previous last frame' : 'İşler arası: önceki son kare');
      if (job.continuum_reference_size) bits.push(`${en ? 'Reference size' : 'Referans boyutu'}: ${job.continuum_reference_size}`);
      if (job.continuum_grouping === 'chapter') bits.push(en ? 'One sequence per chapter' : 'Bölüm başına tek sekans');
    }
    const names = String(job.effective_lora_name ?? job.lora_name ?? "").split("|").filter(Boolean);
    const strengths = job.effective_lora_strength;
    if (names.length) bits.push("LoRA: " + names.map(name => {
      const weight = typeof strengths === "object" && strengths ? strengths[name] : (strengths ?? job.lora_strengths?.[name] ?? job.lora_strength);
      return name.replace(/\.safetensors$/i, "") + (weight != null ? ` (${weight})` : "");
    }).join(" + "));
    else if (job.effective_lora_name !== undefined) bits.push(en ? "LoRA: none" : "LoRA: yok");
    if (job.character_manifest?.length) bits.push(`${en ? "Cast" : "Oyuncular"}: ` + job.character_manifest.map(actor => actor.name).join(", "));
    return bits.join(" · ");
  }

  function setClipPrompt(text, meta, seed) {
    state.clipPrompt = text == null ? "" : String(text);
    const has = !!state.clipPrompt.trim();
    const pre = $("clip-prompt-text");
    if (pre) pre.textContent = has ? state.clipPrompt : tt("clip.empty");
    const metaEl = $("clip-prompt-meta");
    if (metaEl) metaEl.textContent = meta || "";
    if (seed !== undefined) {
      state.clipSeed =
        seed != null && seed !== "" && Number(seed) >= 0 ? String(seed) : "";
    } else if (!has) {
      state.clipSeed = "";
    }
    const s = state.clipSeed || "";
    const seedEl = $("clip-prompt-seed");
    if (seedEl) {
      if (s) {
        seedEl.hidden = false;
        seedEl.textContent = tf("clip.seed", { seed: s }) || `Seed: ${s}`;
      } else {
        seedEl.hidden = true;
        seedEl.textContent = "";
      }
    }
    $("btn-open-prompt")?.classList.toggle("hidden", !has);
  }

  function openPromptView(text, meta, seed, jobId, videoUrl) {
    if (text !== undefined) setClipPrompt(text, meta, seed);
    const t = (state.clipPrompt || "").trim();
    if (!t) {
      toast(tt("toast.noClipPrompt"));
      return;
    }
    const pre = $("clip-prompt-text");
    if (pre) pre.textContent = t;
    const report = $('clip-diagnostics-link');
    const reportJobId = jobId || (text === undefined ? state.selectedJobId : null);
    const save = $("btn-save-library-prompt");
    if (save) {
      const preview = videoUrl || state.jobs.find((job) => job.id === reportJobId)?.output?.url;
      save.onclick = () => window.h3PromptLibrary.openEditor({ prompt: t, video: preview });
    }
    if (report) {
      report.classList.toggle('hidden', !reportJobId);
      report.href = reportJobId ? `/api/jobs/${encodeURIComponent(reportJobId)}/diagnostics` : '';
    }
    $("view-clip-prompt")?.classList.remove("hidden");
  }

  function closePromptView() {
    $("view-clip-prompt")?.classList.add("hidden");
  }

  function syncFilePickName(input) {
    const wrap = input?.closest?.(".file-pick");
    const nameEl = wrap?.querySelector(".file-pick-name");
    if (!nameEl) return;
    const files = input.files;
    if (!files || !files.length) return;
    nameEl.textContent = files.length === 1 ? files[0].name : `${files.length} dosya`;
    nameEl.classList.add("has-file");
    nameEl.title = Array.from(files).map((f) => f.name).join(", ");
  }

  function clearFilePickLabel(input) {
    const el = typeof input === "string" ? $(input) : input;
    const wrap = el?.closest?.(".file-pick");
    const nameEl = wrap?.querySelector(".file-pick-name");
    if (!nameEl) return;
    const emptyKey = nameEl.getAttribute("data-i18n-empty");
    nameEl.textContent = emptyKey ? tt(emptyKey) : tt("pick.none");
    nameEl.classList.remove("has-file");
    nameEl.removeAttribute("title");
    if (el && "value" in el) el.value = "";
  }

  const FILE_PICK_GRID_INPUT = {
    "first-frame-thumb": "first-frame-file",
    "last-frame-thumb": "last-frame-file",
    "v2v-video-thumbs": "v2v-video-files",
    "v2v-image-thumbs": "v2v-image-files",
    "v2v-background-thumbs": "v2v-background-file",
  };

  function onFilePickListEmpty(gridId, list) {
    if (list.length) return;
    const inputId = FILE_PICK_GRID_INPUT[gridId];
    if (inputId) clearFilePickLabel($(inputId));
  }

  function setProgress(pct, label, show) {
    const wrap = $("progress-wrap");
    const fill = $("progress-fill");
    const pctEl = $("progress-pct");
    const lab = $("progress-label");
    if (!wrap || !fill || !pctEl || !lab) return;
    const n = Math.max(0, Math.min(100, Number(pct) || 0));
    if (show === false) {
      wrap.classList.add("hidden");
      lab.textContent = "";
      fill.style.width = "0%";
      pctEl.textContent = "0%";
      return;
    }
    wrap.classList.remove("hidden");
    fill.style.width = `${n}%`;
    pctEl.textContent = `${Math.round(n)}%`;
    lab.textContent = label || "";
  }

  // Both workspaces display the same production state and invoke the same
  // controls. Mirror presentation only; keep one owner for queue actions.
  const musicProgress = document.getElementById('music-video-progress');
  const sceneProduction = document.getElementById('prod-info');
  if (musicProgress && sceneProduction) {
    const mirror = document.createElement('div');
    mirror.id = 'music-video-production-info';
    mirror.className = sceneProduction.className;
    musicProgress.hidden = true;
    musicProgress.after(mirror);
    let mirrorPending = false;
    const syncProduction = () => {
      mirrorPending = false;
      const content = sceneProduction.cloneNode(true);
      for (const element of content.querySelectorAll('[id]')) {
        const sourceId = element.id;
        element.id = 'music-production-' + sourceId;
        if (element.tagName === 'BUTTON') element.dataset.productionSource = sourceId;
      }
      mirror.replaceChildren(...content.childNodes);
    };
    mirror.addEventListener('click', event => {
      const button = event.target.closest('button[data-production-source]');
      if (!button || button.disabled) return;
      const original = document.getElementById(button.dataset.productionSource);
      if (original && !original.disabled && !original.classList.contains('hidden')) original.click();
    });
    new MutationObserver(() => {
      if (!mirrorPending) { mirrorPending = true; queueMicrotask(syncProduction); }
    }).observe(sceneProduction, { subtree: true, childList: true, characterData: true, attributes: true });
    syncProduction();
  }

  function hideProgressNow() {
    if (state.progressHideTimer) {
      clearTimeout(state.progressHideTimer);
      state.progressHideTimer = null;
    }
    state.lastRunningId = null;
    setProgress(0, "", false);
  }

  function scheduleHideProgress(ms = 1800) {
    if (state.progressHideTimer) {
      clearTimeout(state.progressHideTimer);
      state.progressHideTimer = null;
    }
    state.progressHideTimer = setTimeout(() => {
      state.progressHideTimer = null;
      setProgress(0, "", false);
    }, ms);
  }

  function syncDirectorDockHeight() {
    const dock = document.getElementById("director-dock");
    if (!dock) return;
    const root = document.documentElement;
    root.style.removeProperty("--director-h");
    // Dock is in document flow — workspace no longer needs a fake bottom pad
    root.style.setProperty("--director-pad", "0px");
  }

  function setDirectorOpen(open) {
    setDirectorModal(!!open);
  }

  function setDirectorLlmOpen(open) {
    setDirectorModal(!!open);
  }

  function directorTarget() {
    return state.studioWorkspace || "scene";
  }

  function directorTargetContext() {
    const workspace = directorTarget();
    if (workspace === "music") return window.H3MusicProduction?.directorContext?.() || { workspace };
    return {
      workspace, mode: workspace === "motion" ? "v2v" : state.produceMode,
      motion_source: workspace === "motion" ? window.h3MotionSource?.() : undefined,
      motion_kind: workspace === "motion" ? state.v2vKind : undefined,
      clip_duration: state.duration || 5, quality: state.quality, aspect: state.aspect,
      visual_style: state.projectStyle,
      current_prompt: $("prompt")?.value || "",
      ...(workspace === "game" ? window.H3GameDirector?.context?.() : {}),
    };
  }

  function syncDirectorTarget() {
    const workspace = directorTarget();
    const tr = document.documentElement.lang === "tr";
    const names = tr
      ? { scene: "Sahne", director: "Direktör", motion: "Motion", music: "Müzik Klibi", game: "Oyun / Sprites", influencer: "AI Influencer" }
      : { scene: "Scene", director: "Director", motion: "Motion", music: "Music Video", game: "Game / Sprites", influencer: "AI Influencer" };
    $("director-dock").dataset.workspace = workspace;
    $("director-target").textContent = (tr ? "Çalışılan bölüm · " : "Working in · ") + names[workspace];
    const label = document.querySelector('[data-director-text="llmSettings"]');
    if (label) label.textContent = tr ? "Yönetmen LLM" : "Director LLM";
    $("director-msg").placeholder = tr ? names[workspace] + " için ne yapmak istiyorsun?" : "What would you like to create in " + names[workspace] + "?";
    syncProjectChips();
  }

  function setDirectorSettingsOpen(open) {
    $("director-llm-toggle").setAttribute("aria-expanded", String(open));
    $("director-llm-body").inert = !open;
    $("director-llm-body").classList.toggle("open", open);
  }
  $("director-llm-toggle")?.addEventListener("click", () => {
    setDirectorSettingsOpen($("director-llm-toggle").getAttribute("aria-expanded") !== "true");
  });
  document.addEventListener("h3-workspace", syncDirectorTarget);
  document.addEventListener("h3-lang", syncDirectorTarget);

  function setDirectorModal(open) {
    const dock = $("director-dock");
    const backdrop = $("director-backdrop");
    if (!dock) return;
    const on = !!open;
    if (on) syncDirectorTarget();
    dock.classList.toggle("modal-open", on);
    dock.setAttribute("aria-hidden", on ? "false" : "true");
    backdrop?.classList.toggle("hidden", !on);
    document.body.classList.toggle("director-modal-open", on);
    $("btn-director-llm-tab")?.setAttribute("aria-expanded", on ? "true" : "false");
    if (!on) {
      dock.style.removeProperty("left");
      dock.style.removeProperty("right");
      dock.style.removeProperty("top");
      dock.style.removeProperty("bottom");
      dock.style.removeProperty("height");
      dock.style.removeProperty("width");
    }
    syncDirectorDockHeight();
    const log = $("director-log");
    if (log) log.scrollTop = log.scrollHeight;
    if (on) $("director-msg")?.focus();
  }

  $("btn-dir-collapse")?.addEventListener("click", () => setDirectorModal(false));
  $("director-backdrop")?.addEventListener("click", () => setDirectorModal(false));
  window.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if ($("director-dock")?.classList.contains("modal-open")) {
      e.preventDefault();
      setDirectorModal(false);
    }
  });

  (() => {
    const dock = $("director-dock");
    if (!dock) return;
    dock.style.height = "";
    dock.style.removeProperty("--director-h");
  })();

  function setDuration(sec) {
    const n = Number(sec);
    if (![2, 3, 4, 5, 6, 8, 10, 15].includes(n)) return;
    state.duration = n;
    document
      .querySelectorAll("#dur-chips .chip, #dur-chips-cont .chip, #dur-chips-story .chip")
      .forEach((b) => {
        b.classList.toggle("on", Number(b.dataset.dur) === n);
      });
    if (typeof keepLoraApplied === "function") keepLoraApplied();
    if (typeof syncProjectChips === "function") syncProjectChips();
    if (typeof syncV2vDuration === "function") syncV2vDuration();
  }

  // Official H3 sizes (ResolutionSelector, multiple of 32). Six practical MP tiers.
  // Legacy UI keys 720/1080 alias to 736/1088.
  const H3_QUALITY_ALIASES = { 720: "736", 1080: "1088", "720": "736", "1080": "1088" };
  const H3_QUALITY_KEYS = ["352", "480", "608", "736", "768", "1088"];
  const H3_QUALITY_SIZES = {
    "16:9": {
      352: [608, 352],
      480: [864, 480],
      608: [1056, 608],
      736: [1280, 736],
      768: [1344, 768],
      1088: [1920, 1088],
    },
    "9:16": {
      352: [352, 608],
      480: [480, 864],
      608: [608, 1056],
      736: [736, 1280],
      768: [768, 1344],
      1088: [1088, 1920],
    },
    "1:1": {
      352: [448, 448],
      480: [640, 640],
      608: [800, 800],
      736: [960, 960],
      768: [1024, 1024],
      1088: [1440, 1440],
    },
    "21:9": {
      352: [704, 288],
      480: [992, 416],
      608: [1216, 512],
      736: [1472, 640],
      768: [1536, 672],
      1088: [2208, 960],
    },
    "4:3": {
      352: [544, 384],
      480: [736, 576],
      608: [928, 672],
      736: [1120, 832],
      768: [1184, 864],
      1088: [1664, 1248],
    },
  };

  function normalizeQuality(quality) {
    let q = String(quality == null ? "736" : quality);
    q = H3_QUALITY_ALIASES[q] || q;
    return H3_QUALITY_KEYS.includes(q) ? q : "736";
  }

  function resolveSize(aspect, quality) {
    const q = normalizeQuality(quality);
    const preset = H3_QUALITY_SIZES[aspect] && H3_QUALITY_SIZES[aspect][q];
    if (preset) return preset;
    const base = ASPECT_BASE[aspect] || ASPECT_BASE["16:9"];
    const shortTarget = { 352: 352, 480: 480, 608: 608, 736: 736, 768: 768, 1088: 1088 }[q] || 736;
    const short = Math.min(base[0], base[1]) || 1;
    const scale = shortTarget / short;
    const snap32 = (v) => Math.max(32, Math.round(v / 32) * 32);
    return [snap32(base[0] * scale), snap32(base[1] * scale)];
  }

  function qualityChipLabel(quality, aspect) {
    const [w, h] = resolveSize(aspect, quality);
    const short = Math.min(w, h);
    return `${short}p`;
  }

  function setAspect(a) {
    const allowed = ["16:9", "9:16", "1:1", "21:9", "4:3"];
    const v = allowed.includes(a) ? a : "16:9";
    state.aspect = v;
    document.querySelectorAll("#aspect-chips .chip").forEach((b) => {
      b.classList.toggle("on", b.dataset.aspect === v);
    });
    setQuality(state.quality);
  }

  function aspectFromClip(job) {
    const allowed = ["16:9", "9:16", "1:1", "21:9", "4:3"];
    const saved = String(job?.aspect || "").trim();
    if (allowed.includes(saved)) return saved;

    const width = Number(job?.width);
    const height = Number(job?.height);
    if (!(width > 0 && height > 0)) return "";

    const ratio = width / height;
    return allowed.reduce((closest, candidate) => {
      const [w, h] = candidate.split(":").map(Number);
      return Math.abs(ratio - w / h) < Math.abs(ratio - closest[0] / closest[1])
        ? [w, h, candidate]
        : closest;
    }, [16, 9, "16:9"])[2];
  }

  function syncContinueAspect(job) {
    const aspect = aspectFromClip(job);
    if (aspect) setAspect(aspect);
  }

  function setQuality(q) {
    const v = normalizeQuality(q);
    state.quality = v;
    const aspect = state.aspect || "16:9";
    document.querySelectorAll("#quality-chips .chip, #quality-chips-cont .chip").forEach((b) => {
      const key = normalizeQuality(b.dataset.q);
      b.classList.toggle("on", key === v);
      b.textContent = qualityChipLabel(b.dataset.q, aspect);
    });
    const [w, h] = resolveSize(aspect, v);
    const hintTxt = `${w}×${h} · H3 (×32)`;
    const hint = $("quality-hint");
    if (hint) hint.textContent = hintTxt;
    const hintCont = $("quality-hint-cont");
    if (hintCont) hintCont.textContent = hintTxt;
    if (typeof keepLoraApplied === "function") keepLoraApplied();
  }

  // Motion stays in 5 s parts. A single 15 s pass shuts Comfy down on this GPU.
  function syncV2vDuration() {
    syncMotionRefPreview();
    const v2v = state.produceMode === "v2v" && window.h3MotionSource?.() !== "sketch";
    const chips = $("dur-chips");
    (chips?.closest(".scene-select-field") || chips)?.classList.toggle("hidden", v2v);
    const note = $("v2v-duration-note");
    if (!note) return;
    note.classList.toggle("hidden", !v2v);
    if (!v2v) return;
    const sec = Number(state.v2vVideos[0]?.seconds) || 0;
    if (!sec) {
      note.textContent = tt("v2v.durationSeam");
      return;
    }
    const frames = Math.round(Math.min(sec, 60) * 24);
    let parts = Math.ceil(frames / 120);
    if (parts > 1 && frames - (parts - 1) * 120 < 24) parts -= 1;
    const out = (parts * 124 / 24).toFixed(2);
    note.textContent = tf("v2v.durationSeamFromVideo", { sec: Math.min(sec, 60).toFixed(1), out, n: String(parts) });
  }
  document.addEventListener("h3-motion-source", () => syncV2vDuration());

  function refreshModeHints() {
    syncV2vDuration();
    const m = state.produceMode || "t2v";
    const hintNew = $("mode-hint-new");
    if (hintNew) {
      const key =
        m === "ref"
          ? "hint.ref"
          : m === "face"
            ? "hint.face"
            : m === "v2v"
              ? "hint.v2v"
              : "hint.t2v";
      hintNew.textContent = tt(key);
    }
    const hint = $("gen-hint");
    if (!hint) return;
    let text = tt("hint.mode." + (m === "storyboard" ? "cinema" : m));
    if (!text || text.indexOf("hint.mode.") === 0) text = tt("hint.mode.t2v");
    if (state.projectPurpose === "music_video" || state.projectSilent) {
      text += tt("hint.silent");
    } else if (state.projectPurpose) {
      text += ` · ${purposeLabel(state.projectPurpose)}${tt("hint.av")}`;
    }
    hint.textContent = text;
  }

  function setProduceMode(mode) {
    const allowed = ["t2v", "continue", "ref", "face", "v2v", "cinema", "storyboard"];
    const m = allowed.includes(mode) ? (mode === "storyboard" ? "cinema" : mode) : "t2v";
    state.produceMode = m;
    document.querySelectorAll("#mode-chips .chip").forEach((b) => {
      b.classList.toggle("on", b.dataset.mode === m);
    });
    const showSettings = m === "t2v" || m === "ref" || m === "face" || m === "v2v";
    $("panel-mode-new")?.classList.toggle("hidden", !showSettings);
    $("fl2va-frames")?.classList.toggle("hidden", m !== "t2v" || state.newVideoInput !== "i2v");
    $("panel-mode-continue")?.classList.toggle("hidden", m !== "continue");
    $("panel-mode-ref")?.classList.toggle("hidden", m !== "ref");
    $("panel-mode-face")?.classList.toggle("hidden", m !== "face");
    $("panel-mode-v2v")?.classList.toggle("hidden", m !== "v2v");
    $("panel-mode-cinema")?.classList.toggle("hidden", m !== "cinema");
    $("panel-mode-storyboard")?.classList.toggle("hidden", true);
    refreshModeHints();
    if (m === "continue") {
      void fillContinueSource();
    } else {
      state.continueFrom = null;
      state.continueSourceManual = false;
      $("continue-box")?.classList.add("hidden");
    }
    if (m === "cinema") void openCinemaStudio();
    if (typeof keepLoraApplied === "function") keepLoraApplied();
  }

  function setNewVideoInput(mode) {
    const input = mode === "i2v" ? "i2v" : "t2v";
    state.newVideoInput = input;
    document.querySelectorAll("#new-video-input-chips .chip").forEach((btn) => {
      btn.classList.toggle("on", btn.dataset.newinput === input);
    });
    $("fl2va-frames")?.classList.toggle(
      "hidden",
      state.produceMode !== "t2v" || input !== "i2v"
    );
  }

  function renderRefThumbs(kind) {
    const isFace = kind === "face";
    const isContinue = kind === "continue";
    const list = isContinue ? state.continueImages : isFace ? state.faceImages : state.refImages;
    const grid = $(isContinue ? "continue-ref-thumbs" : isFace ? "face-thumbs" : "ref-thumbs");
    if (!grid) return;
    grid.innerHTML = "";
    list.forEach((item, i) => {
      const card = document.createElement("div");
      card.className = "ref-thumb";
      card.innerHTML = `<span class="ref-ord">&lt;Picture ${i + 1}&gt;</span><img src="${item.url}" alt="ref ${i + 1}" /><button type="button" title="${tt("pick.remove")}">×</button>`;
      card.querySelector("img").onclick = () => openCinemaStill(item.url, item.name || `Picture ${i + 1}`);
      card.querySelector("button").onclick = async () => {
        if (!(await deleteUploadedMedia(item))) return;
        list.splice(i, 1);
        renderRefThumbs(kind);
        if (!list.length) {
          clearFilePickLabel($(isContinue ? "continue-ref-files" : isFace ? "face-files" : "ref-files"));
        }
      };
      grid.appendChild(card);
    });
  }

  async function uploadRefFiles(fileList, kind) {
    const isFace = kind === "face";
    const target = kind === "continue" ? state.continueImages : isFace ? state.faceImages : state.refImages;
    const max = isFace ? 3 : 9;
    const files = Array.from(fileList || []);
    if (!files.length) return;
    for (const file of files) {
      if (target.length >= max) {
        tToast(isFace ? "toast.faceMax3" : "toast.refMax9");
        break;
      }
      const fd = new FormData();
      fd.append("file", file);
      tToast("toast.uploading", { name: file.name });
      try {
        const r = await fetch("/api/refs/upload", { method: "POST", body: fd });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(errDetail(data));
        target.push({ name: data.name, filename: data.filename, url: data.url || `#` });
        renderRefThumbs(kind);
      } catch (e) {
        toast(String(e.message || e));
      }
    }
    renderRefThumbs(kind);
    tToast(isFace ? "toast.faceReady" : "toast.refReady", { n: String(target.length) });
  }

  let imageStudioQueuePoll = null;

  async function refreshImageStudioQueue() {
    try {
      const r = await fetch("/api/image-studio/status");
      const data = await r.json().catch(() => ({}));
      if (!r.ok || !data.available) return;
      const label = tf("imageStudio.queue", {
        running: String(data.running || 0),
        queued: String(data.queued || 0),
      });
      ["image-studio-ref-status", "first-frame-generate-status"].forEach((id) => {
        const el = $(id);
        if (el) el.textContent = label;
      });
    } catch (_) {
      // The generation request below gives the actionable error if unavailable.
    }
  }

  function startImageStudioQueuePoll() {
    void refreshImageStudioQueue();
    if (!imageStudioQueuePoll) imageStudioQueuePoll = setInterval(() => void refreshImageStudioQueue(), 2500);
  }

  function stopImageStudioQueuePoll() {
    if (imageStudioQueuePoll) clearInterval(imageStudioQueuePoll);
    imageStudioQueuePoll = null;
  }

  async function generateImageStudioReference() {
    const button = $("btn-image-studio-ref");
    const status = $("image-studio-ref-status");
    const prompt = $("prompt")?.value.trim() || "";
    if (!prompt) {
      toast(tt("prompt.ph"));
      return;
    }
    if (state.refImages.length >= 9) {
      tToast("imageStudio.limit");
      return;
    }
    if (button) button.disabled = true;
    if (status) status.textContent = tt("imageStudio.working");
    startImageStudioQueuePoll();
    try {
      const r = await fetch("/api/image-studio/reference", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt,
          aspect: state.aspect || "16:9",
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      state.refImages.push({ name: data.name, filename: data.filename, url: data.url || "#" });
      renderRefThumbs("ref");
      tToast("imageStudio.imported");
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      stopImageStudioQueuePoll();
      if (button) button.disabled = false;
      if (status) status.textContent = tt("imageStudio.hint");
    }
  }

  async function deleteUploadedMedia(item) {
    const filename = item?.filename || item?.name;
    if (!filename) return true;
    const path = item.kind === "video"
      ? `/api/ref-videos/${encodeURIComponent(filename)}`
      : `/api/refs/${encodeURIComponent(filename)}`;
    try {
      const r = await fetch(path, { method: "DELETE" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok && r.status !== 404) throw new Error(errDetail(data));
      return true;
    } catch (e) {
      toast(String(e.message || e));
      return false;
    }
  }

  function renderNamedThumbs(list, gridId, labelFn, onListChange) {
    const grid = $(gridId);
    if (!grid) return;
    grid.innerHTML = "";
    list.forEach((item, i) => {
      const card = document.createElement("div");
      card.className = "ref-thumb";
      const label = labelFn ? labelFn(i, item) : `#${i + 1}`;
      const media = item.kind === "video"
        ? `<video src="${item.url}" muted preload="metadata"></video>`
        : `<img src="${item.url}" alt="${label}" />`;
      card.innerHTML = `<span class="ref-ord">${label}</span>${media}<button type="button" title="${tt("pick.remove")}">×</button>`;
      const image = card.querySelector("img");
      if (image) image.onclick = () => openCinemaStill(item.url, item.name || label);
      const video = card.querySelector("video");
      if (video) {
        video.loop = true;
        video.title = tt("pick.playPause");
        video.onclick = () => { if (video.paused) void video.play().catch(() => {}); else video.pause(); };
      }
      card.querySelector("button").onclick = async () => {
        if (!(await deleteUploadedMedia(item))) return;
        list.splice(i, 1);
        if (typeof onListChange === "function") onListChange(list);
        renderNamedThumbs(list, gridId, labelFn, onListChange);
        if (gridId === "v2v-image-thumbs") refreshMotionCharacterMap();
      };
      grid.appendChild(card);
    });
  }

  function videoFileDuration(file) {
    return new Promise((resolve) => {
      const probe = document.createElement("video");
      const url = URL.createObjectURL(file);
      const done = (value) => {
        URL.revokeObjectURL(url);
        probe.removeAttribute("src");
        resolve(value);
      };
      probe.preload = "metadata";
      probe.onloadedmetadata = () => done(Number.isFinite(probe.duration) ? probe.duration : null);
      probe.onerror = () => done(null);
      probe.src = url;
    });
  }

  /** Spinner over a file picker while a slow upload/trim runs; returns the cleanup. */
  function showPickBusy(pick, text) {
    if (!pick) return () => {};
    const overlay = document.createElement("span");
    overlay.className = "file-pick-busy";
    overlay.setAttribute("role", "status");
    const label = document.createElement("span");
    overlay.append(label);
    const t0 = Date.now();
    const tick = () => {
      label.textContent = `${text} · ${Math.round((Date.now() - t0) / 1000)} ${tt("sec")}`;
    };
    tick();
    const timer = setInterval(tick, 1000);
    pick.classList.add("is-uploading");
    pick.setAttribute("aria-busy", "true");
    pick.append(overlay);
    return () => {
      clearInterval(timer);
      overlay.remove();
      pick.classList.remove("is-uploading");
      pick.removeAttribute("aria-busy");
    };
  }

  async function uploadVideoFiles(fileList, targetList, gridId, limits = null) {
    const files = Array.from(fileList || []);
    for (const file of files) {
      if (targetList.length >= (limits?.maxCount || 3)) {
        tToast(limits?.maxCount === 1 ? "toast.v2vOneVideo" : "toast.videoMax3");
        break;
      }
      const rejectDuration = (sec) => {
        tToast("toast.v2vVideoDuration", { name: file.name, sec: sec.toFixed(1) });
      };
      // Longer sources stay allowed: the trim dialog can pick a shorter excerpt.
      const sourceSec = limits ? await videoFileDuration(file) : null;
      if (sourceSec != null && sourceSec < limits.minSec) {
        rejectDuration(sourceSec);
        continue;
      }
      const range = await window.selectReferenceRange(file, "video", limits || {});
      if (range === null) continue;
      const usedSec = range.start != null ? range.end - range.start : sourceSec;
      if (limits && usedSec != null && (usedSec < limits.minSec || usedSec > limits.maxSec)) {
        rejectDuration(usedSec);
        continue;
      }
      const fd = new FormData();
      fd.append("file", file);
      if (range.start != null) { fd.append("start", String(range.start)); fd.append("end", String(range.end)); }
      tToast("toast.videoUploading", { name: file.name });
      const grid = $(gridId);
      const pick = grid?.previousElementSibling?.classList.contains("file-pick") ? grid.previousElementSibling : null;
      const done = showPickBusy(pick, tt(range.start != null ? "v2v.trimUploading" : "v2v.uploading"));
      try {
        const r = await fetch("/api/refs/upload-video", { method: "POST", body: fd });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(errDetail(data));
        targetList.push({
          name: data.name,
          filename: data.filename,
          url: data.url || "#",
          kind: "video",
          seconds: usedSec,
          width: Number(data.width) || null,
          height: Number(data.height) || null,
        });
        if (gridId === "v2v-video-thumbs") {
          const aspect = aspectFromClip({ width: data.width, height: data.height });
          if (aspect) setAspect(aspect);
        }
      } catch (e) {
        toast(String(e.message || e));
      } finally {
        done();
      }
    }
    const onListChange = (list) => {
      onFilePickListEmpty(gridId, list);
      syncV2vDuration();
      if (gridId === "v2v-video-thumbs") { void scanFaceLock(); void scanCharacterLock(); }
    };
    renderNamedThumbs(targetList, gridId, (i) => `Video ${i + 1}`, onListChange);
    syncV2vDuration();
    if (gridId === "v2v-video-thumbs") { void scanFaceLock(); void scanCharacterLock(); }
    tToast("toast.videosReady", { n: String(targetList.length) });
  }

  /** A recorded MotionBricks take replaces the single Motion Transfer reference video. */
  window.h3SetMotionReference = (data) => {
    state.v2vVideos.splice(0, state.v2vVideos.length, {
      name: data.name,
      filename: data.filename,
      url: data.url || "#",
      kind: "video",
      seconds: Number(data.seconds) || null,
    });
    const onListChange = (list) => {
      onFilePickListEmpty("v2v-video-thumbs", list);
      syncV2vDuration();
      void scanFaceLock(); void scanCharacterLock();
    };
    renderNamedThumbs(state.v2vVideos, "v2v-video-thumbs", () => "Robot", onListChange);
    syncV2vDuration();
    void scanFaceLock(); void scanCharacterLock();
    toast(tf("motion.takeReady", { sec: (Number(data.seconds) || 0).toFixed(1) }));
  };

  // Motion player view. Workspace layers are only faded out, never removed, so the robot
  // iframe, the drawing canvas and a running robot take survive a trip to Result.
  // The Game tab shares the same Workspace / Result switch for its sprite preview.
  const MOTION_VIEWS = ["workspace", "result"];
  const VIEW_LANES = ["motion", "game"];
  state.motionView = "workspace";
  state.motionResultUnseen = false;
  state.gameResultUnseen = false;
  window.h3MotionView = () => state.motionView;

  function inMotionWorkspace() {
    return VIEW_LANES.some((lane) => document.body.classList.contains(`ws-${lane}`));
  }

  function viewLane() {
    return document.body.classList.contains("ws-game") ? "game" : "motion";
  }

  function unseenKey(lane) {
    return lane === "game" ? "gameResultUnseen" : "motionResultUnseen";
  }

  function setMotionView(view, { focus = false } = {}) {
    const next = MOTION_VIEWS.includes(view) ? view : "workspace";
    const changed = next !== state.motionView;
    state.motionView = next;
    document.body.classList.toggle("mv-result", next === "result");
    const host = $("motion-view");
    if (host) host.dataset.view = next;
    document.querySelectorAll("#motion-view [data-motion-view]").forEach((tab) => {
      const on = tab.dataset.motionView === next;
      tab.classList.toggle("on", on);
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.tabIndex = on ? 0 : -1;
      if (on && focus) tab.focus();
    });
    if (next === "result" && inMotionWorkspace()) state[unseenKey(viewLane())] = false;
    if (next !== "result") $("player")?.pause();
    syncMotionRefPreview();
    syncMotionResultBadge();
    if (changed) document.dispatchEvent(new CustomEvent("h3-motion-view", { detail: next }));
  }

  // Only explicit picks (job Play, gallery card) reveal Result; finished jobs never switch views.
  function showMotionResult() {
    if (inMotionWorkspace()) setMotionView("result");
  }

  function syncMotionRefPreview() {
    const stage = $("mv-ref-stage");
    const video = $("mv-ref-video");
    if (!stage || !video) return;
    const present = document.body.classList.contains("ws-motion") && window.h3MotionSource?.() === "video";
    stage.classList.toggle("hidden", !present);
    const ref = state.v2vVideos[0];
    const url = ref?.url && ref.url !== "#" ? ref.url : "";
    if (video.dataset.src !== url) {
      video.dataset.src = url;
      if (url) {
        video.src = url;
      } else {
        video.removeAttribute("src");
        video.load();
      }
    }
    stage.classList.toggle("has-ref", !!url);
    const tag = $("mv-ref-tag");
    const sec = Number(ref?.seconds) || 0;
    if (tag) tag.textContent = url && sec ? tf("motion.refTag", { sec: sec.toFixed(1) }) : "";
    if (present && url && state.motionView === "workspace") video.play()?.catch?.(() => {});
    else video.pause();
  }

  /** Busy / queued state of the Motion (or Game) lane; a running job wins over queued ones. */
  function motionResultStatus(jobs, lane = viewLane()) {
    const active = (jobs || []).filter((j) => jobLane(j) === lane && (j.status === "running" || j.status === "queued"));
    const running = active.find((j) => j.status === "running");
    if (running) return { state: "busy", pct: Math.max(0, Math.min(100, Math.round(Number(running.progress) || 0))) };
    return { state: active.length ? "queued" : "idle", pct: 0 };
  }

  /** A Motion video that finished while Result was not on screen leaves a Ready mark. */
  function noteMotionResults(prevStatus) {
    for (const lane of VIEW_LANES) {
      const fresh = (state.jobs || []).some((j) => {
        if (jobLane(j) !== lane || j.status !== "done" || !j.output?.url) return false;
        const was = prevStatus[j.id];
        const joined = !was && j.mode === "motion_long" && j.motion_long_id === state.pendingMotionLongId;
        return (was && was !== "done") || joined;
      });
      if (!fresh || (inMotionWorkspace() && viewLane() === lane && state.motionView === "result")) continue;
      state[unseenKey(lane)] = true;
      const live = $("motion-view-live");
      if (live && viewLane() === lane) live.textContent = tt("motion.resultReadyTitle");
    }
  }

  function syncMotionResultBadge() {
    const tab = $("motion-view-result");
    const badge = $("motion-view-badge");
    if (!tab || !badge) return;
    const status = motionResultStatus(state.jobs);
    const kind = state[unseenKey(viewLane())] ? "ready" : status.state;
    tab.dataset.state = kind;
    badge.textContent =
      kind === "ready" ? tt("motion.resultReady") : kind === "busy" ? `${status.pct}%` : kind === "queued" ? tt("motion.resultQueued") : "";
    tab.title =
      kind === "ready" ? tt("motion.resultReadyTitle")
        : kind === "busy" ? tf("motion.resultBusyTitle", { pct: String(status.pct) })
        : kind === "queued" ? tt("motion.resultQueuedTitle")
        : tt("motion.viewResultTitle");
    const body = $("mv-result-empty-body");
    if (body) {
      body.textContent =
        status.state === "busy" ? tf("motion.resultEmptyBusy", { pct: String(status.pct) })
          : status.state === "queued" ? tt("motion.resultEmptyQueued")
          : tt(viewLane() === "game" ? "game.resultEmptyBody" : "motion.resultEmptyBody");
    }
  }

  function bindMotionView() {
    const host = $("motion-view");
    if (!host) return;
    host.addEventListener("click", (event) => {
      const tab = event.target.closest("[data-motion-view]");
      if (tab) setMotionView(tab.dataset.motionView);
    });
    host.addEventListener("keydown", (event) => {
      const step = { ArrowLeft: -1, ArrowRight: 1, Home: "first", End: "last" }[event.key];
      if (step === undefined) return;
      event.preventDefault();
      const i = MOTION_VIEWS.indexOf(state.motionView);
      const next = step === "first" ? MOTION_VIEWS[0]
        : step === "last" ? MOTION_VIEWS[MOTION_VIEWS.length - 1]
        : MOTION_VIEWS[(i + step + MOTION_VIEWS.length) % MOTION_VIEWS.length];
      setMotionView(next, { focus: true });
    });
    document.addEventListener("h3-workspace", () => {
      if (inMotionWorkspace() && state.motionView === "result") state[unseenKey(viewLane())] = false;
      syncMotionRefPreview();
      syncMotionResultBadge();
    });
    document.addEventListener("h3-lang", () => {
      syncMotionRefPreview();
      syncMotionResultBadge();
    });
    setMotionView("workspace");
  }
  bindMotionView();

  async function uploadImageToList(fileList, targetList, gridId, max, labelFn) {
    const files = Array.from(fileList || []);
    for (const file of files) {
      if (targetList.length >= max) {
        tToast("toast.imageMax", { n: String(max) });
        break;
      }
      const fd = new FormData();
      fd.append("file", file);
      toast(tf("toast.uploading", { name: file.name }));
      try {
        const r = await fetch("/api/refs/upload", { method: "POST", body: fd });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(errDetail(data));
        targetList.push({ name: data.name, filename: data.filename, url: data.url || "#" });
        renderNamedThumbs(targetList, gridId, labelFn, (list) => onFilePickListEmpty(gridId, list));
      } catch (e) {
        toast(String(e.message || e));
      }
    }
    renderNamedThumbs(targetList, gridId, labelFn, (list) => onFilePickListEmpty(gridId, list));
  }

  function setFrameSource(which, source) {
    const kind = source === "generate" ? "generate" : "upload";
    document.querySelectorAll(`.ios-segment [data-frame="${which}"]`).forEach((btn) => {
      btn.classList.toggle("on", btn.dataset.frameSource === kind);
    });
    $(`${which}-frame-upload-pane`)?.classList.toggle("hidden", kind !== "upload");
    $(`${which}-frame-generate-pane`)?.classList.toggle("hidden", kind !== "generate");
  }

  function applySingleFrame(data, which) {
    const gridId = which === "first" ? "first-frame-thumb" : "last-frame-thumb";
    const onFrameListChange = (list) => {
      if (list.length) return;
      if (which === "first") state.firstFrameName = null;
      else state.lastFrameName = null;
      onFilePickListEmpty(gridId, list);
    };
    if (which === "first") state.firstFrameName = data.name;
    else state.lastFrameName = data.name;
    renderNamedThumbs(
      [{ name: data.name, filename: data.filename, url: data.url }],
      gridId,
      () => (which === "first" ? "First" : "Last"),
      onFrameListChange
    );
  }

  async function uploadSingleFrame(file, which) {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    tToast("toast.frameUploading", { which });
    try {
      const r = await fetch("/api/refs/upload", { method: "POST", body: fd });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      applySingleFrame(data, which);
      tToast("toast.frameReady", { which });
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  async function generateSingleFrame(which) {
    // A dedicated frame prompt is optional: re-use the scene prompt so that
    // pressing the H3-Image button always has an intuitive result.
    const prompt = ($(`${which}-frame-prompt`)?.value || $("prompt")?.value || "").trim();
    const button = $(`btn-${which}-frame-generate`);
    const status = $(`${which}-frame-generate-status`);
    if (!prompt) {
      toast(tt("frame.promptPh"));
      return;
    }
    if (button) {
      button.disabled = true;
      button.textContent = tt("imageStudio.working");
    }
    if (status) status.textContent = tt("imageStudio.working");
    startImageStudioQueuePoll();
    try {
      const r = await fetch("/api/image-studio/reference", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt, aspect: state.aspect || "16:9" }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      applySingleFrame(data, which);
      tToast("frame.generated");
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      stopImageStudioQueuePoll();
      if (button) {
        button.disabled = false;
        button.textContent = tt("frame.generateWithStudio");
      }
      if (status) status.textContent = "";
    }
  }

  let cinemaLoadGen = 0;

  async function loadCinema() {
    const loadGen = ++cinemaLoadGen;
    try {
      const data = await fetch("/api/cinema").then((r) => r.json());
      if (loadGen !== cinemaLoadGen) return;
      const base = emptyCinema();
      state.cinema = {
        ...base,
        film_id: data.film_id || "",
        updated_at: data.updated_at || 0,
        title: data.title || "",
        script: data.script || "",
        role_script: data.role_script || "",
        shots: Array.isArray(data.shots) ? data.shots : [],
        chapters: Array.isArray(data.chapters) ? data.chapters : [],
        setup: { ...base.setup, ...(data.setup || {}) },
        audio: { ...base.audio, ...(data.audio || {}) },
        duration: data.duration || 5,
        continuum_grouping: data.continuum_grouping === 'chapter' ? 'chapter' : 'cuts',
        quality: normalizeQuality(data.quality || "736"),
        steps: data.steps || 20,
        seed: data.seed != null ? data.seed : -1,
        seed_lock: !!data.seed_lock,
        lora_selection: Array.isArray(data.lora_selection) ? data.lora_selection : [],
        lora_weights: data.lora_weights || {},
        image_provider: normalizeCinemaImageProvider(data.image_provider),
        characters: Array.isArray(data.characters) ? data.characters : [],
        locations: Array.isArray(data.locations) ? data.locations : [],
        creatures: Array.isArray(data.creatures) ? data.creatures : [],
        vehicles: Array.isArray(data.vehicles) ? data.vehicles : [],
        studio_mode: data.studio_mode || "",
        film_rules: { ...(base.film_rules || {}), ...(data.film_rules || {}) },
        audience_reveals: Array.isArray(data.audience_reveals) ? data.audience_reveals : [],
        identities: Array.isArray(data.identities) ? data.identities : [],
        take_count: data.take_count || 1,
        take_mode: data.take_mode || "seed",
        take_vary_seed: !!data.take_vary_seed,
        reference_mode: data.reference_mode || "separate",
        pilot: data.pilot || { seconds: 0, status: "idle" },
        director_refs_enabled: !!data.director_refs_enabled,
        director_notes: Array.isArray(data.director_notes) ? data.director_notes : [],
        contact_sheets: data.contact_sheets || {},
        edit_history: data.edit_history || {},
        regional_marks: data.regional_marks || {},
      };
      state.cinemaLoaded = true;
      cinemaChapterList();
      if (data.studio_mode === "seamless" || data.studio_mode === "assets") {
        setCinemaStudioMode(data.studio_mode, { persist: true });
      }
    } catch {
      if (loadGen !== cinemaLoadGen) return;
      state.cinema = ensureCinema();
      state.cinemaLoaded = true;
    }
    if (loadGen !== cinemaLoadGen) return;
    renderCinema();
    if(state.loraCatalog?.length) fillLoraSelect();
    void fillCinemaFilms();
    void refreshCinemaPreview();
    syncFilmModeSummary();
    fetch("/api/cinema/film-plan")
      .then((r) => r.json())
      .then((st) => syncFilmStillsWarn(st.missing_stills))
      .catch(() => {});
  }

  function flushCinemaFields() {
    const c = ensureCinema();
    const pull = (rootId, kind) => {
      $(rootId)
        ?.querySelectorAll(".cinema-card")
        .forEach((card) => {
          const item = cinemaItem(kind, card.dataset.id);
          if (!item) return;
          card.querySelectorAll("[data-field]").forEach((el) => {
            const field = el.dataset.field;
            if (!field) return;
            item[field] = el.type === "checkbox" ? el.checked : el.value;
          });
        });
    };
    pull("cinema-chars", "character");
    pull("cinema-locs", "location");
    pull("cinema-creatures", "creature");
    pull("cinema-vehicles", "vehicle");
    $("cinema-shots")
      ?.querySelectorAll(".cinema-shot")
      .forEach((card) => {
        const shot = cinemaShotById(card.dataset.id);
        if (!shot) return;
        const ta = card.querySelector("[data-field='text']");
        if (ta) shot.text = ta.value;
      });
    if ($("cinema-title")) c.title = $("cinema-title").value || c.title || "";
    if ($("cinema-role-script")) c.role_script = $("cinema-role-script").value || "";
    if ($("cinema-duration")) c.duration = Number($("cinema-duration").value) || 5;
    if ($("cinema-steps")) c.steps = Number($("cinema-steps").value) || 20;
    if ($("cinema-seed")) c.seed = Number($("cinema-seed").value);
    if ($("cinema-seed-lock")) c.seed_lock = !!$("cinema-seed-lock").checked;
    return c;
  }

  function cinemaPayload() {
    const c = flushCinemaFields();
    c.title = $("cinema-title")?.value || c.title || "";
    if ($("cinema-duration")) c.duration = Number($("cinema-duration").value) || 5;
    if ($("cinema-steps")) c.steps = Number($("cinema-steps").value) || 20;
    const chapters = cinemaChapterList();
    return {
      title: c.title,
      script: (c.shots || [])
        .map((s) => (s.text || "").trim())
        .filter(Boolean)
        .join("\n\n---\n\n"),
      role_script: $("cinema-role-script")?.value || c.role_script || "",
      shots: c.shots || [],
      chapters,
      setup: c.setup || {},
      audio: c.audio || {},
      duration: c.duration || 5,
      continuum_grouping: c.continuum_grouping || 'cuts',
      quality: normalizeQuality(c.quality || "736"),
      steps: c.steps || 20,
      film_id: c.film_id || "",
      updated_at: c.updated_at || 0,
      base_updated_at: c.updated_at || 0,
      seed: Number.isFinite(Number(c.seed)) ? Number(c.seed) : -1,
      seed_lock: !!c.seed_lock,
      lora_selection: c.lora_selection || [],
      lora_weights: c.lora_weights || {},
      image_provider: normalizeCinemaImageProvider(c.image_provider),
      characters: c.characters || [],
      locations: c.locations || [],
      creatures: c.creatures || [],
      vehicles: c.vehicles || [],
      studio_mode: cinemaStudioMode(),
      film_rules: globalThis.H3FilmRules ? globalThis.H3FilmRules.readRules(c) : (c.film_rules || {}),
      audience_reveals: c.audience_reveals || [],
      identities: c.identities || [],
      take_count: globalThis.H3DirectorPhase2 ? globalThis.H3DirectorPhase2.read(c).take_count : (c.take_count || 1),
      take_mode: globalThis.H3DirectorPhase2 ? globalThis.H3DirectorPhase2.read(c).take_mode : (c.take_mode || "seed"),
      take_vary_seed: globalThis.H3DirectorPhase2 ? globalThis.H3DirectorPhase2.read(c).take_vary_seed : !!c.take_vary_seed,
      reference_mode: globalThis.H3DirectorPhase2 ? globalThis.H3DirectorPhase2.read(c).reference_mode : (c.reference_mode || "separate"),
      pilot: globalThis.H3DirectorPhase2 ? globalThis.H3DirectorPhase2.read(c).pilot : (c.pilot || { seconds: 0, status: "idle" }),
      director_refs_enabled: globalThis.H3DirectorPhase2 ? globalThis.H3DirectorPhase2.read(c).director_refs_enabled : !!c.director_refs_enabled,
      director_notes: c.director_notes || [],
      contact_sheets: c.contact_sheets || {},
      edit_history: c.edit_history || {},
      regional_marks: c.regional_marks || {},
    };
  }

  let cinemaSaveGen = 0;
  let cinemaForceLocalShots = false;
  let cinemaForceLocalChapters = false;
  const cinemaSaveRequests = new Set();
  const cinemaSaveControllers = new Map();
  const cinemaAssetVersions = new Map();

  function nextCinemaAssetVersion(kind, id) {
    const key = `${kind}:${String(id || "")}`;
    const next = (cinemaAssetVersions.get(key) || 0) + 1;
    cinemaAssetVersions.set(key, next);
    return next;
  }

  function abortCinemaSaves() {
    for (const controller of cinemaSaveControllers.values()) {
      try {
        controller.abort();
      } catch {
        /* ignore */
      }
    }
    cinemaSaveControllers.clear();
    cinemaSaveRequests.clear();
  }

  function mergeCinemaStillsFromServer(payload, latest) {
    if (!payload || !latest) return payload;
    ["characters", "locations", "creatures", "vehicles"].forEach((key) => {
      const byId = Object.fromEntries(
        (latest[key] || [])
          .filter((x) => x && x.id)
          .map((x) => [String(x.id), x])
      );
      (payload[key] || []).forEach((item) => {
        if (!item) return;
        const srv = byId[String(item.id || "")];
        if (!srv || !cinemaAssetImages(srv).length) return;
        const localN = cinemaAssetImages(item).length;
        const srvN = cinemaAssetImages(srv).length;
        if (localN && localN >= srvN) return;
        item.images = (srv.images || []).slice();
        item.image = srv.image || item.images[0]?.file || "";
        item.url = srv.url || item.images[0]?.url || "";
      });
    });
    return payload;
  }

  function cinemaSaveStatus(key) {
    const el = $("cinema-save-status");
    if (el) { el.dataset.i18n = key; el.textContent = tt(key); }
  }

  function cinemaConflictDetail(data) {
    const detail = data && data.detail;
    return detail && typeof detail === "object" ? detail : null;
  }

  function noteFilmConflict(detail) {
    const host = $("director-stage") || $("view-cinema");
    if (!host) return;
    let banner = $("director-film-alert");
    if (!banner) {
      banner = document.createElement("div");
      banner.id = "director-film-alert";
      banner.className = "director-film-alert";
      banner.setAttribute("role", "status");
      host.prepend(banner);
    }
    const other = detail && detail.film_id && detail.film_id !== ensureCinema().film_id;
    const filmKey = String((detail && detail.film_id) || "");
    if (!(banner.dataset.kind === "film-conflict" && banner.dataset.filmId === filmKey && !banner.hidden && banner.querySelector("button"))) {
      banner.hidden = false;
      banner.dataset.kind = "film-conflict";
      banner.dataset.filmId = filmKey;
      banner.textContent = "";
      const text = document.createElement("span");
      text.textContent = other
        ? (tt("cinema.filmConflict") || "Bu sekmedeki film artık açık film değil. Kaydedilmemiş düzenleme korundu.")
        : (tt("cinema.revisionConflict") || "Film bu sırada değişti. Kaydedilmemiş düzenleme korundu.");
      banner.appendChild(text);
      if (other) {
        const open = document.createElement("button");
        open.type = "button";
        open.className = "btn-secondary job-open-film";
        open.dataset.filmId = String(detail.film_id || "");
        open.textContent = tt("job.openOwningFilm") || "Ait olduğu filmi aç";
        open.onclick = () => void openOwningFilm(detail.film_id, "", "");
        banner.appendChild(open);
      }
    }
    cinemaSaveStatus("cinema.failedStatus");
  }

  function mergeServerSelections(detail) {
    const cinemaState = ensureCinema();
    const byId = Object.fromEntries((detail.shots || []).map((shot) => [String(shot.id || ""), shot]));
    (cinemaState.shots || []).forEach((shot) => {
      const remote = byId[String(shot.id || "")];
      if (remote && remote.selected_job && !shot.selected_job) shot.selected_job = remote.selected_job;
    });
    if (detail.updated_at) cinemaState.updated_at = detail.updated_at;
  }

  let owningFilmBusy = "";
  async function openOwningFilm(filmId, chapter, shotId) {
    if (!filmId || owningFilmBusy === filmId) return;
    owningFilmBusy = filmId;
    try {
    if (filmId !== ensureCinema().film_id) await cinemaFilmAction("switch", filmId);
    const banner = $("director-film-alert");
    if (banner) banner.hidden = true;
    if (shotId && filmWorkspace && typeof filmWorkspace.select === "function") {
      filmWorkspace.select(shotId);
    } else if (filmWorkspace) {
      filmWorkspace.render();
    }
    if (chapter && filmWorkspace && typeof filmWorkspace.currentChapter === "function") {
      /* chapter follows the selected shot */
    }
    } finally {
      if (owningFilmBusy === filmId) owningFilmBusy = "";
    }
  }

  function otherFilmProduction() {
    const filmId = String(ensureCinema().film_id || "");
    return (state.jobs || []).filter((job) => job && job.film_id && job.film_id !== filmId && (job.cinema_batch || job.lane === "director"));
  }

  function paintOtherFilmNotice() {
    if (!document.body.classList.contains("ws-director")) return;
    const foreign = otherFilmProduction();
    const empty = !(ensureCinema().shots || []).length;
    let banner = $("director-film-alert");
    if (!foreign.length || !empty) {
      if (banner && banner.dataset.kind === "other-film") banner.hidden = true;
      return;
    }
    if (banner && banner.dataset.kind === "film-conflict" && !banner.hidden) return;
    const host = $("director-stage");
    if (!host) return;
    if (!banner) {
      banner = document.createElement("div");
      banner.id = "director-film-alert";
      banner.className = "director-film-alert";
      host.prepend(banner);
    }
    const job = foreign.find((item) => item.status === "running" || item.status === "queued") || foreign[0];
    const filmKey = String(job.film_id || "");
    const shotKey = String(job.shot_id || "");
    if (banner.dataset.kind === "other-film" && banner.dataset.filmId === filmKey && banner.dataset.shotId === shotKey && !banner.hidden && banner.querySelector("button")) {
      return;
    }
    banner.dataset.kind = "other-film";
    banner.dataset.filmId = filmKey;
    banner.dataset.shotId = shotKey;
    banner.hidden = false;
    banner.textContent = "";
    const text = document.createElement("span");
    text.textContent = tt("director.otherFilmBusy") || "Başka bir filmde üretim var.";
    banner.appendChild(text);
    const open = document.createElement("button");
    open.type = "button";
    open.className = "btn-secondary job-open-film";
    open.dataset.filmId = filmKey;
    open.dataset.shotId = shotKey;
    open.textContent = tt("job.openOwningFilm") || "Ait olduğu filmi aç";
    open.onclick = () => void openOwningFilm(job.film_id, "", job.shot_id || "");
    banner.appendChild(open);
  }

  document.addEventListener("pointerdown", (event) => {
    const btn = event.target && event.target.closest && event.target.closest("#director-film-alert .job-open-film");
    if (!btn || !btn.dataset.filmId) return;
    void openOwningFilm(btn.dataset.filmId, "", btn.dataset.shotId || "");
  }, true);

  async function saveCinema(quiet, retried) {
    if (!state.cinemaLoaded && !(state.cinema && (state.cinema.shots || []).length)) {
      return false;
    }
    const gen = ++cinemaSaveGen;
    cinemaSaveStatus("cinema.savingStatus");
    const payload = cinemaPayload();
    try {
      const latest = await fetch("/api/cinema").then((r) => r.json());
      if (latest && latest.film_id && payload.film_id && latest.film_id !== payload.film_id) {
        noteFilmConflict({ film_id: latest.film_id, title: latest.title || "", updated_at: latest.updated_at || 0 });
        return false;
      }
      mergeCinemaStillsFromServer(payload, latest);
      if (latest && latest.updated_at && !payload.base_updated_at) payload.base_updated_at = latest.updated_at;
    } catch {
      /* keep local payload */
    }
    abortCinemaSaves();
    const controller = new AbortController();
    cinemaSaveControllers.set(gen, controller);
    try {
      const request = fetch("/api/cinema", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      cinemaSaveRequests.add(request);
      let r;
      try {
        r = await request;
      } finally {
        cinemaSaveRequests.delete(request);
        if (cinemaSaveControllers.get(gen) === controller) {
          cinemaSaveControllers.delete(gen);
        }
      }
      if (gen !== cinemaSaveGen) return false;
      const data = await r.json().catch(() => payload);
      if (r.status === 409) {
        const detail = cinemaConflictDetail(data) || {};
        if (detail.code === "revision_mismatch" && !retried && detail.film_id === ensureCinema().film_id) {
          mergeServerSelections(detail);
          return saveCinema(quiet, true);
        }
        noteFilmConflict(detail);
        return false;
      }
      if (!r.ok) throw new Error(errDetail(data));
      if (gen !== cinemaSaveGen) return false;
      const base = emptyCinema();
      // Prefer what we just sent for characters/locations so a racing DELETE/PATCH
      // cannot resurrect cards that the UI already removed.
      const chars = Array.isArray(payload.characters)
        ? payload.characters
        : data.characters || [];
      const locs = Array.isArray(payload.locations)
        ? payload.locations
        : data.locations || [];
      const creatures = Array.isArray(payload.creatures)
        ? payload.creatures
        : data.creatures || [];
      const vehicles = Array.isArray(payload.vehicles)
        ? payload.vehicles
        : data.vehicles || [];
      state.cinema = {
        ...base,
        film_id: data.film_id || payload.film_id,
        updated_at: data.updated_at || payload.updated_at || 0,
        title: data.title || payload.title,
        script: data.script || payload.script,
        role_script: cinemaTypingIn("cinema-role-script")
          ? ensureCinema().role_script
          : data.role_script || payload.role_script,
        shots:
          cinemaTypingShots() || cinemaForceLocalShots
            ? ensureCinema().shots
            : data.shots || payload.shots,
        chapters: (() => {
          const local = ensureCinema().chapters;
          if (cinemaForceLocalChapters || cinemaForceLocalShots) {
            const fromPayload = Array.isArray(payload.chapters) ? payload.chapters : [];
            const fromLocal = Array.isArray(local) ? local : [];
            const merged = [];
            [...fromPayload, ...fromLocal, ...(Array.isArray(data.chapters) ? data.chapters : [])].forEach(
              (n) => {
                const name = String(n || "").trim();
                if (name && !merged.includes(name)) merged.push(name);
              }
            );
            return merged.length ? merged : fromPayload;
          }
          if (Array.isArray(payload.chapters) && payload.chapters.length) return payload.chapters;
          if (Array.isArray(data.chapters) && data.chapters.length) return data.chapters;
          return Array.isArray(local) ? local : [];
        })(),
        setup: { ...base.setup, ...(data.setup || payload.setup || {}) },
        audio: { ...base.audio, ...(data.audio || payload.audio || {}) },
        duration: data.duration || payload.duration,
        continuum_grouping: data.continuum_grouping ?? payload.continuum_grouping ?? 'cuts',
        quality: String(data.quality || payload.quality),
        steps: data.steps || payload.steps,
        seed: data.seed != null ? data.seed : payload.seed,
        seed_lock: !!(data.seed_lock != null ? data.seed_lock : payload.seed_lock),
        lora_selection: data.lora_selection ?? payload.lora_selection ?? [],
        lora_weights: data.lora_weights ?? payload.lora_weights ?? {},
        image_provider: normalizeCinemaImageProvider(data.image_provider),
        characters: chars,
        locations: locs,
        creatures,
        vehicles,
        film_rules: { ...(base.film_rules || {}), ...(data.film_rules || payload.film_rules || {}) },
        audience_reveals: Array.isArray(data.audience_reveals) ? data.audience_reveals : (payload.audience_reveals || []),
        identities: Array.isArray(data.identities) ? data.identities : (payload.identities || []),
        take_count: data.take_count || payload.take_count || 1,
        take_mode: data.take_mode || payload.take_mode || "seed",
        take_vary_seed: !!(data.take_vary_seed != null ? data.take_vary_seed : payload.take_vary_seed),
        reference_mode: data.reference_mode || payload.reference_mode || "separate",
        pilot: data.pilot || payload.pilot || { seconds: 0, status: "idle" },
        director_refs_enabled: !!(data.director_refs_enabled != null ? data.director_refs_enabled : payload.director_refs_enabled),
        director_notes: Array.isArray(data.director_notes) ? data.director_notes : (payload.director_notes || []),
        contact_sheets: data.contact_sheets || payload.contact_sheets || {},
        edit_history: data.edit_history || payload.edit_history || {},
        regional_marks: data.regional_marks || payload.regional_marks || {},
      };
      if (gen === cinemaSaveGen) {
        cinemaForceLocalShots = false;
        cinemaForceLocalChapters = false;
      }
      cinemaSaveStatus("cinema.savedStatus");
      if (!quiet) toast(tt("cinema.saved"));
      return true;
    } catch (e) {
      if (controller.signal.aborted || gen !== cinemaSaveGen) return false;
      cinemaSaveStatus("cinema.failedStatus");
      if (!quiet) toast(String(e.message || e));
      return false;
    }
  }

  const LORA_CATEGORIES = ["speed", "style", "motion", "speech", "camera", "swap", "other"];
  function loraCategory(spec) {
    let custom = {};
    try { custom = JSON.parse(localStorage.getItem("h3-lora-categories") || "{}"); } catch {}
    if (LORA_CATEGORIES.includes(custom[spec.file])) return custom[spec.file];
    const name = (spec.id + " " + spec.file + " " + spec.label).toLowerCase();
    if (/face[-_ ]?swap|character[-_ ]?swap/.test(name)) return "swap";
    if (/natural[-_ ]?face[-_ &]*speech|nafasp/.test(name)) return "speech";
    if (/camera[-_ ]?motion/.test(name)) return "camera";
    if (LORA_CATEGORIES.includes(spec.category)) return spec.category;
    if (/turbo|lightx|flashgen|fasth3|[468][-_ ]?step|pdd/.test(name)) return "speed";
    if (/combat|motion|physics|wushu/.test(name)) return "motion";
    if (/cinematic|realism|photoreal|style|anime|animation/.test(name)) return "style";
    return "other";
  }
  function loraCategoryLabel(category) { return tt("lora.category." + category); }

  function htmlEsc(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  
  function cinemaRefUrl(file) {
    const f = String(file || "").trim();
    if (!f) return "";
    if (/^https?:\/\//i.test(f) || f.startsWith("/api/")) return f;
    return "/api/refs/" + encodeURIComponent(f);
  }

  function cinemaAssetImages(item) {
    const imgs = Array.isArray(item?.images) ? item.images.filter((x) => x && (x.file || x.url)) : [];
    if (imgs.length) return imgs.slice(0, 5);
    if (item?.image) {
      return [{ name: "", file: item.image, url: item.url || "/api/refs/" + item.image }];
    }
    return [];
  }

  function cinemaCallSlug(name) {
    return String(name || "")
      .trim()
      .toLowerCase()
      .replace(/ç/g, "c")
      .replace(/ğ/g, "g")
      .replace(/ı/g, "i")
      .replace(/ö/g, "o")
      .replace(/ş/g, "s")
      .replace(/ü/g, "u")
      .replace(/[^a-z0-9]+/g, "") || "asset";
  }

  function openCinemaStill(url, name) {
    const src = String(url || "").trim();
    if (!src) return;
    const img = $("cinema-still-modal-img");
    const dl = $("cinema-still-modal-dl");
    const modal = $("cinema-still-modal");
    if (img) {
      img.src = src;
      img.alt = name || "";
    }
    if (dl) {
      dl.href = src;
      dl.setAttribute("download", name || "still.png");
    }
    modal?.classList.remove("hidden");
    if (modal) modal.setAttribute("aria-hidden", "false");
  }

  function closeCinemaStill() {
    const modal = $("cinema-still-modal");
    const img = $("cinema-still-modal-img");
    modal?.classList.add("hidden");
    if (modal) modal.setAttribute("aria-hidden", "true");
    if (img) img.removeAttribute("src");
  }

  function cinemaFolderHtml(item, kind) {
    const imgs = cinemaAssetImages(item);
    const slug = cinemaCallSlug(item?.name);
    const n = imgs.length;
    const tab =
      '<div class="cinema-folder-tab"><span>📁</span><b>' +
      htmlEsc((item?.name || "").trim() || tt("cinema.untitled")) +
      "</b><span>" +
      n +
      "/5</span></div>";
    const body = !imgs.length
      ? '<div class="cinema-folder is-empty"><span class="empty">' +
        htmlEsc(tt("cinema.noImg")) +
        "</span></div>"
      : '<div class="cinema-folder">' +
        imgs
          .map((im, i) => {
            const call = im.name || slug + (i + 1);
            const src = htmlEsc(im.url || "/api/refs/" + im.file);
            const file = htmlEsc(im.file || "");
            const vehicleAngle = kind === "vehicle" && /_(front|rear|right|left)\.png$/i.exec(im.file || "");
            const angleLabels = document.documentElement.lang === "tr"
              ? {front: "Ön", rear: "Arka", right: "Sağ yan", left: "Sol yan"}
              : {front: "Front", rear: "Rear", right: "Right side", left: "Left side"};
            return (
              '<figure class="cinema-asset">' +
              '<img src="' +
              src +
              '" alt="' +
              htmlEsc(call) +
              '" data-full="' +
              src +
              '" data-name="' +
              htmlEsc((im.file || call) + "") +
              '" />' +
              '<figcaption class="cinema-call" data-call="' +
              htmlEsc(call) +
              '" title="' +
              htmlEsc(tt("cinema.copyCallHint")) +
              '">' +
              htmlEsc(call) +
              (vehicleAngle ? ' · ' + htmlEsc(angleLabels[vehicleAngle[1].toLowerCase()]) : '') +
              "</figcaption>" +
              '<a class="cinema-img-dl" href="' +
              src +
              '" download="' +
              htmlEsc(im.file || call + ".png") +
              '" title="' +
              htmlEsc(tt("cinema.dlStill")) +
              '">↓</a>' +
              '<button type="button" class="cinema-img-zoom" data-url="' +
              src +
              '" data-name="' +
              htmlEsc(im.file || call + ".png") +
              '" title="' +
              htmlEsc(tt("cinema.zoom")) +
              '">⤢</button>' +
              '<button type="button" class="cinema-img-del" data-file="' +
              file +
              '" title="' +
              htmlEsc(tt("cinema.deleteImage")) +
              '" aria-label="' +
              htmlEsc(tt("cinema.deleteImage")) +
              '">🗑</button>' +
              "</figure>"
            );
          })
          .join("") +
        "</div>";
    return '<div class="cinema-folder-wrap">' + tab + body + "</div>";
  }

  // "minimax" = H3 Studio (last frame of a short H3 video); older films may say "look_sheets".
  function normalizeCinemaImageProvider(value) {
    return value === "minimax" || value === "look_sheets" ? "minimax" : "image_studio";
  }

  function cinemaImageProductionMethod() {
    return normalizeCinemaImageProvider(ensureCinema().image_provider) === "minimax" ? "h3" : "qwen";
  }

  function cinemaLookReferenceKey(kind, id) {
    return String(ensureCinema().film_id || "") + ":" + kind + ":" + id;
  }

  function cinemaLookReferenceHtml(kind, id) {
    const ref = state.cinemaLookRefs[cinemaLookReferenceKey(kind, id)];
    if (!ref) return "";
    return '<div class="cinema-look-pending"><img src="' + htmlEsc(ref.url) + '" alt="' + htmlEsc(tt("cinema.lookSource")) + '" />' +
      '<span class="muted">' + htmlEsc(tt("cinema.lookReady")) + '</span><div class="row-btns">' +
      '<button type="button" class="btn-secondary cinema-look-generate"' + (ref.busy ? ' disabled' : '') + '>' + htmlEsc(tt("cinema.lookGenerate")) + '</button>' +
      '<button type="button" class="btn-ghost cinema-look-clear"' + (ref.busy ? ' disabled' : '') + '>' + htmlEsc(tt("cinema.lookClear")) + '</button></div></div>';
  }

  async function stageCinemaLookReference(kind, id, file) {
    const key = cinemaLookReferenceKey(kind, id);
    const fd = new FormData();
    fd.append("file", file);
    const r = await fetch("/api/refs/upload", { method: "POST", body: fd });
    const data = await r.json();
    if (!r.ok) throw new Error(errDetail(data));
    // Uploading only stages a source. Generation requires the explicit button.
    state.cinemaLookRefs[key] = { name: data.name, url: data.url || "/api/refs/" + encodeURIComponent(data.name) };
    flushCinemaFields();
    renderCinemaAssetCards(kind, { force: true });
  }

  async function produceCinemaLookSheet(kind, id, button) {
    const key = cinemaLookReferenceKey(kind, id);
    const ref = state.cinemaLookRefs[key];
    if (!ref || ref.busy) return;
    ref.busy = true;
    try {
      const ok = await regenerateCinemaAsset(kind, id, button, {
        ref_images: [ref.name], ref_image: ref.name,
        production_method: cinemaImageProductionMethod(),
      });
      if (ok && state.cinemaLookRefs[key] === ref) delete state.cinemaLookRefs[key];
    } finally {
      ref.busy = false;
      flushCinemaFields();
      renderCinemaAssetCards(kind, { force: true });
    }
  }

  function cinemaCardHtml(item, kind) {
    const isChar = kind === "character";
    const nameLabel = isChar ? tt("cinema.charName") : tt("cinema.locName");
    const descLabel = tt("cinema.desc");
    const namePh = isChar ? "Ada" : "Rooftop";
    const descPh = isChar ? tt("cinema.charDescPh") : tt("cinema.locDescPh");
    return (
      '<div class="cinema-card" data-id="' +
      htmlEsc(item.id) +
      '" data-kind="' +
      kind +
      '">' +
      cinemaFolderHtml(item, kind) +
      '<div class="fields">' +
      '<label class="cinema-field-label">' +
      nameLabel +
      "</label>" +
      '<input data-field="name" placeholder="' +
      namePh +
      '" value="' +
      htmlEsc(item.name) +
      '" />' +
      '<label class="cinema-field-label">' +
      descLabel +
      "</label>" +
      '<textarea data-field="notes" rows="3" placeholder="' +
      descPh +
      '">' +
      htmlEsc(item.notes) +
      "</textarea>" +
      (isChar
        ? '<label class="cinema-field-label">' +
          htmlEsc(tt("cinema.voice")) +
          "</label>" +
          '<textarea data-field="voice" rows="2" placeholder="' +
          htmlEsc(tt("cinema.voicePh")) +
          '">' +
          htmlEsc(item.voice) +
          "</textarea>"
        : "") +
      '<div class="row-btns"><label class="file-pick file-pick-inline">' +
      '<input type="file" class="file-pick-input cinema-img" accept="image/*" multiple' +
      (cinemaAssetImages(item).length >= 5 ? " disabled" : "") +
      " />" +
      '<span class="file-pick-btn">' +
      htmlEsc(tt("cinema.uploadImg")) +
      "</span></label>" +
      '<span class="muted cinema-img-cap">' +
      htmlEsc(tf("cinema.imgMax", { slug: cinemaCallSlug(item.name) })) +
      "</span>" +
      '<button type="button" class="btn-secondary cinema-asset-regen">' + htmlEsc(tt("cinema.regenEntity")) + "</button>" +
      '<label class="file-pick file-pick-inline"><input type="file" class="file-pick-input cinema-look-ref" accept="image/*" /><span class="file-pick-btn">' + htmlEsc(tt("cinema.lookFromRef")) + '</span></label>' +
      (item.sheet_overview ? '<button type="button" class="btn-secondary cinema-img-zoom" data-url="/api/refs/' + htmlEsc(encodeURIComponent(item.sheet_overview)) + '" data-name="' + htmlEsc(item.name) + '">' + htmlEsc(tt("cinema.lookOverview")) + '</button>' : '') +
      '<button type="button" class="btn-ghost cinema-del">' +
      htmlEsc(tt("cinema.deleteAsset")) +
      "</button></div>" + cinemaLookReferenceHtml(kind, item.id) + "</div></div>"
    );
  }

  function renderCinemaCharacterModal() {
    const modal = $("cinema-character-modal");
    const item = state.selectedCharacter;
    if (!modal || !item) return;
    $("cinema-character-name").value = item.name || "";
    $("cinema-character-notes").value = item.notes || "";
    $("cinema-character-voice").value = item.voice || "";
    const voiceName = $("cinema-character-voice-file-name");
    if (voiceName) {
      voiceName.textContent = item.voice_audio
        ? item.voice_audio
        : tt("pick.none");
    }
    const ready = $("cinema-character-voice-ready");
    if (ready) {
      ready.replaceChildren(new Option(tt("pick.none"), ""));
      fetch("/api/voice/library").then((r) => r.json()).then((data) => {
        for (const clip of data.clips || []) ready.add(new Option(clip.name || clip.id, clip.id));
      }).catch(() => {});
    }
    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
  }

  async function uploadCinemaVoiceClip(file) {
    const item = state.selectedCharacter;
    if (!item || !file) return;
    try {
      const range = await window.selectReferenceRange(file, "audio");
      if (range === null) return;
      const fd = new FormData();
      fd.append("file", file);
      if (range.start != null) { fd.append("start", String(range.start)); fd.append("end", String(range.end)); }
      const r = await fetch("/api/refs/upload-audio", { method: "POST", body: fd });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      const name = data.name || data.filename || "";
      if (!name) throw new Error(tt("err.voiceUpload"));
      item.voice_audio = name;
      const voiceName = $("cinema-character-voice-file-name");
      if (voiceName) voiceName.textContent = name;
      toast(tt("toast.voiceClipOk"));
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  function closeCinemaCharacterModal() {
    const modal = $("cinema-character-modal");
    state.selectedCharacter = null;
    modal?.classList.add("hidden");
    modal?.setAttribute("aria-hidden", "true");
  }

  async function saveCinemaCharacterModal() {
    const item = state.selectedCharacter;
    if (!item) return;
    const payload = {
      name: $("cinema-character-name")?.value || "",
      notes: $("cinema-character-notes")?.value || "",
      voice: $("cinema-character-voice")?.value || "",
    };
    if (item.voice_audio) payload.voice_audio = item.voice_audio;
    const saved = await patchCinemaAsset("character", item.id, payload);
    if (!saved) return;
    closeCinemaCharacterModal();
    renderCinema();
  }

  function filmPillHtml(key, value) {
    const meta = CINEMA_SETUP_META[key] || { labelKey: "", icon: "•" };
    const label = meta.labelKey ? tt(meta.labelKey) : key;
    const help = meta.helpKey ? tt(meta.helpKey) : "";
    const opts = cinemaSetupOptions(key)
      .map((row) => {
        const on = row[0] === value ? " on" : "";
        return (
          '<button type="button" class="film-pill-option' +
          on +
          '" data-id="' +
          htmlEsc(row[0]) +
          '">' +
          htmlEsc(row[1]) +
          "</button>"
        );
      })
      .join("");
    return (
      '<div class="film-pill" data-setup="' +
      htmlEsc(key) +
      '" role="button" tabindex="0"><span class="film-pill-icon">' +
      htmlEsc(meta.icon) +
      '</span><span class="film-pill-copy"><span class="film-pill-label">' +
      htmlEsc(label) +
      '</span><span class="film-pill-value">' +
      htmlEsc(cinemaSetupValueLabel(key, value)) +
      '</span></span><button type="button" class="film-pill-help" aria-label="' +
      htmlEsc(label) +
      '">?<span class="film-pill-help-pop">' +
      htmlEsc(help) +
      '</span></button><div class="film-pill-menu">' +
      opts +
      "</div></div>"
    );
  }

  function cinemaShotCalls(text) {
    const raw = String(text || "");
    const low = raw.toLowerCase();
    const out = [];
    const seen = new Set();
    const c = ensureCinema();
    const push = (n) => {
      const s = String(n || "").trim();
      if (!s || seen.has(s.toLowerCase())) return;
      seen.add(s.toLowerCase());
      out.push(s);
    };
    (c.characters || []).concat(c.locations || []).forEach((item) => {
      cinemaAssetImages(item).forEach((im) => {
        if (im.name && low.includes(String(im.name).toLowerCase())) push(im.name);
      });
      const name = (item.name || "").trim();
      if (name.length >= 2) {
        const re = new RegExp("(?:^|[^\\w])" + name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "(?:$|[^\\w])", "i");
        if (re.test(raw)) push(name);
      }
    });
    return out;
  }

  function cinemaJobForShot(shotId, index) {
    const batch = (ensureCinema().audio || {}).last_batch || "";
    const jobs = state.jobs || [];
    const byId = jobs.filter((j) => j.shot_id === shotId || (j.continuum_scene_ids || []).includes(shotId))
      .sort((a, b) => Number(b.created_at || 0) - Number(a.created_at || 0))[0];
    if (byId) return byId;
    if (!batch) return null;
    const multi = jobs.find(
      (j) => String(j.cinema_batch || "") === String(batch) && j.mode === "multishot"
    );
    if (multi) return multi;
    return jobs.find(
      (j) =>
        String(j.cinema_batch || "") === String(batch) &&
        Number(j.shot_index || j.batch_index) === index + 1
    ) || null;
  }

  function cinemaFrameJob(shotId) {
    return (state.jobs || [])
      .filter((j) => j.mode === "qwen_frame" && j.frame_shot_id === shotId)
      .sort((a, b) => Number(b.created_at || 0) - Number(a.created_at || 0))[0] || null;
  }

  function cinemaShotFrameHtml(shot) {
    const job = cinemaFrameJob(shot.id);
    const approved = String(shot.first_frame_name || "");
    const busy = job && (job.status === "queued" || job.status === "running");
    const candidate = job && job.status === "done" && job.frame_name ? String(job.frame_name) : "";
    const shown = approved || candidate;
    const isApproved = !!approved && (!candidate || candidate === approved);
    const img = shown
      ? '<img class="cinema-shot-frame-img" alt="" loading="lazy" src="/api/refs/' + encodeURIComponent(shown) + '">'
      : "";
    const status = busy
      ? tf("cinema.frameBusy", { n: String(job.progress || 0) })
      : isApproved
        ? tt("cinema.frameApproved")
        : candidate
          ? tt("cinema.frameReady")
          : job && job.status === "error"
            ? tt("cinema.frameError")
            : "";
    const btns =
      '<button type="button" class="btn-secondary cinema-shot-frame"' + (busy ? " disabled" : "") + ">" +
      htmlEsc(tt(shown ? "cinema.frameRedo" : "cinema.frameMake")) + "</button>" +
      (candidate && candidate !== approved
        ? '<button type="button" class="cta cinema-shot-frame-approve" data-frame="' + htmlEsc(candidate) + '">' +
          htmlEsc(tt("cinema.frameApprove")) + "</button>"
        : "") +
      (approved
        ? '<button type="button" class="btn-ghost cinema-shot-frame-clear">' + htmlEsc(tt("cinema.frameClear")) + "</button>"
        : "");
    return (
      '<div class="cinema-shot-frame-row' + (isApproved ? " is-approved" : "") + '">' +
      img +
      '<div class="cinema-shot-frame-side">' +
      (status ? '<small class="cinema-shot-frame-status">' + htmlEsc(status) + "</small>" : "") +
      '<div class="cinema-shot-frame-btns">' + btns + "</div></div></div>"
    );
  }

  async function makeCinemaShotFrame(shotId, btn) {
    const shot = cinemaShotById(shotId);
    if (!shot || !String(shot.text || "").trim()) {
      toast(tt("cinema.needShotText"));
      return;
    }
    if (btn) btn.disabled = true;
    try {
      await saveCinema(true);
      const r = await fetch("/api/cinema/shot-frame", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          shot_id: shot.id,
          text: shot.text,
          structured: shot.structured || null,
          title: cinemaShotStructured(shot).title || "",
          aspect: state.aspect || "16:9",
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      toast(tt("cinema.frameQueued"));
      await refreshJobs();
    } catch (err) {
      toast(String(err.message || err));
      if (btn) btn.disabled = false;
    }
  }

  function setCinemaShotFrame(shotId, name) {
    const shot = cinemaShotById(shotId);
    if (!shot) return;
    shot.first_frame_name = name || "";
    cinemaForceLocalShots = true;
    renderCinemaShots();
    void saveCinema(true);
  }

  function cinemaTypingIn(id) {
    const el = document.activeElement;
    const host = $(id);
    if (!el || !host) return false;
    return host === el || host.contains(el);
  }

  function cinemaEditingField(id) {
    if (!cinemaTypingIn(id)) return false;
    const el = document.activeElement;
    if (!el) return false;
    return /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || !!el.isContentEditable;
  }

  function cinemaTypingShots() {
    return cinemaEditingField("cinema-shots") || cinemaEditingField("cinema-shot-draft") || cinemaEditingField("film-workspace") || cinemaEditingField("director-stage");
  }

  function cinemaShotSeconds(shot) {
    const own = Number(shot && (shot.durationSec ?? shot.duration));
    if (Number.isFinite(own) && own > 0) return own;
    const film = Number(ensureCinema().duration);
    return Number.isFinite(film) && film > 0 ? film : 0;
  }

  function cinemaShotClock(seconds) {
    const total = Math.max(0, Number(seconds) || 0);
    return String(Math.floor(total / 60)).padStart(2, "0") + ":" + String(Math.floor(total % 60)).padStart(2, "0");
  }

  function cinemaShotRange(shotId) {
    const timeline = window.H3DirectorTimeline?.filmTimeline?.(ensureCinema(), state.jobs || []);
    const located = timeline && window.H3DirectorTimeline.locateShot(timeline, shotId);
    if (located) return { start: located.film, end: located.film + (located.section.duration || 0), duration: located.section.duration || 0 };
    const shots = ensureCinema().shots || [];
    let cursor = 0;
    for (const shot of shots) {
      const span = cinemaShotSeconds(shot);
      if (shot.id === shotId) return { start: cursor, end: cursor + span, duration: span };
      cursor += span;
    }
    return { start: 0, end: 0, duration: 0 };
  }

  function studioPlayerZone() {
    return $("player")?.closest(".zone-player") || null;
  }

  function studioProdZone() {
    return $("job-list")?.closest(".zone-prod") || null;
  }

  function mountDirectorBoard() {
    const player = studioPlayerZone();
    const prod = studioProdZone();
    const playerSlot = $("director-player-slot");
    const queueSlot = $("director-queue-slot");
    if (player && playerSlot && player.parentElement !== playerSlot) {
      directorPlayerHome = { parent: player.parentElement, next: player.nextSibling };
      playerSlot.appendChild(player);
    }
    if (prod && queueSlot && prod.parentElement !== queueSlot) {
      directorProdHome = { parent: prod.parentElement, next: prod.nextSibling };
      queueSlot.appendChild(prod);
    }
    const video = $("player");
    if (video) video.controls = false;
    const edit = $("director-edit-panel");
    const queue = $("director-queue-slot");
    if (edit) edit.hidden = false;
    if (queue) queue.hidden = true;
  }

  function unmountDirectorBoard() {
    const player = studioPlayerZone();
    const prod = studioProdZone();
    if (player && directorPlayerHome?.parent) {
      directorPlayerHome.parent.insertBefore(player, directorPlayerHome.next);
    }
    if (prod && directorProdHome?.parent) {
      directorProdHome.parent.insertBefore(prod, directorProdHome.next);
    }
    const video = $("player");
    if (video) video.controls = true;
    document.body.classList.remove("director-left-open", "director-right-open");
  }

  function highlightDirectorAssets(shot) {
    const ids = new Set();
    (shot && Array.isArray(shot.bindings) ? shot.bindings : []).forEach((binding) => {
      if (binding && binding.asset_id) ids.add(String(binding.asset_id));
    });
    const text = String((shot && shot.text) || "");
    ["characters", "creatures", "vehicles", "locations"].forEach((key) => {
      (ensureCinema()[key] || []).forEach((asset) => {
        if (asset && asset.name && text.includes(asset.name)) ids.add(String(asset.id));
      });
    });
    document.querySelectorAll("#cinema-asset-stack .cinema-card").forEach((card) => {
      card.classList.toggle("is-used", ids.has(String(card.dataset.id || "")));
    });
  }

  function revealDirectorShotChapter(id) {
    const shot = cinemaShotById(id);
    if (!shot) return;
    setCinemaChapterOpen(cinemaChapterOf(shot), true);
    const chapter = document.querySelector(`#cinema-shots .cinema-chapter[data-chapter="${CSS.escape(cinemaChapterOf(shot))}"]`);
    if (chapter) chapter.open = true;
  }

  function selectDirectorShot(id, { seek = true } = {}) {
    if (!id) return;
    const nextId = String(id);
    const changed = cinemaSelectedShotId !== nextId;
    cinemaSelectedShotId = nextId;
    const shot = cinemaShotById(nextId);
    revealDirectorShotChapter(nextId);
    highlightDirectorAssets(shot);
    if (changed && document.body.classList.contains("ws-director") && !cinemaTypingShots()) {
      renderCinemaShots();
    } else {
      document.querySelectorAll("#cinema-shots .cinema-shot").forEach((card) => {
        card.classList.toggle("is-selected", card.dataset.id === cinemaSelectedShotId);
      });
    }
    const card = document.querySelector(`#cinema-shots .cinema-shot[data-id="${CSS.escape(nextId)}"]`);
    card?.scrollIntoView({ block: "nearest" });
    card?.querySelector(".director-shot-prompt")?.scrollIntoView({ block: "nearest" });
    if (filmWorkspace && typeof filmWorkspace.select === "function") filmWorkspace.select(nextId);
    else if (seek && filmWorkspace) filmWorkspace.render();
  }

  function cinemaShotJobMeta(shotId, index) {
    const job = cinemaJobForShot(shotId, index);
    const st = job ? job.status : "";
    return {
      cls: st === "done" ? " is-ok" : st === "error" ? " is-err" : st ? " is-run" : "",
      label: job
        ? st === "done"
          ? tt("cinema.shotDone")
          : st === "error"
            ? tt("cinema.shotErr")
            : tt("cinema.shotRun")
        : "",
    };
  }

  function emptyCinemaStructured() {
    return {
      title: "",
      location: "",
      character: "",
      action: "",
      dialogue: "",
      dialogue_lang: "auto",
      camera: "",
      visual_style: "",
      audio: "",
      music: "",
      important: "",
      reference_subjects: "",
      reference_environment: "",
      opening_frame: "",
      ending_frame: "",
      camera_framing: "",
      camera_angle: "",
      camera_movement: "",
      camera_amplitude: "",
      camera_speed: "",
      camera_target: "",
      transition: "",
      beats: "",
      backdrop: "",
    };
  }

  const GENRE_CRAFT = {
    sci_fi_hard: {
      visual_style: "Live-action, cinematic, hard-science deep-space realism",
      craft: "maintainable aerospace structures, practical cabin point lights, worn titanium, reflective spacesuits, instrument displays, cold controlled contrast, physically plausible floating dust",
      avoid: "neon cyberpunk pollution, holographic UI clutter, cybernetic bodies, rain-soaked neon streets",
      camera_bias: "Favor medium, close, and close-up. Use wide only for true scale of space architecture.",
      soundscape: "mechanical cabin hum, soft suit fabric, distant instrument beeps, controlled air recirculation",
      music: "N/A",
    },
    sci_fi_opera: {
      visual_style: "Live-action, cinematic, epic space-opera scale",
      craft: "monumental minimalist brutalist architecture, vast negative space, solemn natural light, weathered stone, heavy matte metal, protective fabrics, dry drifting dust",
      avoid: "cheap neon cyberpunk shorthand, cluttered holograms, cartoon proportions",
      camera_bias: "Wide only when monumental architecture or fleet scale is the story; otherwise medium and close for faces.",
      soundscape: "vast hall reverb, distant boots on stone, low wind across plaza, solemn quiet between lines",
      music: "N/A",
    },
    sci_fi_wasteland: {
      visual_style: "Live-action, cinematic, wasteland relic science fiction",
      craft: "eroded technological ruins, harsh daylight, sand-scattered particles, rusted steel, weathered armor, worn leather, cracked surfaces, restrained dusty earth tones",
      avoid: "clean chrome utopia, neon cyberpunk nights, glossy VFX-first look",
      camera_bias: "Eye-level and low angles emphasizing isolation; wide for ruin scale when needed.",
      soundscape: "wind over sand, metal creak, distant debris, dry fabric and boot grit",
      music: "N/A",
    },
    sci_fi_alien: {
      visual_style: "Live-action, cinematic, alien organic ecology",
      craft: "internally consistent organic architecture, plants and fungi, wet surfaces, translucent veins, water droplets, keratin scales, refraction, localized soft biological light only on living organisms",
      avoid: "city neon cyberpunk, generic green goo tropes, overlit bioluminescence flooding the frame",
      camera_bias: "Push-ins and tracking through wet organic corridors; macro for texture, medium for characters.",
      soundscape: "wet drip, soft organic membrane stretch, distant creature breath, humid air",
      music: "N/A",
    },
    micro_expression: {
      visual_style: "Live-action, cinematic, intimate micro-expression study",
      craft: "tight facial close-up, readable eye/brow/mouth micro-changes, shallow depth of field, skin texture retained, performance-first framing",
      avoid: "wide establishing unless briefly motivated, busy background action stealing focus, over-smoothed plastic skin",
      camera_bias: "Close-up and extreme close-up; subtle push-in on emotional beats.",
      soundscape: "quiet room tone, breath, subtle fabric, clear dialogue when present",
      music: "N/A",
    },
    product_minimal: {
      visual_style: "Live-action, cinematic, minimalist product hero",
      craft: "clean negative space, precise product silhouette, controlled studio key and soft rim, material truth (metal, glass, fabric), slow confident camera",
      avoid: "busy lifestyle clutter, neon cyberpunk, cartoon CGI look, unreadable logo distortion",
      camera_bias: "Macro and medium hero angles; slow orbit or push-in.",
      soundscape: "soft studio hush, tactile material SFX on contact, no busy street bed",
      music: "N/A",
    },
    title_sequence: {
      visual_style: "Live-action, cinematic title-sequence energy",
      craft: "graphic composition, timed title reveals, strong silhouettes, editorial pacing",
      avoid: "random watermark text, unreadable typography, slideshow of unrelated shots",
      camera_bias: "Motivated moves that land on title cards or iconic objects.",
      soundscape: "stylized impacts synced to cuts, sparse atmosphere",
      music: "N/A",
    },
    handdrawn_live: {
      visual_style: "Hand-drawn live hybrid, ink and paper texture over photographic staging",
      craft: "visible line work, paper grain, controlled color fill, live-action blocking translated into drawn performance",
      avoid: "pure photoreal skin lock, generic anime sakuga unless requested, plastic 3D CGI",
      camera_bias: "Medium and close with drawn parallax; keep motion readable.",
      soundscape: "paper rustle accents optional, clear dialogue, light ambient",
      music: "N/A",
    },
    cgi_short: {
      visual_style: "Premium 3D CGI cinematic short",
      craft: "PBR materials, coherent lighting, appealing proportions, clear silhouette animation",
      avoid: "live-action skin claims, low-poly game leftovers, noisy cyberpunk neon default",
      camera_bias: "Cinematic lenses with motivated moves; hold hero poses.",
      soundscape: "designed Foley matching CGI materials, clear dialogue if any",
      music: "N/A",
    },
    music_video_cool: {
      visual_style: "Live-action music-video cool, rhythmic graphic frames",
      craft: "bold lighting accents, rhythmic camera energy, stylized wardrobe, graphic negative space",
      avoid: "forced dialogue lip-sync unless requested, random cyberpunk clutter without beat motivation",
      camera_bias: "Tracking and handheld pulses timed to imagined beat; punch-ins on peaks.",
      soundscape: "diegetic room / crowd only if needed; primary song muxed later",
      music: "N/A",
    },
    technical_cutaway: {
      visual_style: "Premium 3D technical cutaway visualization",
      craft: "precise sectioned mechanism with internal parts exposed along a clean cut plane, distinct materials per part (machined steel, brass, rubber, glass), one mechanism moving at a slow readable pace, clean neutral studio backdrop, short on-screen labels spelled exactly as quoted in a bold clean sans-serif, held steady on clean space",
      avoid: "misspelled, flickering or morphing label text, long sentences on screen, cluttered background, fast chaotic motion, parts merging into each other",
      camera_bias: "Slow orbit or push-in toward the active part; keep the whole mechanism readable before going close.",
      soundscape: "mechanical clicks, gears and airflow matching the visible motion, quiet studio room tone",
      music: "N/A",
    },
    xray: {
      visual_style: "3D x-ray see-through visualization",
      craft: "translucent outer shell revealing the glowing internal structure, internal parts clearly separated by brightness, dark backdrop, clinical clarity, steady slow motion of the inner mechanism, short on-screen labels spelled exactly as quoted in a bold clean sans-serif, held steady on clean space",
      avoid: "misspelled or flickering label text, noisy glow flooding the frame, horror tone, fast camera moves",
      camera_bias: "Steady medium framing with a gentle orbit; slow push-in on the active inner part.",
      soundscape: "soft low hum, subtle internal mechanical or fluid sounds matching the motion",
      music: "N/A",
    },
    blueprint: {
      visual_style: "Animated engineering blueprint look",
      craft: "crisp white line work on deep blue, isometric technical space, parts sliding into place and assembling step by step, clean geometric motion, short on-screen labels spelled exactly as quoted in a bold clean sans-serif, held steady on clean space",
      avoid: "photoreal clutter, misspelled labels or random dimension numbers, messy hand-sketched lines",
      camera_bias: "Locked isometric or slow drift; parts move, camera stays calm.",
      soundscape: "soft drafting and click sounds as parts lock together",
      music: "N/A",
    },
  };

  function enrichStructuredFromLook(structured) {
    const s = cleanCinemaStructured(structured);
    const look = String((ensureCinema().setup || {}).look || "").trim();
    const pack = GENRE_CRAFT[look];
    if (!pack) return s;
    if (!s.visual_style && pack.visual_style) s.visual_style = pack.visual_style;
    if (!s.important) {
      const bits = [pack.camera_bias, pack.avoid ? "Avoid: " + pack.avoid : ""].filter(Boolean);
      if (bits.length) s.important = bits.join(" ");
    }
    if (!s.audio && pack.soundscape) s.audio = pack.soundscape;
    if (!s.music && pack.music) s.music = pack.music;
    if (!s.camera && pack.camera_bias) s.camera = pack.camera_bias;
    return s;
  }

  function cleanCinemaStructured(raw) {
    const src = raw && typeof raw === "object" ? raw : {};
    const out = emptyCinemaStructured();
    Object.keys(out).forEach((k) => {
      out[k] = String(src[k] || "").trim();
    });
    if (!out.dialogue_lang) out.dialogue_lang = "auto";
    if (out.backdrop !== "green" && out.backdrop !== "blue") out.backdrop = "";
    return out;
  }

  function cinemaHasAuthorFields(s) {
    return Object.keys(s || {}).some((k) => k !== "dialogue_lang" && String(s[k] || "").trim());
  }

  function parseH3Prompt(text) {
    const raw = String(text || "").trim();
    const out = emptyCinemaStructured();
    if (!raw) return out;
    const packed = raw.replace(/\s+/g, " ").trim();
    const blocks = packed.match(
      /integrated[_\s]+multimodal[_\s]+description\s*[?:]\s*(.*?)(?:\s+overall_soundscape\s*[?:]\s*(.*?))?(?:\s+non_diegetic_music\s*[?:]\s*(.*?))?$/i
    );
    let body = packed;
    if (blocks) {
      body = String(blocks[1] || "").trim();
      out.audio = String(blocks[2] || "").trim();
      out.music = String(blocks[3] || "").trim();
    }
    const markers = [
      ["location", /\bLocation:\s*/i],
      ["character", /\bMain character:\s*/i],
      ["reference_subjects", /\bSubject references:\s*/i],
      ["reference_environment", /\bEnvironment reference:\s*/i],
      ["opening_frame", /\bOpening composition:\s*/i],
      ["transition", /\bTransition from previous clip:\s*/i],
      ["action", /\bAction:\s*/i],
      ["beats", /\bChronological action beats:\s*/i],
      ["camera_framing", /\bFraming:\s*/i],
      ["camera_angle", /\bViewpoint:\s*/i],
      ["camera", /\bCamera:\s*/i],
      ["ending_frame", /\bEnd composition:\s*/i],
      ["important", /\bConstraints:\s*/i],
    ];
    const hits = [];
    markers.forEach(([key, rx]) => {
      const m = rx.exec(body);
      if (m) hits.push({ key, start: m.index, end: m.index + m[0].length });
    });
    if (!hits.length && !blocks) return emptyCinemaStructured();
    hits.sort((a, b) => a.start - b.start);
    const head = (hits.length ? body.slice(0, hits[0].start) : body).trim();
    const hm = head.match(
      /^(?:SCENE\s*[–—-]\s*(.+?)\.\s+)?\[Shot\s*\d+\]\s*(.*?)\s*$/i
    );
    if (hm) {
      out.title = String(hm[1] || "").trim();
      out.visual_style = String(hm[2] || "").trim();
    } else if (/^scene/i.test(head)) {
      out.title = head.replace(/^SCENE\s*[–—-]\s*/i, "").replace(/[. ]+$/, "");
    }
    hits.forEach((hit, i) => {
      const stop = i + 1 < hits.length ? hits[i + 1].start : body.length;
      out[hit.key] = body.slice(hit.end, stop).trim();
    });
    const dialogueField = ["ending_frame", "camera", "action", "important"].find(key => /\(S\d+\)\s+says:.*<\/d>\s*$/i.test(out[key] || "")) || "camera";
    const cam = String(out[dialogueField] || "");
    const dm = cam.match(
      /\s+\(S\d+\)\s+says:\s*(?:<d>\[([^\]]+)\]\s*)?(.*?)<\/d>\s*$/i
    );
    if (dm) {
      const before = cam.slice(0, dm.index).trim();
      const who = String(out.character || "").trim();
      if (who && before.endsWith(who)) {
        out[dialogueField] = before.slice(0, -who.length).trim();
      } else {
        const wm = before.match(/^(.+)\s+([A-Z][^()]+)$/);
        if (wm) {
          out[dialogueField] = String(wm[1] || "").trim();
          if (!who) out.character = String(wm[2] || "").trim();
        } else {
          out[dialogueField] = before;
        }
      }
      const line = String(dm[2] || "").trim();
      if (line) {
        out.dialogue = line;
        if (dm[1]) out.dialogue_lang = String(dm[1]).trim();
      }
    }
    if (out.music && /^(n\/a|na|none|no|yok|off)$/i.test(out.music)) out.music = "N/A";
    return out;
  }

  function cinemaShotStructured(shot) {
    const s = cleanCinemaStructured(shot && shot.structured);
    const blob = String((shot && shot.text) || s.action || "").trim();
    const onlyBlob =
      /integrated[_\s]+multimodal[_\s]+description/i.test(blob) &&
      !Object.keys(s).some((k) => k !== "action" && k !== "dialogue_lang" && s[k]);
    if (cinemaHasAuthorFields(s) && !onlyBlob) return s;
    const parsed = parseH3Prompt(blob);
    return cinemaHasAuthorFields(parsed) ? parsed : s;
  }

  function hydrateCinemaStructuredShots(c) {
    const film = c || ensureCinema();
    (film.shots || []).forEach((shot) => {
      const recovered = cinemaShotStructured(shot);
      if (!cinemaHasAuthorFields(recovered)) return;
      const rawS = cleanCinemaStructured(shot.structured);
      const dumped =
        /integrated[_\s]+multimodal[_\s]+description/i.test(rawS.action || shot.text || "") &&
        !Object.keys(rawS).some((k) => k !== "action" && k !== "dialogue_lang" && rawS[k]);
      if (!cinemaHasAuthorFields(rawS) || dumped) shot.structured = recovered;
    });
    return film;
  }

  const CINEMA_DIALOGUE_LANG_CODES = {
    tr: "Turkish", en: "English", ar: "Arabic", ru: "Russian", ja: "Japanese",
    zh: "Chinese", ko: "Korean", de: "German", fr: "French", es: "Spanish",
    it: "Italian", pt: "Portuguese", nl: "Dutch", pl: "Polish", hi: "Hindi",
  };

  function cinemaDialogueLangLabel(structured) {
    const explicit = String(structured.dialogue_lang || "").trim();
    if (explicit && explicit.toLowerCase() !== "auto") {
      return CINEMA_DIALOGUE_LANG_CODES[explicit.toLowerCase()] || explicit;
    }
    const dialogue = structured.dialogue || "";
    if (/[\u0600-\u06FF]/.test(dialogue)) return "Arabic";
    if (/[\u0400-\u04FF]/.test(dialogue)) return "Russian";
    if (/[\u3040-\u30FF\u4E00-\u9FFF]/.test(dialogue)) {
      return /[\u3040-\u30FF]/.test(dialogue) ? "Japanese" : "Chinese";
    }
    if (/[\uAC00-\uD7AF]/.test(dialogue)) return "Korean";
    if (/[ğüşıöçĞÜŞİÖÇ]/.test(dialogue)) return "Turkish";
    return "English";
  }

  function wrapCinemaDialogue(dialogue, lang) {
    const text = String(dialogue || "").trim();
    if (!text) return "";
    if (/<d>/i.test(text)) return text;
    const label = String(lang || "English").trim() || "English";
    return "says: <d>[" + label + "] " + text + "</d>";
  }

  const CINEMATIC_VIEWPOINTS = [
    "three-quarter from the subject's front-left, camera just below the eye line, subject on the left third, a soft foreground edge, never a flat side-on profile",
    "three-quarter from the subject's front-right, camera slightly above the eye line, subject on the right third, a near object framing one edge",
    "over the near shoulder, the far face readable across the frame, shallow depth, camera close but not in a flat profile",
    "low three-quarter at chest height, looking slightly up, space visible behind the subject, never square to a wall",
    "gentle high angle looking along the room, subject off-center, the floor and nearby props giving depth",
    "through a doorway or foreground edge, camera just off the axis, subject in the middle distance",
    "close three-quarter with a longer-lens feel, eyes sharp, background soft, camera a little beside the nose",
    "wide three-quarter from a corner, looking along the depth of the space, subject not centered on a flat wall",
  ];

  function cinematicAngleToken(value) {
    const text = String(value || "").trim().replace(/\.+$/, "").replace(/\s+/g, " ").toLowerCase().replace(/ı/g, "i").replace(/ç/g, "c");
    return /^(?:sinematik|cinematic)(?:\s+(?:aci|angle|viewpoint))?$/.test(text);
  }

  function cinematicFnv(text) {
    let h = 2166136261;
    for (const b of new TextEncoder().encode(String(text || ""))) {
      h ^= b;
      h = Math.imul(h, 16777619) >>> 0;
    }
    return h;
  }

  function cinematicViewpointForShot(s) {
    const seed = ["title", "location", "character", "action"].map((k) => String((s && s[k]) || "").trim()).join("|");
    return CINEMATIC_VIEWPOINTS[cinematicFnv(seed || "cinematic") % CINEMATIC_VIEWPOINTS.length];
  }

  function composeH3Prompt(structuredRaw) {
    const s = enrichStructuredFromLook(structuredRaw);
    const hasBody = Object.keys(s).some(
      (k) => k !== "dialogue_lang" && String(s[k] || "").trim()
    );
    if (!hasBody) return "";
    const style = s.visual_style || "Live-action, cinematic";
    const parts = ["[Shot 1] " + style];
    const keyed = !!s.backdrop;
    if (s.location && !keyed) parts.push("Location: " + s.location);
    if (s.character) parts.push("Main character: " + s.character);
    if (s.reference_subjects) parts.push("Subject references: " + s.reference_subjects + ". Keep each subject's identity and costume separate.");
    if (s.reference_environment && !keyed) parts.push("Environment reference: " + s.reference_environment + ". Preserve its layout and lighting.");
    if (s.opening_frame) parts.push("Opening composition: " + s.opening_frame);
    if (s.transition) parts.push("Transition from previous clip: " + s.transition + ".");
    if (s.action) parts.push("Action: " + s.action);
    if (s.beats) {
      const beatLines = s.beats.split(/\r?\n/).map((v) => v.trim()).filter(Boolean);
      if (beatLines.length) parts.push(beatLines.join("\n"));
    }
    if (s.camera_framing) parts.push("Framing: " + s.camera_framing + ".");
    let angle = s.camera_angle;
    let cameraNote = s.camera;
    if (cinematicAngleToken(cameraNote)) {
      cameraNote = "";
      if (!String(angle || "").trim()) angle = "Cinematic";
    }
    if (cinematicAngleToken(angle)) angle = cinematicViewpointForShot(s);
    if (angle) parts.push("Viewpoint: " + angle + ".");
    if (s.camera_movement) {
      const motion = s.camera_movement === "static" ? "The camera holds a static shot" : "The camera " + ({"push in":"pushes in","pull out":"pulls out","zoom in":"zooms in","zoom out":"zooms out","pan left":"pans left","pan right":"pans right","tilt up":"tilts up","tilt down":"tilts down","truck left":"trucks left","truck right":"trucks right","pedestal up":"pedestals up","pedestal down":"pedestals down","arc":"arcs","tracking":"tracks","handheld":"moves with a slight handheld shake"}[s.camera_movement] || s.camera_movement);
      parts.push(motion + (s.camera_amplitude ? " with " + s.camera_amplitude + " amplitude" : "") + (s.camera_speed ? " at " + s.camera_speed + " speed" : "") + (s.camera_target ? " toward " + s.camera_target : "") + ".");
    }
    if (cameraNote) parts.push("Camera: " + cameraNote);
    if (s.ending_frame) parts.push("End composition: " + s.ending_frame);
    if (s.dialogue) {
      const lang = cinemaDialogueLangLabel(s);
      const who = s.character || "The speaker (S1)";
      if (/\(S[12]\)/.test(who)) {
        parts.push(who + " " + wrapCinemaDialogue(s.dialogue, lang));
      } else {
        parts.push(who + " (S1) " + wrapCinemaDialogue(s.dialogue, lang));
      }
    }
    if (s.important) parts.push("Constraints: " + s.important);
    let multimodal = parts.map((p) => p.trim()).filter(Boolean).join(" ");
    if (s.title) multimodal = "SCENE – " + s.title + ". " + multimodal;
    const soundscape =
      s.audio ||
      "Natural ambient sound matching the scene, with clear dialogue when present.";
    const musicRaw = String(s.music || "").trim();
    const music =
      !musicRaw || /^(n\/a|na|none|no|yok|off)$/i.test(musicRaw)
        ? "N/A"
        : musicRaw;
    return (
      "integrated_multimodal_description: " +
      multimodal +
      "\n\noverall_soundscape: " +
      soundscape +
      "\n\nnon_diegetic_music: " +
      music
    );
  }

  function cinemaShotSummary(shot) {
    const s = cinemaShotStructured(shot);
    if (s.title) return s.title;
    const bits = [s.location, s.character, s.action, s.dialogue].filter(Boolean);
    if (bits.length) return bits.join(" · ");
    const text = String((shot && shot.text) || "").trim();
    if (!text) return "";
    const oneLine = text.replace(/\s+/g, " ");
    return oneLine.length > 140 ? oneLine.slice(0, 137) + "…" : oneLine;
  }

  function cinemaChapterOf(shot) {
    return String((shot && shot.chapter) || "").trim() || tf("film.ws.chapterDefault", { n: "1" });
  }

  function nextCinemaChapterName(existing) {
    const used = new Set((existing || []).map((n) => String(n || "").trim()).filter(Boolean));
    let n = used.size + 1;
    let name = tf("film.ws.chapterDefault", { n: String(n) });
    while (used.has(name)) {
      n += 1;
      name = tf("film.ws.chapterDefault", { n: String(n) });
    }
    return name;
  }

  function cinemaChapterList() {
    const c = ensureCinema();
    const names = [];
    const push = (n) => {
      const name = String(n || "").trim();
      if (name && !names.includes(name)) names.push(name);
    };
    (c.chapters || []).forEach(push);
    (c.shots || []).forEach((s) => push(cinemaChapterOf(s)));
    if (!names.length) names.push(tf("film.ws.chapterDefault", { n: "1" }));
    c.chapters = names;
    // Keep shot.chapter in sync so empty chapters survive save/reload
    (c.shots || []).forEach((s) => {
      if (!s || typeof s !== "object") return;
      if (!String(s.chapter || "").trim()) s.chapter = names[0];
    });
    return names;
  }

  function chapterFoldKey(name) {
    return "h3:chapter:" + JSON.stringify([ensureCinema().film_id || "", name]);
  }
  function cinemaChapterOpen(name, selectedByDefault = false) {
    const key = String(name || "");
    try {
      const saved = sessionStorage.getItem(chapterFoldKey(key));
      if (saved !== null) return saved === "1";
    } catch {}
    if (!state.cinemaChapterOpen) state.cinemaChapterOpen = {};
    const scopedKey = chapterFoldKey(key);
    if (Object.prototype.hasOwnProperty.call(state.cinemaChapterOpen, scopedKey)) {
      return !!state.cinemaChapterOpen[scopedKey];
    }
    if (selectedByDefault) return true;
    // Newest chapter open by default
    const list = cinemaChapterList();
    return list.length ? list[list.length - 1] === key : true;
  }

  function setCinemaChapterOpen(name, open) {
    const key = String(name || "");
    if (!key) return;
    try { sessionStorage.setItem(chapterFoldKey(key), open ? "1" : "0"); } catch {}
    if (!state.cinemaChapterOpen) state.cinemaChapterOpen = {};
    state.cinemaChapterOpen[chapterFoldKey(key)] = !!open;
  }

  function cinemaActiveChapter() {
    const list = cinemaChapterList();
    if (!list.length) return tf("film.ws.chapterDefault", { n: "1" });
    const open = list.filter((n) => cinemaChapterOpen(n));
    return open.length ? open[open.length - 1] : list[list.length - 1];
  }

  function directorContinuumHtml() {
    if (!document.body.classList.contains("ws-director")) return "";
    const on = cinemaStudioMode() === "seamless";
    return (
      '<div class="continuum-heading director-continuum-heading">' +
      '<strong><span id="director-continuum-label">' + htmlEsc(tt("cinema.seamlessSwitch")) +
      '</span> <small id="director-continuum-experimental">' + htmlEsc(tt("cinema.continuumExperimental")) +
      "</small></strong>" +
      '<label class="continuum-toggle"><input type="checkbox" id="cinema-seamless-toggle"' +
      (on ? " checked" : "") +
      " /><span>" + (on ? "ON" : "OFF") + "</span></label></div>"
    );
  }

  function directorSourceText(shot) {
    const source = String((shot && shot.source_text) || "").trim();
    if (source) return source;
    const text = String((shot && shot.text) || "");
    if (!/integrated_multimodal_description/i.test(text)) return text;
    const structured = cinemaShotStructured(shot);
    return [structured.action, structured.beats, structured.dialogue].filter(Boolean).join("\n") || text;
  }

  function directorCardTitle(shot) {
    const structured = cinemaShotStructured(shot);
    const title = String(structured.title || shot.scene || shot.title || "").trim();
    if (title) return title;
    const text = String(shot.text || "").trim().split(/\n/)[0] || "";
    return text.length > 28 ? text.slice(0, 27) + "…" : (text || tt("cinema.sectionEmpty"));
  }

  function directorGroupLabel(group, shots) {
    const numbers = group.map((shot) => shots.indexOf(shot) + 1).filter((n) => n > 0);
    const span = numbers.length > 1
      ? String(numbers[0]).padStart(2, "0") + "–" + String(numbers[numbers.length - 1]).padStart(2, "0")
      : String(numbers[0] || 0).padStart(2, "0");
    const seconds = group.reduce((sum, shot) => sum + cinemaShotSeconds(shot), 0);
    const kind = group.length > 1 ? tt("director.linkedTake") : tt("director.singleScene");
    const range = directorShotRange(group[0], shots).split("–")[0] + "–" + directorShotRange(group[group.length - 1], shots).split("–")[1];
    return span + " · " + directorCardTitle(group[0]) + " · " + range + " · " + seconds + " " + tt("sec").trim() + " · " + kind;
  }

  function directorCompiledHtml(shot) {
    const compiled = String(shot.production_prompt || (/integrated_multimodal_description/i.test(String(shot.text || "")) ? shot.text : "") || "").trim();
    return (
      '<details class="director-compiled-prompt"><summary>' + htmlEsc(tt("director.compiledPrompt")) + "</summary>" +
      '<pre data-compiled-prompt="' + htmlEsc(shot.id) + '">' + htmlEsc(compiled || tt("director.compiledPending")) + "</pre></details>"
    );
  }

  function directorShotClock(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    return String(Math.floor(total / 60)).padStart(2, "0") + ":" + String(total % 60).padStart(2, "0");
  }

  function directorShotRange(shot, shots) {
    let start = 0;
    for (const item of shots || []) {
      if (item.id === shot.id) break;
      start += cinemaShotSeconds(item);
    }
    const end = start + cinemaShotSeconds(shot);
    return directorShotClock(start) + "–" + directorShotClock(end);
  }

  function directorSceneCardHtml(shot, globalIndex, sceneIndex) {
    const shots = ensureCinema().shots || [];
    const mode = shot.mode === "continue" ? "continue" : "t2v";
    const selected = shot.id === cinemaSelectedShotId;
    const jobMeta = cinemaShotJobMeta(shot.id, globalIndex);
    const structured = cinemaShotStructured(shot);
    const seconds = cinemaShotSeconds(shot);
    const number = String((shots.indexOf(shot) + 1) || (sceneIndex + 1)).padStart(2, "0");
    const next = shots[shots.indexOf(shot) + 1];
    const linked = mode === "continue" || !!(next && next.mode === "continue");
    const kind = linked ? tt("director.linkedSection") : tt("director.singleScene");
    const icon = linked ? "↪" : "●";
    const status = jobMeta.label || (shot.review === "approved" ? tt("film.ws.approved") : tt("film.ws.draft"));
    const range = directorShotRange(shot, shots);
    const editor = selected
      ? directorContinuumHtml() +
        '<div class="cinema-shot-mode">' +
        '<button type="button" class="t2v' + (mode === "t2v" ? " on" : "") + '" data-mode="t2v">' + htmlEsc(tt("mode.t2v")) + "</button>" +
        '<button type="button" class="continue' + (mode === "continue" ? " on" : "") + '" data-mode="continue">' + htmlEsc(tt("plan.cont")) + "</button></div>" +
        '<label class="director-shot-edit"><span>' + htmlEsc(tt("director.sourcePrompt")) + '</span><textarea class="director-shot-prompt" data-field="text" rows="5">' + htmlEsc(directorSourceText(shot)) + "</textarea></label>" +
        (structured.camera ? '<p class="muted director-shot-camera">' + htmlEsc(tt("film.ws.camera")) + ": " + htmlEsc(structured.camera) + "</p>" : "") +
        (structured.dialogue ? '<p class="muted director-shot-dialogue">' + htmlEsc(structured.dialogue) + "</p>" : "") +
        (globalThis.H3FilmRules && globalThis.H3FilmRules.physicalPanelHtml ? globalThis.H3FilmRules.physicalPanelHtml(shot) : "") +
        directorCompiledHtml(shot) +
        '<div class="cinema-shot-actions">' +
        '<button type="button" class="btn-secondary cinema-shot-edit">' + htmlEsc(tt("cinema.sectionEdit")) + "</button>" +
        '<button type="button" class="cta cinema-shot-produce">' + htmlEsc(tt("cinema.sectionProduce")) + "</button>" +
        '<button type="button" class="btn-ghost cinema-shot-del">' + htmlEsc(tt("cinema.del")) + "</button></div>"
      : "";
    const binds = selected && cinemaShotCalls(shot.text).length
      ? '<div class="cinema-shot-binds">' + cinemaShotCalls(shot.text).map((n) => '<span class="cinema-bind">' + htmlEsc(n) + "</span>").join("") + "</div>"
      : "";
    return (
      '<article class="cinema-shot director-scene-card' +
      (shot.enabled === false ? " is-disabled" : "") +
      (selected ? " is-selected" : "") +
      (mode === "continue" ? " is-linked" : "") +
      '" data-id="' + htmlEsc(shot.id) + '" tabindex="0">' +
      '<div class="cinema-shot-head director-scene-head">' +
      '<span class="director-scene-icon" aria-hidden="true">' + icon + "</span>" +
      '<strong class="director-scene-label">' + htmlEsc(number + " · " + directorCardTitle(shot) + " · " + range + " · " + seconds + " " + tt("sec").trim() + " · " + kind) + "</strong>" +
      '<span class="cinema-shot-job' + (jobMeta.cls || "") + '">' + htmlEsc(status) + "</span>" +
      "</div>" + editor + binds + "</article>"
    );
  }

  function cinemaShotHtml(shot, globalIndex, sceneIndex) {
    if (document.body.classList.contains("ws-director")) {
      return directorSceneCardHtml(shot, globalIndex, sceneIndex);
    }
    const mode = shot.mode === "continue" ? "continue" : "t2v";
    const chainParent = globalThis.H3DirectorChains?.sceneParents(ensureCinema().shots || []).get(shot.id);
    const enabled = shot.enabled !== false;
    const calls = cinemaShotCalls(shot.text);
    const jobMeta = cinemaShotJobMeta(shot.id, globalIndex);
    const existingJob = cinemaJobForShot(shot.id, globalIndex);
    const jobBusy = existingJob && (existingJob.status === "queued" || existingJob.status === "running");
    const jobCls = jobMeta.cls;
    const jobLabel = jobMeta.label;
    const structured = cinemaShotStructured(shot);
    const title = structured.title;
    const summary = cinemaShotSummary(shot) || tt("cinema.sectionEmpty");
    const modeHtml =
      cinemaStudioMode() === "seamless"
        ? '<span class="cinema-shot-link muted">' +
          (mode === "continue" ? tt("filmMode.linkCont") : tt("filmMode.linkNew")) +
          "</span>"
        : '<div class="cinema-shot-mode">' +
          '<button type="button" class="t2v' +
          (mode === "t2v" ? " on" : "") +
          '" data-mode="t2v">' +
          tt("mode.t2v") +
          "</button>" +
          '<button type="button" class="continue' +
          (mode === "continue" ? " on" : "") +
          '" data-mode="continue">' +
          tt("plan.cont") +
          "</button></div>";
    return (
      '<article class="cinema-shot' +
      (chainParent ? ' cinema-shot-child' : '') +
      (enabled ? "" : " is-disabled") +
      (shot.id === cinemaSelectedShotId ? " is-selected" : "") +
      '" data-id="' +
      htmlEsc(shot.id) +
      '"><div class="cinema-shot-head"><span class="idx">' +
      htmlEsc(tf("cinema.sectionLabel", { n: String(sceneIndex + 1), duration: String(cinemaShotSeconds(shot) || "") })) +
      "</span>" +
      modeHtml + (chainParent ? '<span class="director-chain-badge">↳ Continuum</span>' : '') +
      (jobLabel
        ? '<span class="cinema-shot-job' + jobCls + '">' + htmlEsc(jobLabel) + "</span>"
        : "") +
      '<button type="button" class="btn-ghost cinema-shot-toggle" aria-pressed="' +
      (enabled ? "true" : "false") +
      '">' +
      tt(enabled ? "cinema.sectionDisable" : "cinema.sectionEnable") +
      "</button>" +
      '<button type="button" class="btn-ghost cinema-shot-duplicate">' +
      tt("cinema.sectionDuplicate") +
      "</button>" +
      '<button type="button" class="btn-ghost cinema-shot-reproduce" title="' +
      htmlEsc(tt("cinema.reproduceExactHelp")) + '"' + (jobBusy ? ' disabled' : '') + '>' +
      tt("cinema.sectionReproduce") + "</button>" +
      '<button type="button" class="btn-ghost cinema-shot-del">' +
      tt("cinema.del") +
      "</button></div>" +
      (title
        ? '<p class="cinema-shot-title">' + htmlEsc(title) + "</p>"
        : "") +
      '<p class="cinema-shot-summary">' +
      htmlEsc(summary) +
      "</p>" +
      '<p class="muted cinema-shot-range">' +
      htmlEsc(cinemaShotClock(cinemaShotRange(shot.id).start) + "–" + cinemaShotClock(cinemaShotRange(shot.id).end)) +
      "</p>" +
      (shot.id === cinemaSelectedShotId
        ? directorContinuumHtml() +
          '<label class="director-shot-edit"><span>' + htmlEsc(tt("director.prompt")) + '</span><textarea class="director-shot-prompt" data-field="text" rows="6">' + htmlEsc(shot.text || "") + "</textarea></label>" +
          (globalThis.H3FilmRules && globalThis.H3FilmRules.physicalPanelHtml
            ? globalThis.H3FilmRules.physicalPanelHtml(shot)
            : "")
        : "") +
      '<div class="cinema-shot-actions">' +
      '<button type="button" class="cta cinema-shot-produce">' +
      tt("cinema.sectionProduce") +
      "</button>" +
      '<button type="button" class="btn-secondary cinema-shot-edit">' +
      tt("cinema.sectionEdit") +
      "</button></div>" +
      (mode === "t2v" && cinemaStudioMode() !== "seamless" && String(shot.text || "").trim()
        ? cinemaShotFrameHtml(shot)
        : "") +
      (calls.length
        ? '<div class="cinema-shot-binds">' +
          calls.map((n) => '<span class="cinema-bind">' + htmlEsc(n) + "</span>").join("") +
          "</div>"
        : "") +
      "</article>"
    );
  }

  function cinemaChapterDisplayName(name) {
    const match = /^(?:Bölüm|Chapter|Sahne) (\d+)$/.exec(name);
    return match ? tf("film.ws.chapterDefault", {n:match[1]}) : name;
  }

  function cinemaChapterHtml(chapterName, shots, globalIndexStart) {
    const open = cinemaChapterOpen(chapterName);
    const n = shots.length;
    const active = shots.filter(s => s.enabled !== false && String(s.text || '').trim()).length;
    const total = shots.filter(s => s.enabled !== false && String(s.text || '').trim()).reduce((sum, shot) => sum + cinemaShotSeconds(shot), 0);
    const director = typeof document !== "undefined" && document.body && document.body.classList.contains("ws-director");
    const body =
      n > 0
        ? (director && globalThis.H3DirectorChains?.sequenceGroups
            ? globalThis.H3DirectorChains.sequenceGroups(shots).map((group) => {
                const linked = group.shots.length > 1;
                const cards = group.shots.map((s) => cinemaShotHtml(s, globalIndexStart + shots.indexOf(s), shots.indexOf(s))).join("");
                if (!linked) return cards;
                return '<section class="director-sequence director-linked-card"><header class="director-linked-head"><span aria-hidden="true">↪</span><strong>' +
                  htmlEsc(directorGroupLabel(group.shots, ensureCinema().shots || [])) +
                  "</strong></header>" + cards +
                  '<button type="button" class="btn-secondary" data-add-continuum-section="' + htmlEsc(group.shots[group.shots.length - 1].id) + '">' +
                  htmlEsc(tt("director.continueAdd")) + "</button></section>";
              }).join("")
            : shots.map((s, i) => cinemaShotHtml(s, globalIndexStart + i, i)).join(""))
        : '<p class="muted cinema-chapter-empty">' + htmlEsc(tt("cinema.chapterEmpty")) + "</p>";
    const tools =
      '<div class="cinema-chapter-tools">' +
      '<button type="button" class="btn-secondary cinema-chapter-add-scene">' +
      htmlEsc(director ? tt("director.newScene") : tt("cinema.addScene")) + '</button>' +
      (director ? '<button type="button" class="btn-secondary" data-director-continue-add>' + htmlEsc(tt("director.continueAdd")) + "</button>" : "") +
      '<button type="button" class="cta cinema-chapter-produce" title="' +
      htmlEsc(tt("film.ws.produceChapter")) +
      '"' + (shots.some((s) => s.enabled !== false && String(s.text || "").trim()) ? '' : ' disabled') + '>' +
      htmlEsc(tt("film.ws.produceChapter")) +
      "</button>" +
      '<button type="button" class="btn-ghost cinema-chapter-json">' +
      htmlEsc(tt("cinema.json")) +
      "</button></div>";
    return (
      '<details class="cinema-chapter"' +
      (open ? " open" : "") +
      ' data-chapter="' +
      htmlEsc(chapterName) +
      '"><summary class="cinema-chapter-sum">' +
      '<span class="cinema-chapter-title">' +
      htmlEsc(cinemaChapterDisplayName(chapterName)) +
      "</span>" +
      '<span class="cinema-chapter-meta muted">' +
      htmlEsc(tf("cinema.chapterSceneCount", { n: String(n) })) +
      (total ? ' · ' + htmlEsc(String(total) + tt('sec')) : '') +
      "</span>" +
      '<button type="button" class="btn-ghost cinema-chapter-del" title="' +
      htmlEsc(tt("cinema.chapterDelete")) +
      '">' +
      htmlEsc(tt("cinema.del")) +
      "</button></summary>" +
      '<div class="cinema-chapter-body">' +
      tools +
      body +
      "</div></details>"
    );
  }

  let cinemaSceneEditId = null;
  $('cinema-shots')?.addEventListener('change', (event) => {
    const field = event.target.closest('[data-director-prompt]');
    if (!field) return;
    const shot = cinemaShotById(field.dataset.directorPrompt);
    if (!shot) return;
    shot.text = field.value.trim();
    delete shot.structured;
    cinemaForceLocalShots = true;
    void saveCinema(true);
  });
  function addDirectorContinuation(anchorId) {
    const c = ensureCinema();
    const index = c.shots.findIndex((s) => s.id === anchorId);
    if (index < 0) return;
    let end = index;
    while (end + 1 < c.shots.length && c.shots[end + 1].mode === "continue") end += 1;
    const source = c.shots[end];
    c.shots.splice(end + 1, 0, {
      id: cinemaId(),
      text: "",
      mode: "continue",
      mode_locked: true,
      chapter: source.chapter,
      scene: source.scene,
      durationSec: source.durationSec || c.duration || 5,
      bindings: [],
      review: "draft",
    });
    cinemaSelectedShotId = c.shots[end + 1].id;
    renderCinemaShots();
    void saveCinema(true);
  }
  document.querySelector('.director-scene-tools')?.addEventListener('click', (event) => {
    if (event.target.closest('[data-director-new-scene]')) {
      openCinemaSceneModal(null, 't2v');
      return;
    }
    if (event.target.closest('[data-director-continue-add]')) addDirectorContinuation(cinemaSelectedShotId);
  });
  $('cinema-shots')?.addEventListener('click', (event) => {
    const continueAdd = event.target.closest('[data-director-continue-add], [data-add-continuum-section]');
    if (continueAdd) {
      addDirectorContinuation(continueAdd.dataset.addContinuumSection || cinemaSelectedShotId);
      return;
    }
  });
  let cinemaSceneEditMode = "t2v";
  let cinemaSceneEditChapter = null;

  function readCinemaSceneForm() {
    const out = emptyCinemaStructured();
    $("cinema-scene-modal")
      ?.querySelectorAll("[data-scene-field]")
      .forEach((el) => {
        const key = el.dataset.sceneField;
        if (!key || !(key in out)) return;
        out[key] = String(el.value || "").trim();
      });
    return out;
  }

  function fillCinemaSceneForm(structured) {
    const s = cleanCinemaStructured(structured);
    $("cinema-scene-modal")
      ?.querySelectorAll("[data-scene-field]")
      .forEach((el) => {
        const key = el.dataset.sceneField;
        if (!key) return;
        el.value = s[key] || (key === "dialogue_lang" ? "auto" : "");
      });
    syncSceneBackdropFields();
    refreshCinemaTimelineEditor({ lazy: true });
  }

  let cinemaTimelineSelected = 0;
  let cinemaTimelineRendered = false;

  function cinemaSceneDurationSec() {
    return Math.max(2, Math.min(15, Number($("cinema-scene-duration")?.value || ensureCinema().duration || 5)));
  }

  function parseCinemaBeatRows(text, duration) {
    const dur = Math.max(1, Number(duration) || 5);
    const rows = [];
    String(text || "")
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)
      .forEach((line) => {
        let m = line.match(/^(\d+(?:[.,]\d+)?)\s*[–\-—to]+\s*(\d+(?:[.,]\d+)?)\s*(?:s(?:ec(?:onds?)?)?)?\s*[|:]?\s*(.+)$/i);
        if (m) {
          rows.push({ start: Number(m[1].replace(",", ".")), end: Number(m[2].replace(",", ".")), body: m[3].trim() });
          return;
        }
        m = line.match(/^(\d+(?:[.,]\d+)?)\s*(?:s(?:ec)?)?\s*[|:]\s*(.+)$/i);
        if (m) {
          const a = Number(m[1].replace(",", "."));
          rows.push({ start: a, end: a + 1, body: m[2].trim() });
        }
      });
    const byStart = new Map();
    rows.forEach((r) => {
      const a = Math.floor(r.start);
      if (a >= 0 && a < dur) byStart.set(a, { start: a, end: a + 1, body: r.body });
    });
    return Array.from({ length: dur }, (_, i) => byStart.get(i) || { start: i, end: i + 1, body: "" });
  }

  function formatCinemaBeatRows(rows) {
    return (rows || [])
      .map((r) => `${r.start}–${r.end} s | ${String(r.body || "").trim()}`)
      .filter((line) => /\|/.test(line))
      .join("\n");
  }

  function syncBeatsFromTimelineGrid() {
    const grid = $("cinema-timeline-grid");
    const ta = $("cinema-scene-beats");
    if (!grid || !ta || grid.hidden) return;
    const rows = [...grid.querySelectorAll(".cinema-timeline-row")].map((row) => ({
      start: Number(row.dataset.start || 0),
      end: Number(row.dataset.end || 1),
      action: row.querySelector("[data-col=action]")?.value || "",
      character: row.querySelector("[data-col=character]")?.value || "",
      camera: row.querySelector("[data-col=camera]")?.value || "",
      env: row.querySelector("[data-col=env]")?.value || "",
      sound: row.querySelector("[data-col=sound]")?.value || "",
    }));
    ta.value = rows
      .map((r) => {
        const bits = [r.action, r.character && `Character: ${r.character}`, r.camera && `Camera: ${r.camera}`, r.env && `Env: ${r.env}`, r.sound && `SFX: ${r.sound}`]
          .filter(Boolean)
          .join(". ");
        return `${r.start}–${r.end} s | ${bits}`;
      })
      .join("\n");
    refreshCinemaScenePreview();
  }

  function refreshCinemaTimelineEditor(opts = {}) {
    const fold = $("cinema-scene-timeline-fold");
    const grid = $("cinema-timeline-grid");
    const ta = $("cinema-scene-beats");
    if (!fold || !grid || !ta) return;
    const open = fold.open || opts.force;
    if (!open && opts.lazy) {
      cinemaTimelineRendered = false;
      grid.hidden = true;
      return;
    }
    const dur = cinemaSceneDurationSec();
    const rows = parseCinemaBeatRows(ta.value, dur);
    const neighbor = cinemaTimelineNeighborSummary();
    const nav = $("cinema-timeline-nav");
    if (nav) {
      nav.hidden = !neighbor;
      nav.textContent = neighbor || "";
    }
    grid.hidden = false;
    grid.replaceChildren();
    const head = document.createElement("div");
    head.className = "cinema-timeline-head";
    [
      ["time", "TIME"],
      ["action", "ACTION"],
      ["character", "CHARACTER"],
      ["camera", "CAMERA"],
      ["env", "ENV"],
      ["sfx", "SFX"],
    ].forEach(([key, fallback]) => {
      const cell = document.createElement("span");
      cell.textContent = tt("scene.editor.col." + key) || fallback;
      head.appendChild(cell);
    });
    grid.appendChild(head);
    rows.forEach((r, i) => {
      const row = document.createElement("div");
      row.className = "cinema-timeline-row" + (i === cinemaTimelineSelected ? " on" : "");
      row.dataset.start = String(r.start);
      row.dataset.end = String(r.end);
      const time = document.createElement("button");
      time.type = "button";
      time.className = "cinema-timeline-time";
      time.textContent = `${r.start}–${r.end}s`;
      time.onclick = () => {
        cinemaTimelineSelected = i;
        $("btn-cinema-timeline-rewrite").disabled = false;
        refreshCinemaTimelineEditor({ force: true });
      };
      row.appendChild(time);
      const parsed = splitBeatBody(r.body);
      ["action", "character", "camera", "env", "sound"].forEach((col) => {
        const input = document.createElement("textarea");
        input.rows = 2;
        input.dataset.col = col;
        input.value = parsed[col] || (col === "action" ? r.body : "");
        input.addEventListener("input", () => syncBeatsFromTimelineGrid());
        row.appendChild(input);
      });
      grid.appendChild(row);
    });
    cinemaTimelineRendered = true;
    const rewriteBtn = $("btn-cinema-timeline-rewrite");
    if (rewriteBtn) rewriteBtn.disabled = cinemaTimelineSelected < 0;
  }

  function splitBeatBody(body) {
    const text = String(body || "");
    const out = { action: text, character: "", camera: "", env: "", sound: "" };
    const cam = text.match(/Camera:\s*([^.|]+)/i);
    const ch = text.match(/Character:\s*([^.|]+)/i);
    const env = text.match(/Env(?:ironment)?:\s*([^.|]+)/i);
    const sfx = text.match(/(?:SFX|Sound):\s*([^.|]+)/i);
    if (cam) out.camera = cam[1].trim();
    if (ch) out.character = ch[1].trim();
    if (env) out.env = env[1].trim();
    if (sfx) out.sound = sfx[1].trim();
    if (cam || ch || env || sfx) {
      out.action = text
        .replace(/Camera:\s*[^.|]+/gi, "")
        .replace(/Character:\s*[^.|]+/gi, "")
        .replace(/Env(?:ironment)?:\s*[^.|]+/gi, "")
        .replace(/(?:SFX|Sound):\s*[^.|]+/gi, "")
        .replace(/\s{2,}/g, " ")
        .replace(/^[\s.]+|[\s.]+$/g, "")
        .trim();
    }
    return out;
  }

  function cinemaTimelineNeighborSummary() {
    if (!cinemaSceneEditId) return "";
    const shots = ensureCinema().shots || [];
    const idx = shots.findIndex((s) => s.id === cinemaSceneEditId);
    if (idx < 0) return "";
    const prev = idx > 0 ? cinemaShotStructured(shots[idx - 1]) : null;
    const next = idx < shots.length - 1 ? cinemaShotStructured(shots[idx + 1]) : null;
    const bits = [];
    if (prev?.ending_frame) bits.push(tt("scene.editor.prevEnd", { frame: prev.ending_frame }) || `Prev end: ${prev.ending_frame}`);
    if (next?.opening_frame) bits.push(tt("scene.editor.nextOpen", { frame: next.opening_frame }) || `Next open: ${next.opening_frame}`);
    return bits.join(" · ");
  }

  async function validateCinemaTimeline(repair) {
    const ta = $("cinema-scene-beats");
    const status = $("cinema-timeline-status");
    const form = readCinemaSceneForm();
    const r = await fetch("/api/cinema/validate-timeline", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        beats: ta?.value || form.beats || "",
        duration: cinemaSceneDurationSec(),
        action: form.action || "",
        opening_frame: form.opening_frame || "",
        ending_frame: form.ending_frame || "",
        mode: $("cinema-scene-type")?.value || "t2v",
        location: form.location || "",
        character: form.character || "",
        important: form.important || "",
        repair: !!repair,
      }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(errDetail(data));
    if (data.repaired && ta) {
      ta.value = data.beats || ta.value;
      refreshCinemaTimelineEditor({ force: true });
      refreshCinemaScenePreview();
    }
    if (status) {
      if (data.ok) status.textContent = tt("scene.editor.timelineOk") || "Timeline OK";
      else status.textContent = (data.errors || []).join(", ") || "Timeline errors";
      if ((data.warnings || []).length) status.textContent += " · " + data.warnings.join(", ");
    }
    return data;
  }

  /** A chroma key screen replaces the set; location text is kept for when it is turned off. */
  function syncSceneBackdropFields() {
    const keyed = !!$("cinema-scene-backdrop")?.value;
    $("cinema-scene-modal")
      ?.querySelectorAll('[data-scene-field="location"], [data-scene-field="reference_environment"]')
      .forEach((el) => {
        el.disabled = keyed;
        el.closest("label")?.classList.toggle("backdrop-muted", keyed);
      });
  }

  function refreshCinemaScenePreview() {
    const preview = $("cinema-scene-preview");
    if (preview) preview.textContent = composeH3Prompt(readCinemaSceneForm());
  }

  function renderSceneAssetSuggestions() {
    const modal=$('cinema-scene-modal');
    if(!modal)return;
    modal._assetSuggestionAbort?.abort(); modal._assetSuggestionAbort=new AbortController();
    let tray=$('cinema-asset-suggestions');
    if(!tray){tray=document.createElement('div');tray.id='cinema-asset-suggestions';tray.className='chips wrap';$('cinema-scene-character')?.parentElement.after(tray);}
    const c=ensureCinema();
    const assets=['characters','locations','vehicles','creatures'].flatMap(key=>(c[key] || []).map(a=>({name:a.name,kind:key}))).filter(a=>a.name);
    let target=$('cinema-scene-character');
    const fields=[...modal.querySelectorAll('textarea[data-scene-field]')];
    const draw=()=>{
      const token=(target.value || '').slice(0,target.selectionStart ?? target.value.length).split(/[,\n]/).pop().trim().toLowerCase();
      const matching=assets.filter(a=>!token || a.name.toLowerCase().includes(token));
      tray.replaceChildren();
      for(const asset of (matching.length ? matching : assets)){
        const button=document.createElement('button');button.type='button';button.className='chip';button.textContent=asset.name;
        button.onmousedown=e=>e.preventDefault();
        button.onclick=()=>{
          const end=target.selectionStart ?? target.value.length;
          const tail=target.value.slice(0,end).split(/[,\n]/).pop();
          const replace=target.dataset.sceneField==='character' || (tail.trim() && asset.name.toLowerCase().startsWith(tail.trim().toLowerCase()));
          const start=replace ? end-tail.length : end;
          target.setRangeText((start && replace?' ':'')+asset.name+(target.dataset.sceneField==='character'?', ': ' '),start,target.selectionEnd ?? end,'end');
          target.dispatchEvent(new Event('input',{bubbles:true}));target.focus();
        };
        tray.appendChild(button);
      }
    };
    fields.forEach(field=>{field.onfocus=()=>{target=field;draw();};field.addEventListener('input',draw,{signal: (modal._assetSuggestionAbort ||= new AbortController()).signal});});
    draw();
  }

  function openCinemaSceneModal(shotId, mode) {
    const modal = $("cinema-scene-modal");
    if (!modal) return;
    cinemaSceneEditId = shotId || null;
    cinemaSceneEditChapter = null;
    cinemaSceneEditMode =
      cinemaStudioMode() === "seamless"
        ? "t2v"
        : mode === "continue"
          ? "continue"
          : "t2v";
    const shot = shotId ? cinemaShotById(shotId) : null;
    if (shot) {
      cinemaSceneEditMode = shot.mode === "continue" ? "continue" : "t2v";
      const structured = cinemaShotStructured(shot);
      if (cinemaHasAuthorFields(structured)) {
        if (!structured.character) {
          structured.character = cinemaShotCalls(shot.text || structured.action).join(", ");
        }
        fillCinemaSceneForm(structured);
        const rawS = cleanCinemaStructured(shot.structured);
        const dumped =
          /integrated[_\s]+multimodal[_\s]+description/i.test(rawS.action || shot.text || "") &&
          !Object.keys(rawS).some((k) => k !== "action" && k !== "dialogue_lang" && rawS[k]);
        if (!cinemaHasAuthorFields(rawS) || dumped) shot.structured = structured;
      } else if (shot.text) {
        const seeded = emptyCinemaStructured();
        seeded.action = shot.text;
        fillCinemaSceneForm(seeded);
      } else {
        fillCinemaSceneForm(emptyCinemaStructured());
      }
      const type = $("cinema-scene-type");
      if (type) type.value = cinemaSceneEditMode;
      const duration = $("cinema-scene-duration");
      if (duration) duration.value = String(Math.max(1, Number(shot.durationSec || shot.duration || ensureCinema().duration || 5)));
    } else {
      const draft = ($("cinema-shot-draft")?.value || "").trim();
      const seeded = emptyCinemaStructured();
      if (draft) seeded.action = draft;
      fillCinemaSceneForm(seeded);
      const type = $("cinema-scene-type");
      if (type) type.value = cinemaSceneEditMode;
      const duration = $("cinema-scene-duration");
      if (duration) duration.value = String(ensureCinema().duration || 5);
    }
    refreshCinemaScenePreview();
    renderSceneAssetSuggestions();
    cinemaTimelineSelected = 0;
    cinemaTimelineRendered = false;
    refreshCinemaTimelineEditor({ lazy: true });
    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
    $("cinema-scene-title")?.focus();
  }

  function closeCinemaSceneModal() {
    const modal = $("cinema-scene-modal");
    cinemaSceneEditId = null;
    modal?.classList.add("hidden");
    modal?.setAttribute("aria-hidden", "true");
  }

  function saveCinemaSceneModal() {
    const structured = readCinemaSceneForm();
    const composed = composeH3Prompt(structured);
    const hasBody = Object.keys(structured).some(
      (k) => k !== "dialogue_lang" && structured[k]
    );
    if (!hasBody && !composed) {
      toast(tt("cinema.needShotText"));
      return;
    }
    const c = ensureCinema();
    const type = $("cinema-scene-type")?.value;
    cinemaSceneEditMode = type === "continue" ? "continue" : "t2v";
    const durationSec = Math.max(2, Math.min(15, Number($("cinema-scene-duration")?.value || c.duration || 5)));
    cinemaForceLocalShots = true;
    const text = composed || structured.action || "";
    if (cinemaSceneEditId) {
      const shot = cinemaShotById(cinemaSceneEditId);
      if (!shot) return;
      shot.structured = structured;
      shot.text = text;
      shot.durationSec = durationSec;
      // Keep the JSON section's declared type even when the overall project
      // is a seamless package; it is still needed if the section is later
      // produced on its own.
      shot.mode = cinemaSceneEditMode;
      shot.mode_locked = true;
    } else {
      const chapter = cinemaSceneEditChapter || cinemaActiveChapter();
      c.shots.push({
        id: cinemaId(),
        text,
        mode: cinemaSceneEditMode,
        mode_locked: true,
        structured,
        durationSec,
        chapter,
      });
      setCinemaChapterOpen(chapter, true);
      const draft = $("cinema-shot-draft");
      if (draft) draft.value = "";
    }
    closeCinemaSceneModal();
    renderCinemaShots();
    renderCinema();
    void saveCinema(true);
    scheduleCinemaPreview();
  }

  function addCinemaShot(mode) {
    openCinemaSceneModal(null, mode);
  }

  /** New empty chapter fold under the last one — always backed by a placeholder scene. */
  function addEmptyCinemaChapter() {
    const c = ensureCinema();
    const list = cinemaChapterList();
    const name = nextCinemaChapterName(list);
    cinemaForceLocalShots = true;
    cinemaForceLocalChapters = true;
    c.shots = Array.isArray(c.shots) ? c.shots : [];
    // Placeholder scene anchors the chapter so it cannot vanish when chapters[] is dropped
    c.shots.push({
      id: cinemaId(),
      text: "",
      mode: "t2v",
      chapter: name,
      structured: emptyCinemaStructured(),
      enabled: true,
    });
    c.chapters = list.concat([name]);
    list.forEach((ch) => setCinemaChapterOpen(ch, false));
    setCinemaChapterOpen(name, true);
    // Render chapter list only — avoid renderCinema() → preview-save race wiping it
    renderCinemaShots();
    const card = document.querySelector(
      `#cinema-shots .cinema-chapter[data-chapter="${CSS.escape(name)}"]`
    );
    card?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    toast(tt("cinema.chapterAdded"));
    void saveCinema(true).then(() => {
      cinemaForceLocalChapters = true;
      const cur = ensureCinema();
      if (!(cur.chapters || []).includes(name)) {
        cur.chapters = cinemaChapterList();
        if (!cur.chapters.includes(name)) cur.chapters.push(name);
      }
      setCinemaChapterOpen(name, true);
      renderCinemaShots();
      document
        .querySelector(`#cinema-shots .cinema-chapter[data-chapter="${CSS.escape(name)}"]`)
        ?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
  }

  /** Add an empty scene into the active (open) chapter. */
  function addEmptyCinemaScene(mode) {
    const c = ensureCinema();
    cinemaForceLocalShots = true;
    const chapter = cinemaActiveChapter();
    const id = cinemaId();
    c.shots = c.shots || [];
    c.shots.push({
      id,
      text: "",
      mode: mode === "continue" ? "continue" : "t2v",
      chapter,
      structured: emptyCinemaStructured(),
    });
    c.chapters = cinemaChapterList();
    setCinemaChapterOpen(chapter, true);
    renderCinemaShots();
    renderCinema();
    void saveCinema(true);
    const card = document.querySelector(
      `#cinema-shots .cinema-shot[data-id="${CSS.escape(id)}"]`
    );
    card?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    toast(tt("cinema.sceneAdded"));
  }

  function deleteCinemaChapter(chapterName) {
    const name = String(chapterName || "").trim();
    if (!name) return;
    if (!tConfirm("cinema.chapterDeleteConfirm")) return;
    const c = ensureCinema();
    cinemaForceLocalShots = true;
    c.shots = (c.shots || []).filter((s) => cinemaChapterOf(s) !== name);
    c.chapters = (c.chapters || []).filter((ch) => ch !== name);
    try { sessionStorage.removeItem(chapterFoldKey(name)); } catch {}
    if (state.cinemaChapterOpen) delete state.cinemaChapterOpen[chapterFoldKey(name)];
    cinemaChapterList();
    renderCinemaShots();
    renderCinema();
    void saveCinema(true);
  }

  function cinemaShotById(id) {
    return (ensureCinema().shots || []).find((s) => s.id === id);
  }

  function renderCinemaPills() {
    const host = $("cinema-pills");
    if (!host) return;
    const c = ensureCinema();
    syncCinemaMusicWorkflow();
    const keys = ["purpose", "look", "camera", "palette", "lighting", "era", "style"];
    if (host.querySelector(".film-pill.open")) {
      host.querySelectorAll(".film-pill").forEach((pill) => {
        const key = pill.dataset.setup;
        const val = (c.setup && c.setup[key]) || "auto";
        const valueEl = pill.querySelector(".film-pill-value");
        if (valueEl) valueEl.textContent = cinemaSetupValueLabel(key, val);
        pill.querySelectorAll(".film-pill-option").forEach((opt) => {
          opt.classList.toggle("on", opt.dataset.id === val);
        });
      });
      return;
    }
    host.innerHTML = keys
      .map((key) => filmPillHtml(key, (c.setup && c.setup[key]) || "auto"))
      .join("");
  }

  function syncCinemaMusicWorkflow() {
    const bar = $("director-music");
    const home = $("director-music-home");
    const slot = $("cinema-music-slot");
    const panel = document.querySelector("#view-cinema .cinema-panel");
    const cinemaOpen = !!$("view-cinema") && !$("view-cinema").classList.contains("hidden");
    const isMusicVideo = (ensureCinema().setup?.purpose || "") === "music_video";
    if (!bar || !home || !slot) return;
    panel?.classList.toggle("is-music-video", cinemaOpen && isMusicVideo);
    if (cinemaOpen && isMusicVideo) {
      slot.classList.remove("hidden");
      slot.appendChild(bar);
      bar.classList.remove("hidden");
      updateMusicMetaUi();
      return;
    }
    home.appendChild(bar);
    slot.classList.add("hidden");
  }

  function renderCinemaKnobs() {
    const c = ensureCinema();
    const grouping = $('cinema-continuum-grouping');
    if (grouping && document.activeElement !== grouping) grouping.value = c.continuum_grouping || 'cuts';
    $('cinema-continuum-grouping-wrap')?.classList.toggle('hidden', cinemaStudioMode() !== 'seamless');
    const dur = $("cinema-duration");
    if (dur && document.activeElement !== dur) dur.value = String(c.duration || 5);
    syncFilmModeSummary();
    const steps = $("cinema-steps");
    if (steps && document.activeElement !== steps) steps.value = String(c.steps || 20);
    const seed = $("cinema-seed");
    const lock = $("cinema-seed-lock");
    if (lock) lock.checked = !!c.seed_lock;
    document.querySelectorAll("#cinema-image-provider [data-image-provider]").forEach((btn) => {
      const on = btn.dataset.imageProvider === normalizeCinemaImageProvider(c.image_provider);
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", String(on));
    });
    const methodHint = $("cinema-image-provider-status");
    if (methodHint) {
      methodHint.textContent = tt("cinema.methodHint." + cinemaImageProductionMethod());
      methodHint.closest(".cinema-image-provider")?.setAttribute("title", methodHint.textContent);
    }
    if (seed && document.activeElement !== seed && !lock?.checked) {
      seed.value = String(c.seed != null && c.seed !== "" ? c.seed : -1);
    }
    const q = normalizeQuality(c.quality || "736");
    const st = Number(c.steps || 20);
    const speed = $("cinema-speed-chips");
    if (speed) {
      speed.querySelectorAll("button").forEach((btn) => {
        const on =
          btn.dataset.speed === "draft"
            ? (q === "352" || q === "480") && st <= 12
            : (q === "736" || q === "768") && st >= 18;
        btn.classList.toggle("on", on);
      });
    }
    const hint = $("cinema-prod-hint");
    if (hint) {
      const spec = ($("cinema-lora-select") ? state.loraCatalog || [] : []).find(
        (x) => x.id === $("cinema-lora-select")?.value
      );
      const graphs = spec && spec.file ? (spec.graphs || ["fl2va", "ref2va"]).join("+") : "";
      const vram =
        q === "1088" || q === "768"
          ? tt("quality.vramHigh")
          : q === "352" || q === "480"
            ? tt("quality.vramLow")
            : tt("quality.vramMid");
      hint.textContent = graphs
        ? tf("cinema.prodHintLora", { graphs, vram, q, st })
        : tf("cinema.prodHint", { vram, q, st });
    }
    const chips = $("cinema-quality-chips");
    if (chips) {
      chips.querySelectorAll("button").forEach((btn) => {
        const on = normalizeQuality(btn.dataset.quality) === q;
        btn.classList.toggle("on", on);
        btn.textContent = qualityChipLabel(btn.dataset.quality, state.aspect || "16:9");
        if (on) {
          const current = $("cinema-quality-current");
          if (current) current.textContent = btn.textContent;
        }
      });
    }
  }

  function cinemaAudio() {
    const c = ensureCinema();
    c.audio = c.audio || {};
    if (!c.audio.mode) c.audio.mode = "film";
    return c.audio;
  }

  function renderCinemaAudio() {
    const audio = cinemaAudio();
    const host = $("cinema-audio-mode");
    if (host) {
      host.querySelectorAll("[data-audio]").forEach((btn) => {
        btn.classList.toggle("on", btn.dataset.audio === audio.mode);
      });
    }
    const name = $("cinema-score-name");
    if (name) {
      name.textContent = audio.score_name
        ? audio.score_name
        : tt("cinema.scoreNone");
    }
      const remove = $("btn-cinema-score-remove");
      if (remove) remove.classList.toggle("hidden", !audio.score_id);
    const concat = $("btn-cinema-concat");
    if (concat) {
      const n = finishedClipsForMerge().length;
      concat.classList.remove("hidden");
      concat.disabled = n < 2;
      concat.title = n < 2 ? tt("merge.needTwo") : tt("merge.openPicker");
    }
    syncMergeToolbar();
    const mux = $("btn-cinema-mux");
    if (mux) {
      const ready = Boolean(audio.score_id && audio.last_batch);
      mux.classList.toggle("hidden", !audio.score_id);
      mux.disabled = !ready;
      mux.textContent = ready
        ? tt("cinema.mux")
        : audio.score_id
          ? tt("cinema.muxWait")
          : tt("cinema.mux");
    }
    const final = $("cinema-final-link");
    if (final) {
      if (audio.last_batch) {
        final.href = "/api/cinema/final/" + encodeURIComponent(audio.last_batch);
        final.classList.remove("hidden");
      } else {
        final.classList.add("hidden");
      }
    }
  }

  const directorPromptHeights = new Map();
  function renderCinemaShots() {
    const host = $("cinema-shots");
    if (!host) return;
    const c = ensureCinema();
    const shots = c.shots || [];
    const produce = $("btn-cinema-produce");
    if (produce) produce.disabled = !shots.some((s) => s.enabled !== false && String(s.text || "").trim());
    const chapters = cinemaChapterList();
    const byChapter = new Map(chapters.map((name) => [name, []]));
    shots.forEach((s) => {
      const ch = cinemaChapterOf(s);
      if (!byChapter.has(ch)) byChapter.set(ch, []);
      byChapter.get(ch).push(s);
    });
    let global = 0;
    const parts = [];
    for (const [name, list] of byChapter) {
      parts.push(cinemaChapterHtml(name, list, global));
      global += list.length;
    }
    // A native textarea resize writes its height inline. Keep it across queue refreshes.
    const promptKey = (field) => JSON.stringify([host.dataset.promptFilm, field.closest(".cinema-shot")?.dataset.id]);
    host.querySelectorAll("textarea.director-shot-prompt").forEach((field) => {
      if (field.style.height) directorPromptHeights.set(promptKey(field), field.style.height);
    });
    host.dataset.promptFilm = c.film_id || "";
    const parkedAdvanced = host.querySelector('.v2-setup-menu[data-v2-kind="advanced"]');
    const knobs = document.querySelector(".cinema-setup-bar .cinema-knobs");
    if (parkedAdvanced && knobs) knobs.append(parkedAdvanced);
    host.innerHTML = parts.join("");
    host.querySelectorAll("textarea.director-shot-prompt").forEach((field) => {
      const height = directorPromptHeights.get(promptKey(field));
      if (height) field.style.height = height;
    });
    if (document.body.classList.contains("ws-director") && !host.querySelector("#cinema-seamless-toggle")) {
      host.insertAdjacentHTML("afterbegin", directorContinuumHtml());
    }
    if (document.body.classList.contains("ws-director")) fillDirectorCompiledPrompts();
    if (filmWorkspace) renderFilmWorkspace();
  }

  async function fillDirectorCompiledPrompts() {
    const nodes = document.querySelectorAll("[data-compiled-prompt]");
    if (!nodes.length) return;
    const filmId = ensureCinema().film_id;
    let preview = null;
    try {
      preview = await fetch("/api/cinema/preview").then((r) => r.json());
    } catch {
      preview = null;
    }
    if (ensureCinema().film_id !== filmId) return;
    const rows = (preview && (preview.shots || preview.prompts)) || [];
    nodes.forEach((node) => {
      const id = node.getAttribute("data-compiled-prompt");
      const shot = cinemaShotById(id);
      const row = rows.find((item) => item && (item.id === id || item.shot_id === id));
      const text = String((row && (row.prompt || row.text || row.production_prompt)) || shot?.production_prompt || "").trim();
      if (text) node.textContent = text;
    });
  }

  const sceneAssetReferences = null;
  let filmWorkspace = null;
  let cinemaSelectedShotId = "";
  let directorPlayerHome = null;
  let directorProdHome = null;
  let cinemaLeaveSave = null;
  let planReview = null;
  let filmSaveStatus = "saved";
  let filmNavList = [];
  function renderFilmWorkspace() {
    if (!planReview && window.createPlanReview) {
      planReview = window.createPlanReview({
        get: () => ({...ensureCinema(), active_lora_names: (collectLoraPayload().lora_name || '').split('|').filter(Boolean)}), toast,
        save: async () => { if ((await saveCinema(true)) === false) throw Error(tt('review.saveFailed')); },
        replace: data => { abortCinemaSaves(); cinemaSaveGen++; state.cinema = data; renderCinema(); },
        lock: locked => { const view=$('view-cinema'); if(view)view.inert=locked; },
      });
    }
    planReview?.render();
    if (!window.createFilmWorkspace) return;
    if (!filmWorkspace) {
      filmWorkspace = window.createFilmWorkspace({
        get: ensureCinema,
        jobs: () => state.jobs || [],
        gallery: () => state.galleryItems || [],
        toast,
        saveStatus: () => (filmSaveStatus === "saved" || filmSaveStatus === "Kaydedildi") ? tt("film.ws.saved") : filmSaveStatus,
        films: () => filmNavList,
        switchFilm: async (id) => {
          if (!id || id === ensureCinema().film_id) return;
          await cinemaFilmAction("switch", id);
          await fillCinemaFilms();
          toast(tt("cinema.filmSwitched") || "Film switched");
        },
        openLibrary: () => {
          toast(tt("cinema.libSoon") || "Asset library opens in a separate panel in this build.");
        },
        saveAllToLibrary: async () => {
          toast(tt("cinema.libSoon") || "Library transfer is not wired yet.");
        },
        save: async () => {
          renderCinemaShots();
          if ((await saveCinema(true)) === false) {
            throw new Error(tt("ui.saveFailed"));
          }
        },
        activeId: () => cinemaSelectedShotId,
        select: (id, { passive = false } = {}) => {
          const changed = cinemaSelectedShotId !== String(id || "");
          if (!changed && document.querySelector("#cinema-shots .cinema-shot.is-selected")) {
            if (!passive) revealDirectorShotChapter(id);
            return;
          }
          cinemaSelectedShotId = String(id || "");
          const reveal = !passive || cinemaChapterOpen(cinemaChapterOf(cinemaShotById(id) || {}), true);
          if (reveal) revealDirectorShotChapter(id);
          highlightDirectorAssets(cinemaShotById(id));
          document.querySelectorAll("#cinema-shots .cinema-shot").forEach((card) => {
            card.classList.toggle("is-selected", card.dataset.id === cinemaSelectedShotId);
          });
          const card = document.querySelector(`#cinema-shots .cinema-shot[data-id="${CSS.escape(String(id))}"]`);
          if (reveal) card?.scrollIntoView({ block: "nearest" });
          if (!cinemaTypingShots()) renderCinemaShots();
          if (reveal) document.querySelector("#cinema-shots .cinema-shot.is-selected .director-shot-prompt")?.scrollIntoView({ block: "nearest" });
        },
        highlight: (shot) => highlightDirectorAssets(shot),
        filter: (chapter) => {
          const director = document.body.classList.contains("ws-director");
          document.querySelectorAll("#cinema-shots .cinema-shot").forEach((el) => {
            const s = cinemaShotById(el.dataset.id);
            el.hidden = !director && !!s && cinemaChapterOf(s) !== chapter;
          });
          document.querySelectorAll("#cinema-shots .cinema-chapter").forEach((chapterEl) => {
            if (director) chapterEl.hidden = false;
          });
        },
        produce: async (selected) => {
          if (Array.isArray(selected) && selected.length) {
            await produceCinema({ shots: selected });
          } else {
            await produceCinema({ chapter: cinemaActiveChapter() });
          }
        },
        produceTakes: async (shot, count) => {
          const n = Math.max(1, Math.min(3, Number(count) || 1));
          const cine = ensureCinema();
          cine.take_count = n;
          const shots = cine.shots || [];
          const index = shots.findIndex((item) => item.id === shot.id);
          let start = Math.max(0, index);
          while (start > 0 && shots[start] && shots[start].mode === "continue") start -= 1;
          let end = start;
          while (end + 1 < shots.length && shots[end + 1].mode === "continue") end += 1;
          await produceCinema({ shots: shots.slice(start, end + 1) });
          toast(tf("film.ws.takesQueued", { n: String(n) }));
        },
        concatChapter: async () => {
          const cine = ensureCinema();
          const chapter = cinemaActiveChapter();
          const shots = (cine.shots || []).filter((s) => cinemaChapterOf(s) === chapter && String(s.text || "").trim());
          if (shots.length < 2) throw new Error(tt("film.ws.concatNeed"));
          let gallery = state.galleryItems || [];
          if (!gallery.length) {
            try {
              const data = await fetch("/api/gallery").then((r) => r.json());
              gallery = data.items || [];
            } catch {
              gallery = [];
            }
          }
          const ids = [];
          const seenJobs = new Set();
          for (let i = 0; i < shots.length; i++) {
            const shot = shots[i];
            const seen = new Set();
            const done = [];
            for (const job of [...(state.jobs || []), ...gallery]) {
              const covers = job && (job.shot_id === shot.id || (job.continuum_scene_ids || []).includes(shot.id));
              if (!job || !job.id || seen.has(job.id) || !covers) continue;
              if (job.status && job.status !== "done") continue;
              seen.add(job.id);
              done.push(job);
            }
            const chosen = done.find((job) => job.id === shot.selected_job) || done[0];
            if (!chosen) throw new Error(tf("film.ws.concatMissing", { n: String(i + 1) }));
            if (seenJobs.has(chosen.id)) continue;
            seenJobs.add(chosen.id);
            ids.push(chosen.id);
          }
          const r = await fetch("/api/cinema/concat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ job_ids: ids, color_match: true, level_audio: true }),
          });
          const data = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error(errDetail(data));
          toast(tt("film.ws.concatOk"));
          if (data.final_url) window.open(data.final_url, "_blank");
        },
        approve: async () => {
          throw new Error(tt("ui.reviewUnavailable"));
        },
        importFilm: async () => {
          throw new Error(tt("ui.markdownUnavailable"));
        },
      });
    }
    filmWorkspace.render();
  }

  function syncCinemaShotJobs() {
    const host = $("cinema-shots");
    if (!host) return;
    if (!cinemaTypingShots()) {
      renderCinemaShots();
      return;
    }
    if (filmWorkspace) filmWorkspace.render();
    host.querySelectorAll(".cinema-shot").forEach((card, i) => {
      const meta = cinemaShotJobMeta(card.dataset.id, i);
      let badge = card.querySelector(".cinema-shot-job");
      if (!meta.label) {
        if (badge) badge.remove();
        return;
      }
      if (!badge) {
        badge = document.createElement("span");
        const head = card.querySelector(".cinema-shot-head");
        const del = card.querySelector(".cinema-shot-del");
        if (head && del) head.insertBefore(badge, del);
        else if (head) head.appendChild(badge);
      }
      badge.className = "cinema-shot-job" + meta.cls;
      badge.textContent = meta.label;
    });
  }

  function cinemaAssetCardsRoot(kind) {
    const meta = typeof cinemaKindMeta === "function" ? cinemaKindMeta(kind) : null;
    if (meta?.host) return $(meta.host);
    return kind === "character" ? $("cinema-chars") : $("cinema-locs");
  }

  function cinemaAssetCardsTyping(kind) {
    const root = cinemaAssetCardsRoot(kind);
    const active = document.activeElement;
    return !!(
      root &&
      active &&
      root.contains(active) &&
      active.matches("input:not([type=file]):not([type=button]), textarea, select")
    );
  }

  function renderCinemaAssetCards(kind, opts) {
    const force = !!(opts && opts.force);
    const meta = typeof cinemaKindMeta === "function" ? cinemaKindMeta(kind) : null;
    const key = meta?.key || (kind === "character" ? "characters" : "locations");
    const root = cinemaAssetCardsRoot(kind);
    if (!root) return;
    const items = ensureCinema()[key] || [];
    const domCount = root.querySelectorAll(".cinema-card").length;
    if (!force && cinemaAssetCardsTyping(kind) && domCount === items.length) return;
    root.innerHTML = items.map((x) => cinemaCardHtml(x, kind)).join("");
  }

  function renderCinema() {
    const c = hydrateCinemaStructuredShots(ensureCinema());
    if ($("cinema-title") && document.activeElement !== $("cinema-title")) {
      $("cinema-title").value = c.title || "";
    }
    if ($("cinema-role-script") && document.activeElement !== $("cinema-role-script")) {
      $("cinema-role-script").value = c.role_script || "";
    }
    renderCinemaPills();
    renderCinemaKnobs();
    renderCinemaAudio();
    if (globalThis.H3FilmRules) {
      globalThis.H3FilmRules.fillRules(c);
      globalThis.H3FilmRules.bind(() => ensureCinema(), () => saveCinema(true));
    }
    if (globalThis.H3DirectorPhase2) {
      globalThis.H3DirectorPhase2.fill(c);
      globalThis.H3DirectorPhase2.bind(() => ensureCinema(), () => saveCinema(true));
    }
    if (globalThis.H3DirectorPhase3) globalThis.H3DirectorPhase3.bind();
    renderCinemaAssetCards("character");
    renderCinemaAssetCards("creature");
    renderCinemaAssetCards("vehicle");
    renderCinemaAssetCards("location");
    if (typeof renderCinemaLibrary === "function") {
      try {
        renderCinemaLibrary("character");
        renderCinemaLibrary("creature");
        renderCinemaLibrary("vehicle");
        renderCinemaLibrary("location");
      } catch {
        /* ignore until library hosts exist */
      }
    }
    if (
      $("cinema-shots") &&
      document.activeElement &&
      $("cinema-shots").contains(document.activeElement)
    ) {
      /* keep typing */
    } else {
      renderCinemaShots();
    }
    const nC = (c.characters || []).length;
    const nL = (c.locations || []).length;
    const nS = (c.shots || []).filter((s) => (s.text || "").trim()).length;
    syncCinemaStudioMode();
    if ($("cinema-hint") && cinemaStudioMode() === "assets") {
      $("cinema-hint").textContent =
        nC || nL || nS
          ? tf("cinema.hintCounts", { c: nC, l: nL, s: nS })
          : tt("cinema.hintAssets");
    }
    syncCinemaFold();
    scheduleCinemaPreview();
  }

  let cinemaPreviewTimer = 0;
  function scheduleCinemaPreview() {
    clearTimeout(cinemaPreviewTimer);
    cinemaPreviewTimer = setTimeout(() => void refreshCinemaPreview(), 450);
  }

  async function fillCinemaFilms() {
    const sel = $("cinema-film-select");
    if (!sel) return;
    try {
      const data = await fetch("/api/cinema/films").then((r) => r.json());
      const films = data.films || [];
      filmNavList = films.map((f) => ({
        id: f.id,
        title: f.title || f.id,
        meta: f.meta || "",
      }));
      const active = ensureCinema().film_id || data.active || "";
      sel.innerHTML = films
        .map((f) => {
          const on = f.id === active ? " selected" : "";
          return (
            '<option value="' +
            htmlEsc(f.id) +
            '"' +
            on +
            ">" +
            htmlEsc(f.title || f.id) +
            "</option>"
          );
        })
        .join("");
      if (!films.length) {
        sel.innerHTML = '<option value="">—</option>';
      }
      if (filmWorkspace) renderFilmWorkspace();
    } catch {
      /* ignore */
    }
  }

  async function refreshCinemaPreview() {
    const pre = $("cinema-preview-text");
    if (!pre) return;
    if (cinemaTypingShots() || cinemaTypingIn("cinema-role-script")) return;
    try {
      await saveCinema(true);
      const data = await fetch("/api/cinema/preview").then((r) => r.json());
      const shots = data.shots || [];
      if (!shots.length) {
        pre.textContent = tt("cinema.previewEmpty");
        return;
      }
      const bits = [];
      if (data.look) bits.push("LOOK\n" + data.look);
      shots.forEach((s, i) => {
        const calls = (s.calls || []).join(", ");
        bits.push(
          "SHOT " +
            (i + 1) +
            (calls ? " · " + calls : "") +
            (s.refs ? " · " + s.refs + " still" : "") +
            "\n" +
            (s.prompt || "")
        );
      });
      pre.textContent = bits.join("\n\n---\n\n");
    } catch {
      /* ignore */
    }
  }

  function applyCinemaSpeed(kind) {
    const c = ensureCinema();
    if (kind === "draft") {
      c.quality = "480";
      c.steps = DRAFT_LORA_STEPS;
      c.duration = Number($("cinema-duration")?.value) || c.duration || 5;
    } else {
      c.quality = "736";
      c.steps = 20;
    }
    if ($("steps")) $("steps").value = String(c.steps);
    setQuality(c.quality);
    prepareDraftLora(kind);
    renderCinemaKnobs();
    void saveCinema(true);
    toast(kind === "draft" ? tt("cinema.draftToast") : tt("cinema.finalToast"));
  }

  async function cinemaFilmAction(action, id) {
    cinemaLoadGen += 1;
    abortCinemaSaves();
    const r = await fetch("/api/cinema/films", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, id: id || "" }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(errDetail(data));
    const base = emptyCinema();
    state.cinema = {
      ...base,
      ...data,
      setup: { ...base.setup, ...(data.setup || {}) },
      audio: { ...base.audio, ...(data.audio || {}) },
    };
    renderCinema();
    await fillCinemaFilms();
    if(state.loraCatalog?.length) fillLoraSelect();
    void refreshCinemaPreview();
  }

  const CINEMA_FOLD_KEY = "h3-cinema-fold";

  function cinemaFoldState() {
    let stored = {};
    try {
      stored = JSON.parse(localStorage.getItem(CINEMA_FOLD_KEY) || "{}") || {};
    } catch {
      stored = {};
    }
    return {
      characters: stored.characters !== false,
      creatures: stored.creatures !== false,
      vehicles: stored.vehicles !== false,
      locations: stored.locations !== false,
    };
  }

  function setCinemaFold(key, open) {
    const next = cinemaFoldState();
    next[key] = !!open;
    try {
      localStorage.setItem(CINEMA_FOLD_KEY, JSON.stringify(next));
    } catch {
      /* ignore */
    }
    syncCinemaFold();
  }

  function cinemaFoldSummaryHtml(items, emptyLabel) {
    const chips = (items || [])
      .map((x) => (x.name || "").trim() || tt("cinema.untitled"))
      .map((name) => '<span class="cinema-fold-chip">' + htmlEsc(name) + "</span>");
    if (!chips.length) {
      return '<span class="muted">' + htmlEsc(emptyLabel) + "</span>";
    }
    return chips.join("");
  }

  function syncCinemaFold() {
    const fold = cinemaFoldState();
    const c = ensureCinema();
    const characters = state.cinemaLibraryView ? cinemaLibraryEntries("character") : (c.characters || []);
    const creatures = state.cinemaLibraryView ? cinemaLibraryEntries("creature") : (c.creatures || []);
    const vehicles = state.cinemaLibraryView ? cinemaLibraryEntries("vehicle") : (c.vehicles || []);
    const locations = state.cinemaLibraryView ? cinemaLibraryEntries("location") : (c.locations || []);
    const nC = characters.length;
    const nCr = creatures.length;
    const nV = vehicles.length;
    const nL = locations.length;
    if ($("cinema-char-count")) $("cinema-char-count").textContent = String(nC);
    if ($("cinema-creature-count")) $("cinema-creature-count").textContent = String(nCr);
    if ($("cinema-vehicle-count")) $("cinema-vehicle-count").textContent = String(nV);
    if ($("cinema-loc-count")) $("cinema-loc-count").textContent = String(nL);
    if ($("cinema-char-summary")) {
      $("cinema-char-summary").innerHTML = cinemaFoldSummaryHtml(
        characters,
        tt("cinema.noChars")
      );
    }
    if ($("cinema-creature-summary")) {
      $("cinema-creature-summary").innerHTML = cinemaFoldSummaryHtml(
        creatures,
        tt("cinema.noCreatures") || "No creatures"
      );
    }
    if ($("cinema-vehicle-summary")) {
      $("cinema-vehicle-summary").innerHTML = cinemaFoldSummaryHtml(
        vehicles,
        tt("cinema.noVehicles") || "No vehicles"
      );
    }
    if ($("cinema-loc-summary")) {
      $("cinema-loc-summary").innerHTML = cinemaFoldSummaryHtml(locations, tt("cinema.noLocs"));
    }
    document.querySelectorAll(".cinema-stack[data-fold]").forEach((stack) => {
      const key = stack.dataset.fold;
      const open = fold[key] !== false;
      stack.classList.toggle("is-collapsed", !open);
      const btn = stack.querySelector(".cinema-fold-toggle");
      if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  function cinemaItem(kind, id) {
    const key = cinemaKindMeta(kind).key;
    const aid = String(id || "").trim();
    return (state.cinema[key] || []).find((x) => String(x.id || "") === aid);
  }

  async function deleteCinemaAsset(kind, id) {
    const aid = String(id || "").trim();
    if (!aid) return;
    if (!tConfirm("confirm.deleteCard")) return;
    clearTimeout(cinemaPreviewTimer);
    cinemaSaveGen += 1;
    abortCinemaSaves();
    const assetKey = `${kind}:${aid}`;
    cinemaAssetVersions.set(assetKey, (cinemaAssetVersions.get(assetKey) || 0) + 1);
    const key = cinemaKindMeta(kind).key;
    const c = ensureCinema();
    const removedName = String((cinemaItem(kind, aid) || {}).name || "").trim();
    if (kind === "character" && String(state.selectedCharacter?.id || "") === aid) {
      closeCinemaCharacterModal();
    }
    c[key] = (c[key] || []).filter((x) => String(x.id || "") !== aid);
    renderCinemaAssetCards(kind, { force: true });
    renderCinema();
    clearTimeout(cinemaPreviewTimer);
    const path =
      kind === "character"
        ? `/api/cinema/character/${encodeURIComponent(aid)}`
        : kind === "creature"
          ? `/api/cinema/creature/${encodeURIComponent(aid)}`
          : kind === "vehicle"
            ? `/api/cinema/vehicle/${encodeURIComponent(aid)}`
            : `/api/cinema/location/${encodeURIComponent(aid)}`;
    try {
      const r = await fetch(path, { method: "DELETE" });
      const data = await r.json().catch(() => ({}));
      // 404 = already gone on disk; still lock the filtered local list via PUT
      if (!r.ok && r.status !== 404) throw new Error(errDetail(data) || (window.h3Lang?.() !== "tr" ? "Could not delete" : "silinemedi"));
      // Persist filtered cards so a late saveCinema/PATCH cannot resurrect them
      await saveCinema(true);
      if ((cinemaAssetVersions.get(assetKey) || 0) > 0) {
        cinemaAssetVersions.delete(assetKey);
      }
      if (removedName) scrubDirectorBriefName(removedName);
      toast(kind === "character" ? tt("cinema.charDeleted") : tt("cinema.locDeleted"));
    } catch (e) {
      if ((cinemaAssetVersions.get(assetKey) || 0) > 0) {
        cinemaAssetVersions.delete(assetKey);
      }
      toast(String(e.message || e));
      await loadCinema();
    }
  }

  function cinemaStudioMode() {
    return state.cinemaStudioMode === "assets" ? "assets" : "seamless";
  }

  function readCinemaStudioMode() {
    try {
      const s = localStorage.getItem("h3-cinema-mode");
      if (s === "assets" || s === "seamless") return s;
    } catch {
      /* ignore */
    }
    return "seamless";
  }

  function setCinemaStudioMode(mode, { persist = true } = {}) {
    state.cinemaStudioMode = mode === "assets" ? "assets" : "seamless";
    state.filmMode = state.cinemaStudioMode === "seamless";
    if (state.cinema) state.cinema.studio_mode = state.cinemaStudioMode;
    if (persist) {
      try {
        localStorage.setItem("h3-cinema-mode", state.cinemaStudioMode);
      } catch {
        /* ignore */
      }
    }
    syncCinemaStudioMode();
    if ($("view-cinema") && !$("view-cinema").classList.contains("hidden")) {
      renderCinemaShots();
    }
  }

  document.addEventListener("h3-video-workflows", () => syncCinemaStudioMode());

  function syncCinemaStudioMode() {
    const mode = cinemaStudioMode();
    const panel = document.querySelector("#view-cinema .cinema-panel");
    panel?.classList.toggle("is-mode-seamless", mode === "seamless");
    panel?.classList.toggle("is-mode-assets", mode === "assets");
    const seamToggle = $("cinema-seamless-toggle");
    if (seamToggle) {
      seamToggle.checked = mode === "seamless";
      const seamState = seamToggle.parentElement?.querySelector("span");
      if (seamState) seamState.textContent = mode === "seamless" ? "ON" : "OFF";
    }
    const continuumReady = globalThis.isDirectorContinuumReady?.() ?? !!state.multishot;
    const seam = $("cinema-seamless");
    if (seam) {
      if (mode === "seamless") {
        seam.checked = continuumReady;
        seam.disabled = !continuumReady;
      } else {
        seam.checked = false;
        seam.disabled = true;
      }
    }
    const modeHint = $("cinema-mode-hint");
    if (modeHint) {
      modeHint.textContent = mode === "seamless" ? "" : tt("cinema.modeAssetsHint");
      modeHint.classList.toggle("hidden", !modeHint.textContent);
    }
    const hint = $("cinema-hint");
    if (hint) {
      hint.textContent = mode === "seamless" ? tt("cinema.hintSeamless") : tt("cinema.hintAssets");
    }
    const addCont = $("btn-cinema-add-cont");
    if (addCont) addCont.classList.toggle("hidden", mode === "seamless");
    const addT2v = $("btn-cinema-add-t2v");
    if (addT2v) addT2v.textContent = mode === "seamless" ? tt("cinema.addShot") : tt("cinema.addT2v");
  }
  window.syncCinemaStudioMode = syncCinemaStudioMode;

  async function openStoryMemory() {
    const dialog = $("story-memory"), status = $("memory-status"), save = $("memory-save");
    const keys = ["rules", "events", "knowledge", "threads"];
    const fields = keys.map(key => $("memory-" + key));
    const filmId = ensureCinema().film_id;
    if (!filmId) { toast(tt("memory.noFilm")); return; }
    const url = "/api/cinema/story-memory";
    const readNotes = () => Object.fromEntries(keys.map((key,i) => [key, fields[i].value]));
    let original = "", revision;
    const changed = () => original && JSON.stringify(readNotes()) !== original;
    dialog.oncancel = event => {
      if (save.dataset.busy || (changed() && !confirm(tt("memory.discard")))) event.preventDefault();
    };
    $("memory-close").onclick = () => {
      if (!save.dataset.busy && (!changed() || confirm(tt("memory.discard")))) dialog.close();
    };
    save.disabled = true;
    fields.forEach(field => { field.value = ""; field.disabled = true; });
    $("memory-film").textContent = "";
    $("memory-scenes").replaceChildren();
    const search = $("memory-search");
    search.value = "";
    search.oninput = null;
    status.textContent = "…";
    dialog.showModal();
    const request = async (suffix, options) => {
      const response = await fetch(url + suffix, options);
      if (!response.ok) throw Error(response.status === 409 ? tt(errDetail(await response.json())) : tt("memory.error"));
      return response.json();
    };
    const load = new AbortController();
    dialog.onclose = () => load.abort();
    try {
      const data = await request("?film_id=" + encodeURIComponent(filmId), {signal:load.signal});
      if (load.signal.aborted) return;
      if (ensureCinema().film_id !== data.film_id) throw Error(tt("aiDirector.filmChanged"));
      $("memory-film").textContent = data.title || filmId;
      fields.forEach((field,i) => { field.value = data[keys[i]]; field.disabled = false; });
      original = JSON.stringify(readNotes());
      revision = data.revision;
      search.oninput = () => {
        const target = $("memory-scenes");
        target.replaceChildren();
        for (const row of data.board) {
          const line = [row.chapter, row.scene, "#" + row.number, tt(row.approved ? "memory.approved" : "memory.draft"), row.text].filter(Boolean).join(" · ");
          if (!line.toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase())) continue;
          const p = document.createElement("p");
          p.textContent = line;
          target.append(p);
        }
      };
      search.oninput();
      status.textContent = "";
      save.disabled = false;
    } catch (error) { if (!load.signal.aborted) status.textContent = error.message; return; }
    fields.forEach(field => field.oninput = () => { status.textContent = ""; });
    save.onclick = async () => {
      const notes = readNotes();
      save.dataset.busy = "1";
      save.disabled = true;
      status.textContent = "…";
      try {
        if (ensureCinema().film_id !== filmId) throw Error(tt("aiDirector.filmChanged"));
        const result = await request("", {method:"PUT", headers:{"Content-Type":"application/json"},
          body:JSON.stringify({...notes, film_id:filmId, revision})});
        original = JSON.stringify(notes);
        revision = result.revision;
        status.textContent = changed() ? "" : tt("memory.saved");
      } catch (error) { status.textContent = error.message; }
      finally { delete save.dataset.busy; save.disabled = false; }
    };
  }

  let cinemaAiBusy = false;
  function syncCinemaAiCount() {
    const clip = Number($("cinema-duration")?.value || ensureCinema().duration || 5);
    const total = Number($("cinema-ai-total")?.value || 60);
    const count = Math.ceil(total / clip);
    $("cinema-ai-total").min = String(clip);
    $("cinema-ai-total").max = String(40 * clip);
    $("cinema-ai-count").textContent = tf(cinemaStudioMode() === "seamless" ? "aiDirector.countContinuum" : "aiDirector.count", {count, clip, total:count * clip});
  }
  async function planCinemaWithDirector() {
    const modal = $("cinema-ai-modal");
    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
    const story = $("cinema-ai-story");
    if (!story.value.trim()) story.value = ensureCinema().role_script || "";
    if (ensureCinema().setup?.purpose === "handmade") $("cinema-ai-total").value = "30";
    $("cinema-ai-status").textContent = "";
    syncCinemaAiCount();
    story.focus();
  }
  function closeCinemaAiDirector() {
    if (cinemaAiBusy) return;
    $("cinema-ai-modal").classList.add("hidden");
    $("cinema-ai-modal").setAttribute("aria-hidden", "true");
    $("btn-cinema-plan")?.focus();
  }
  async function generateCinemaAiPlan() {
    if (cinemaAiBusy) return;
    const story = $("cinema-ai-story").value.trim();
    const status = $("cinema-ai-status");
    if (!story) { status.textContent = tt("aiDirector.needStory"); return; }
    const clip = Number($("cinema-duration")?.value || ensureCinema().duration || 5);
    const total = Number($("cinema-ai-total").value);
    const count = Math.ceil(total / clip);
    if (!Number.isFinite(total) || total < clip || count < 1 || count > 40) {
      status.textContent = tt("aiDirector.invalidDuration"); return;
    }
    cinemaAiBusy = true;
    const controls = ["btn-cinema-ai-generate", "btn-cinema-ai-close", "cinema-ai-story", "cinema-ai-total"];
    controls.forEach(id => $(id).disabled = true);
    status.textContent = tt("aiDirector.planning");
    try {
      if (!await saveCinema(true)) throw Error(tt("ui.saveFailed"));
      const filmId = ensureCinema().film_id;
      const response = await fetch("/api/cinema/ai-plan", {method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({story, shot_count:count, film_id:filmId, continuum:cinemaStudioMode() === "seamless", ui_lang:window.h3Lang?.() || "tr", model:$("director-model")?.value || null})});
      const plan = await response.json();
      if (!response.ok) throw Error(tt(errDetail(plan)));
      if (ensureCinema().film_id !== filmId) throw Error(tt("aiDirector.filmChanged"));
      status.textContent = tt("aiDirector.applying");
      const applied = await fetch("/api/cinema/import-json", {method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({payload:plan.payload, mode:"merge", chapter:plan.chapter, expected_film_id:filmId,
          new_film:false, save_to_library:false, generate_sheets:false, keep_stills:true, redo_characters:false})});
      const result = await applied.json();
      if (!applied.ok) throw Error(tt(errDetail(result)));
      await applyCinemaJsonResult(result);
      cinemaAiBusy = false;
      closeCinemaAiDirector();
      const hint = $("cinema-prod-hint");
      if (hint) hint.textContent = tf("aiDirector.ready", {count:plan.shot_count});
    } catch (error) { status.textContent = error.message; }
    finally {
      cinemaAiBusy = false;
      controls.forEach(id => $(id).disabled = false);
    }
  }

function cinemaKindMeta(kind) {
    const k = String(kind || "character").toLowerCase();
    if (k === "location") {
      return {
        kind: "location",
        key: "locations",
        host: "cinema-locs",
        libHost: "cinema-loc-library",
        api: "/api/cinema/location",
        fold: "locations",
      };
    }
    if (k === "creature") {
      return {
        kind: "creature",
        key: "creatures",
        host: "cinema-creatures",
        libHost: "cinema-creature-library",
        api: "/api/cinema/creature",
        fold: "creatures",
      };
    }
    if (k === "vehicle") {
      return {
        kind: "vehicle",
        key: "vehicles",
        host: "cinema-vehicles",
        libHost: "cinema-vehicle-library",
        api: "/api/cinema/vehicle",
        fold: "vehicles",
      };
    }
    return {
      kind: "character",
      key: "characters",
      host: "cinema-chars",
      libHost: "cinema-char-library",
      api: "/api/cinema/character",
      fold: "characters",
    };
  }

function filmHasStillCards() {
    const c = ensureCinema();
    return ["characters", "creatures", "vehicles", "locations"].some((key) =>
      (c[key] || []).some((a) => cinemaAssetImages(a).length || (a.name || "").trim())
    );
  }

function setCinemaAssetTab(kind, tab, skipLibraryLoad = false) {
    const k = cinemaKindMeta(kind).kind;
    const t = tab === "create" ? "create" : tab === "library" ? "library" : "list";
    document.querySelectorAll(`.cinema-asset-tabs[data-asset-kind="${k}"] .chip`).forEach((btn) => {
      btn.classList.toggle("on", btn.dataset.assetTab === t);
    });
    document.querySelectorAll(`.cinema-asset-tab-panel[data-asset-kind="${k}"]`).forEach((panel) => {
      panel.classList.toggle("hidden", panel.dataset.assetPanel !== t);
    });
    if (t === "library" && !skipLibraryLoad) void loadCinemaLibrary();
  }

  let cinemaLibraryModal = null;
  let cinemaLibraryDetail = null;
  let cinemaLibraryKind = "character";
  let cinemaLibraryQuery = "";
function setCinemaLibraryView(open) {
    if (!cinemaLibraryModal) {
      cinemaLibraryModal = document.createElement("dialog");
      cinemaLibraryModal.className = "cinema-library-modal cinema-library-browser";
      cinemaLibraryModal.setAttribute("aria-labelledby", "cinema-library-modal-title");
      cinemaLibraryModal.innerHTML = '<header><h2 id="cinema-library-modal-title"></h2>' +
        '<button type="button" class="btn-ghost cinema-library-close">×</button></header>' +
        '<div class="cinema-library-toolbar"><div class="chips cinema-library-kinds" role="group"></div>' +
        '<input type="search" class="cinema-library-search" /></div>' +
        '<div class="cinema-library-gallery gallery-grid"></div>';
      document.body.append(cinemaLibraryModal);
      cinemaLibraryModal.querySelector(".cinema-library-close").onclick = () => setCinemaLibraryView(false);
      cinemaLibraryModal.querySelector(".cinema-library-search").addEventListener("input", event => {
        cinemaLibraryQuery = event.target.value;
        renderCinemaLibraryBrowser();
      });
      cinemaLibraryModal.addEventListener("click", event => {
        const kind = event.target.closest("[data-library-kind]");
        if (kind) {
          cinemaLibraryKind = kind.dataset.libraryKind;
          renderCinemaLibraryBrowser();
          return;
        }
        const card = event.target.closest(".cinema-lib-open");
        if (card) openCinemaLibraryDetail(card.dataset.kind, card.dataset.id);
      });
      cinemaLibraryModal.addEventListener("cancel", event => {event.preventDefault();setCinemaLibraryView(false);});
      cinemaLibraryModal.addEventListener("close", () => {if(state.cinemaLibraryView)setCinemaLibraryView(false);});
      cinemaLibraryModal.addEventListener("click", event => {
        const rect=cinemaLibraryModal.getBoundingClientRect();
        if(event.target===cinemaLibraryModal && (event.clientX<rect.left || event.clientX>rect.right || event.clientY<rect.top || event.clientY>rect.bottom))setCinemaLibraryView(false);
      });
    }
    if (cinemaLibraryModal) {
      cinemaLibraryModal.querySelector("h2").textContent = tt("cinema.sharedLibrary");
      cinemaLibraryModal.querySelector(".cinema-library-close").setAttribute("aria-label", tt("cinema.libraryClose"));
      const search = cinemaLibraryModal.querySelector(".cinema-library-search");
      search.placeholder = tt("cinema.librarySearch");
      search.setAttribute("aria-label", tt("cinema.librarySearch"));
      search.value = cinemaLibraryQuery;
      if(open){renderCinemaLibraryBrowser();if(!cinemaLibraryModal.open)cinemaLibraryModal.showModal();}
      else{cinemaLibraryDetail?.close();if(cinemaLibraryModal.open)cinemaLibraryModal.close();}
    }

    state.cinemaLibraryView = !!open;
    document.querySelector("#view-cinema .cinema-panel")?.classList.toggle("is-library-view", !!open);
    const btn = $("btn-cinema-library-toggle");
    const label = $("cinema-library-toggle-label");
    btn?.setAttribute("aria-pressed", open ? "true" : "false");
    btn?.classList.toggle("is-open", !!open);
    if (label) label.textContent = tt(open ? "cinema.backToFilmCards" : "cinema.tabLibrary");
    if (open) void loadCinemaLibrary();
  }

  function renderCinemaLibraryBrowser() {
    if (!cinemaLibraryModal) return;
    const kinds = {character: "cinema.chars", creature: "cinema.creatures",
      vehicle: "cinema.vehicles", location: "cinema.locs"};
    cinemaLibraryModal.querySelector(".cinema-library-kinds").innerHTML = Object.entries(kinds).map(([kind, label]) =>
      '<button type="button" class="chip' + (kind === cinemaLibraryKind ? ' on' : '') +
      '" data-library-kind="' + kind + '" aria-pressed="' + (kind === cinemaLibraryKind) + '">' +
      htmlEsc(tt(label)) + '<span class="cinema-library-count">' + cinemaLibraryEntries(kind).length + '</span></button>').join("");
    const query = cinemaLibraryQuery.trim().toLocaleLowerCase();
    const items = cinemaLibraryEntries(cinemaLibraryKind)
      .filter(item => !query || String(item.name || "").toLocaleLowerCase().includes(query))
      .sort((a, b) => String(a.name || "").localeCompare(String(b.name || ""), uiLang(), {numeric:true}));
    cinemaLibraryModal.querySelector(".cinema-library-gallery").innerHTML = items.length
      ? items.map(item => cinemaLibraryCardHtml(item, cinemaLibraryKind)).join("")
      : '<p class="muted cinema-library-empty">' + htmlEsc(tt(query ? "cinema.libraryNoMatch" : "cinema.libEmpty")) + '</p>';
  }

  function openCinemaLibraryDetail(kind, id) {
    const item = cinemaLibraryEntries(kind).find(item => String(item.id) === String(id));
    if (!item) return;
    if (!cinemaLibraryDetail) {
      cinemaLibraryDetail = document.createElement("dialog");
      cinemaLibraryDetail.className = "cinema-library-detail";
      document.body.append(cinemaLibraryDetail);
      cinemaLibraryDetail.addEventListener("click", event => {
        if (event.target.closest(".cinema-library-detail-close")) {cinemaLibraryDetail.close();return;}
        const action = event.target.closest(".cinema-lib-pull, .cinema-lib-save, .cinema-lib-del");
        if (!action) return;
        if (action.classList.contains("cinema-lib-del") && !tConfirm("confirm.deleteCard")) return;
        action.disabled = true;
        const {kind, id} = cinemaLibraryDetail.dataset;
        void (async () => {
          try {
            if (action.classList.contains("cinema-lib-pull")) await pullCinemaLibraryAsset(kind, id);
            else if (action.classList.contains("cinema-lib-save")) await saveCinemaAssetToLibrary(kind, id);
            else {
              const r = await fetch('/api/cinema/library/' + encodeURIComponent(kind) + '/' + encodeURIComponent(id), {method:'DELETE'});
              const data = await r.json().catch(() => ({}));
              if (!r.ok) throw Error(errDetail(data));
              toast(tt("cinema.libDeleted"));
            }
            cinemaLibraryDetail.close();
            await loadCinemaLibrary();
          } catch (error) {toast(String(error.message || error));}
          finally {action.disabled = false;}
        })();
      });
    }
    cinemaLibraryDetail.dataset.kind = kind;
    cinemaLibraryDetail.dataset.id = id;
    const images = cinemaAssetImages(item);
    const thumb = cinemaLibraryThumbnail(item, kind);
    const name = item.name || tt("cinema.untitled");
    cinemaLibraryDetail.innerHTML = '<header><h2 id="cinema-library-detail-title">' + htmlEsc(name) + '</h2>' +
      '<button type="button" class="btn-ghost cinema-library-detail-close" aria-label="' + htmlEsc(tt("cinema.libraryDetailClose")) + '">×</button></header>' +
      '<div class="cinema-library-detail-content">' + (thumb ? '<img class="cinema-library-detail-image" src="' +
      htmlEsc(thumb.url || cinemaRefUrl(thumb.file)) + '" alt="' + htmlEsc(name) + '" />' : '') +
      '<div><p class="cinema-library-description">' + htmlEsc(item.notes || tt("cinema.libraryNoDescription")) + '</p>' +
      (item.voice ? '<p class="cinema-library-description"><b>' + htmlEsc(tt("cinema.voice")) + '</b><br>' + htmlEsc(item.voice) + '</p>' : '') +
      (images.length > 1 ? '<div class="cinema-library-detail-views">' + images.map(im =>
        '<button type="button" class="btn-ghost" data-library-preview="' + htmlEsc(im.url || cinemaRefUrl(im.file)) + '"><img src="' +
        htmlEsc(im.url || cinemaRefUrl(im.file)) + '" alt="' + htmlEsc(im.name || name) + '" /></button>').join('') + '</div>' : '') +
      '<div class="row-btns">' + (item._fromFilmOnly
        ? '<button type="button" class="cta cinema-lib-save">' + htmlEsc(tt("cinema.saveToLibrary")) + '</button>'
        : '<button type="button" class="cta cinema-lib-pull">' + htmlEsc(tt("cinema.pullLib")) + '</button>' +
          '<button type="button" class="btn-ghost cinema-lib-del">' + htmlEsc(tt("cinema.del")) + '</button>') +
      '</div></div></div>';
    cinemaLibraryDetail.setAttribute("aria-labelledby", "cinema-library-detail-title");
    cinemaLibraryDetail.querySelectorAll("[data-library-preview]").forEach(button => button.onclick = () => {
      cinemaLibraryDetail.querySelector(".cinema-library-detail-image").src = button.dataset.libraryPreview;
    });
    if (!cinemaLibraryDetail.open) cinemaLibraryDetail.showModal();
  }

function cinemaSheetRefUi(kind) {
    const k = cinemaKindMeta(kind).kind;
    if (k === "location") {
      return {
        key: "location",
        preview: "cinema-loc-ref-preview",
        name: "cinema-loc-ref-name",
        clear: "btn-cinema-loc-ref-clear",
        file: "cinema-loc-ref-file",
        readyKey: "cinema.sheetPlaceReady",
      };
    }
    if (k === "creature") {
      return {
        key: "creature",
        preview: "cinema-creature-ref-preview",
        name: "cinema-creature-ref-name",
        clear: "btn-cinema-creature-ref-clear",
        file: "cinema-creature-ref-file",
        readyKey: "cinema.sheetCreatureReady",
      };
    }
    if (k === "vehicle") {
      return {
        key: "vehicle",
        preview: "cinema-vehicle-ref-preview",
        name: "cinema-vehicle-ref-name",
        clear: "btn-cinema-vehicle-ref-clear",
        file: "cinema-vehicle-ref-file",
        readyKey: "cinema.sheetVehicleReady",
      };
    }
    return {
      key: "character",
      preview: "cinema-char-face-preview",
      name: "cinema-char-face-name",
      clear: "btn-cinema-char-face-clear",
      file: "cinema-char-face-file",
      readyKey: "cinema.sheetFaceReady",
    };
  }


function renderCinemaSheetRefPreview(kind) {
    const ui = cinemaSheetRefUi(kind);
    const item = state.cinemaSheetRefs[ui.key];
    const preview = $(ui.preview);
    const nameEl = $(ui.name);
    const clearBtn = $(ui.clear);
    if (preview) {
      if (item && item.url) {
        preview.classList.remove("hidden");
        if (preview.tagName === "IMG") {
          preview.src = item.url;
        } else {
          preview.innerHTML = '<img src="' + item.url + '" alt="ref" />';
        }
      } else {
        preview.classList.add("hidden");
        if (preview.tagName === "IMG") preview.removeAttribute("src");
        else preview.innerHTML = "";
      }
    }
    if (nameEl) {
      nameEl.textContent = item
        ? item.filename || item.name || tt("pick.ready") || "Ready"
        : tt("pick.none") || "None selected";
      nameEl.classList.toggle("has-file", !!item);
    }
    clearBtn?.classList.toggle("hidden", !item);
  }

async function clearCinemaSheetRef(kind) {
    const ui = cinemaSheetRefUi(kind);
    const item = state.cinemaSheetRefs[ui.key];
    if (item) {
      try {
        await deleteUploadedMedia(item);
      } catch {
        /* ignore */
      }
    }
    state.cinemaSheetRefs[ui.key] = null;
    const input = $(ui.file);
    if (input) input.value = "";
    clearFilePickLabel(input);
    renderCinemaSheetRefPreview(ui.key);
  }

  async function generateCinemaSheet(kind) {
    const meta = cinemaKindMeta(kind);
    const ids =
      meta.kind === "location"
        ? {
            name: "cinema-loc-create-name",
            notes: "cinema-loc-create-notes",
            status: "cinema-loc-create-status",
            btn: "btn-cinema-create-loc",
            needKey: "cinema.sheetNeedLocName",
          }
        : meta.kind === "creature"
          ? {
              name: "cinema-creature-create-name",
              notes: "cinema-creature-create-notes",
              status: "cinema-creature-create-status",
              btn: "btn-cinema-create-creature",
              needKey: "cinema.sheetNeedCreatureName",
            }
          : meta.kind === "vehicle"
            ? {
                name: "cinema-vehicle-create-name",
                notes: "cinema-vehicle-create-notes",
                status: "cinema-vehicle-create-status",
                btn: "btn-cinema-create-vehicle",
                needKey: "cinema.sheetNeedVehicleName",
              }
            : {
                name: "cinema-char-create-name",
                notes: "cinema-char-create-notes",
                status: "cinema-char-create-status",
                btn: "btn-cinema-create-char",
                needKey: "cinema.sheetNeedCharName",
              };
    const nameEl = $(ids.name);
    const notesEl = $(ids.notes);
    const statusEl = $(ids.status);
    const btn = $(ids.btn);
    const name = (nameEl?.value || "").trim();
    const notes = (notesEl?.value || "").trim();
    if (!name) {
      toast(tt(ids.needKey));
      return;
    }
    if (btn) btn.disabled = true;
    startImageStudioQueuePoll();
    if (statusEl) statusEl.textContent = tt("cinema.sheetQueuing");
    try {
      const cine = ensureCinema();
      const setup = cine.setup || {};
      const style =
        state.projectStyle ||
        (setup.style && setup.style !== "auto" ? setup.style : null) ||
        null;
      const quality = normalizeQuality(
        cine.quality || state.quality || "736"
      );
      const steps =
        Number($("cinema-steps")?.value) ||
        Number($("steps")?.value) ||
        Number(cine.steps) ||
        18;
      const duration =
        Number($("cinema-duration")?.value) ||
        Number(cine.duration) ||
        Number(state.duration) ||
        5;
      const sheetRef = state.cinemaSheetRefs[meta.kind];
      const payload = {
        kind: meta.kind,
        name,
        notes,
        style,
        duration,
        quality,
        steps,
        aspect: state.aspect || "16:9",
        image_provider: normalizeCinemaImageProvider(cine.image_provider),
      };
      if (sheetRef?.name) {
        payload.ref_image = sheetRef.name;
        payload.ref_images = [sheetRef.name];
      }
      payload.production_method = cinemaImageProductionMethod();
      const r = await fetch("/api/cinema/generate-sheet", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      const asset = data.asset;
      if (asset && asset.id) {
        const c = ensureCinema();
        const list = Array.isArray(c[meta.key]) ? c[meta.key].slice() : [];
        const i = list.findIndex((x) => String(x.id) === String(asset.id));
        if (i >= 0) list[i] = { ...list[i], ...asset };
        else list.push(asset);
        c[meta.key] = list;
      }
      setCinemaAssetTab(meta.kind, "list");
      setCinemaFold(meta.fold, true);
      renderCinema();
      state.prodLane = "director";
      setProdLane("director");
      await refreshJobs();
      if (statusEl) {
        statusEl.textContent = tf("cinema.sheetQueued", { name, id: String(data.job?.id || "").slice(0, 8) });
      }
      toast(tf("cinema.sheetQueuedToast", { name }));
    } catch (e) {
      if (statusEl) statusEl.textContent = String(e.message || e);
      toast(String(e.message || e));
    } finally {
      stopImageStudioQueuePoll();
      if (btn) btn.disabled = false;
    }
  }

async function loadCinemaLibrary() {
    try {
      const response = await fetch("/api/cinema/library/sync", {method:"POST"});
      if (!response.ok) throw Error("Shared library unavailable");
      const result = await response.json();
      const data = result.library || result;
      state.cinemaLibrary = {
        characters: Array.isArray(data.characters) ? data.characters : [],
        locations: Array.isArray(data.locations) ? data.locations : [],
        creatures: Array.isArray(data.creatures) ? data.creatures : [],
        vehicles: Array.isArray(data.vehicles) ? data.vehicles : [],
      };
    } catch {
      state.cinemaLibrary = state.cinemaLibrary || {
        characters: [],
        locations: [],
        creatures: [],
        vehicles: [],
      };
    }
    renderCinemaLibrary("character");
    renderCinemaLibrary("creature");
    renderCinemaLibrary("vehicle");
    renderCinemaLibrary("location");
    if (state.cinemaLibraryView) syncCinemaFold();
  }

  function cinemaLibraryThumbnail(item, kind) {
    const images = cinemaAssetImages(item);
    if (kind !== "character") return images[0];
    return images.find(image => /portrait|headshot|face/i.test([image.file, image.name, image.role, image.reference_role].filter(Boolean).join(" ")))
      || images.find(image => image.file === item.image) || images[0];
  }

function cinemaLibraryCardHtml(item, kind) {
    const thumb = cinemaLibraryThumbnail(item, kind);
    const name = item.name || tt("cinema.untitled");
    const bodyPreview = kind === "character" && thumb && !/portrait|headshot|face/i.test([thumb.file, thumb.name, thumb.role, thumb.reference_role].filter(Boolean).join(" "));
    return '<button type="button" class="gallery-card cinema-lib-card cinema-lib-open" data-id="' + htmlEsc(item.id) +
      '" data-kind="' + htmlEsc(kind) + '" aria-label="' + htmlEsc(name) + '">' +
      (thumb ? '<span class="cinema-lib-picture' + (bodyPreview ? ' is-body-preview' : '') + '"><img class="cinema-lib-thumb" src="' + htmlEsc(thumb.url || cinemaRefUrl(thumb.file)) + '" alt="" loading="lazy" /></span>'
        : '<span class="cinema-lib-thumb is-empty" aria-hidden="true">' + htmlEsc(name.slice(0, 1).toLocaleUpperCase()) + '</span>') +
      '<span class="cinema-lib-name">' + htmlEsc(name) + '</span></button>';
  }

function cinemaLibraryEntries(kind) {
    const meta = cinemaKindMeta(kind);
    const filmItems = ensureCinema()[meta.key] || [];
    const inFilm = new Set(
      filmItems.flatMap((x) =>
        [String(x.library_id || ""), String(x.id || "")].filter(Boolean)
      )
    );
    const savedItems = (state.cinemaLibrary && state.cinemaLibrary[meta.key]) || [];
    const items = savedItems.map((x) => ({
      ...x,
      _inFilm:
        inFilm.has(String(x.id || "")) ||
        inFilm.has(String(x.library_id || "")),
    }));
    return items;
  }

function renderCinemaLibrary(kind) {
    const meta = cinemaKindMeta(kind);
    const root = $(meta.libHost);
    if (state.cinemaLibraryView && cinemaLibraryKind === meta.kind) renderCinemaLibraryBrowser();
    if (!root) return;
    const items = cinemaLibraryEntries(kind);
    if (!items.length) {
      root.innerHTML =
        '<p class="muted cinema-lib-empty">' + htmlEsc(tt("cinema.libEmpty")) + "</p>";
      return;
    }
    root.innerHTML = items.map((x) => cinemaLibraryCardHtml(x, meta.kind)).join("");
  }

async function saveAllCinemaAssetsToLibrary() {
    const c = ensureCinema();
    let n = 0;
    for (const kind of ["character", "creature", "vehicle", "location"]) {
      const meta = cinemaKindMeta(kind);
      for (const asset of c[meta.key] || []) {
        if (!asset?.id) continue;
        try {
          await saveCinemaAssetToLibrary(meta.kind, asset.id, { quiet: true });
          n += 1;
        } catch {
          /* keep going */
        }
      }
    }
    await loadCinemaLibrary();
    toast(tf("cinema.savedAllLib", { n: String(n) }));
    return n;
  }

function openCinemaAssetLibrary() {
    const grid = document.querySelector("#view-cinema .cinema-grid");
    if (grid) grid.scrollIntoView({ behavior: "smooth", block: "nearest" });
    setCinemaLibraryView(true);
  }

async function saveCinemaAssetToLibrary(kind, assetId, opts) {
    const meta = cinemaKindMeta(kind);
    const r = await fetch("/api/cinema/library/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: meta.kind, asset_id: assetId }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(errDetail(data));
    if (data.library) {
      state.cinemaLibrary = state.cinemaLibrary || {
        characters: [],
        locations: [],
        creatures: [],
        vehicles: [],
      };
      state.cinemaLibrary.characters =
        data.library.characters || state.cinemaLibrary.characters;
      state.cinemaLibrary.locations =
        data.library.locations || state.cinemaLibrary.locations;
      state.cinemaLibrary.creatures =
        data.library.creatures || state.cinemaLibrary.creatures;
      state.cinemaLibrary.vehicles =
        data.library.vehicles || state.cinemaLibrary.vehicles;
    } else {
      await loadCinemaLibrary();
    }
    renderCinemaLibrary(meta.kind);
    if (state.cinemaLibraryView) syncCinemaFold();
    if (!opts?.quiet) toast(tf("cinema.savedLib", { name: data.asset?.name || "" }));
    return data.asset;
  }

async function pullCinemaLibraryAsset(kind, libraryId) {
    const meta = cinemaKindMeta(kind);
    const r = await fetch("/api/cinema/library/pull", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: meta.kind, library_id: libraryId }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(errDetail(data));
    if (data.cinema) {
      const base = emptyCinema();
      state.cinema = {
        ...base,
        ...data.cinema,
        setup: { ...base.setup, ...(data.cinema.setup || {}) },
        audio: { ...base.audio, ...(data.cinema.audio || {}) },
        characters: data.cinema.characters || [],
        locations: data.cinema.locations || [],
        creatures: data.cinema.creatures || [],
        vehicles: data.cinema.vehicles || [],
      };
      state.cinemaLoaded = true;
    } else {
      await loadCinema();
    }
    if (!state.cinemaLibraryView) {
      setCinemaAssetTab(meta.kind, "library");
      setCinemaFold(meta.fold, true);
    }
    renderCinema();
    if (filmWorkspace) filmWorkspace.render();
    toast(tf("cinema.pulledLib", { name: data.asset?.name || "" }));
  }


  async function openCinemaStudio() {
    if (state.studioWorkspace !== "director") {
      state.studioWorkspace = "director";
      document.body.classList.add("ws-director");
      document.body.classList.remove("ws-scene", "ws-motion", "ws-game", "ws-music", "ws-audio");
      $("view-studio")?.classList.remove("hidden");
      $("view-music-video")?.classList.add("hidden");
      $("view-influencer")?.classList.add("hidden");
      $("view-audio-sync")?.classList.add("hidden");
      $("music-video-result")?.pause();
      $("music-video-source")?.pause();
      $("music-video-original")?.pause();
      document.querySelectorAll("#workspace-switch .chip[data-ws]").forEach((btn) => {
        const on = btn.dataset.ws === "director";
        btn.classList.toggle("on", on);
        btn.setAttribute("aria-selected", on ? "true" : "false");
      });
      $("panel-workspace-director")?.classList.add("hidden");
      $("panel-workspace-scene")?.classList.add("hidden");
      $("panel-workspace-game")?.classList.add("hidden");
      refreshStudioWorkspaceChrome();
      setProdLane("director");
    }
    $("view-gallery")?.classList.add("hidden");
    $("view-settings")?.classList.add("hidden");
    $("view-support")?.classList.add("hidden");
    setDirectorLlmOpen(false);
    setDirectorOpen(false);
    state.cinemaDirector = true;
    state.cinemaStudioMode = readCinemaStudioMode();
    state.filmMode = state.cinemaStudioMode === "seamless";
    $("view-cinema")?.classList.remove("hidden");
    document.body.classList.add("cinema-dock-open");
    mountDirectorBoard();
    if (cinemaLeaveSave) {
      try { await cinemaLeaveSave; } catch { /* keep the local draft if the save failed */ }
      cinemaLeaveSave = null;
    }
    if (!state.loraCatalog || !state.loraCatalog.length) {
      try {
        await loadLoras();
      } catch {
        /* ignore */
      }
    }
    await loadCinema();
    void loadCinemaLibrary();
    syncCinemaStudioMode();
    renderFilmWorkspace();
  }

  function closeCinemaStudio() {
    if(state.cinemaLibraryView)setCinemaLibraryView(false);
    flushCinemaFields();
    unmountDirectorBoard();
    $("view-cinema")?.classList.add("hidden");
    document.body.classList.remove("cinema-dock-open");
    state.cinemaDirector = false;
    syncCinemaMusicWorkflow();
    if (filmWorkspace && typeof filmWorkspace.releasePlayer === "function") filmWorkspace.releasePlayer();
    cinemaLeaveSave = saveCinema(true);
  }

  async function addCinemaAsset(kind, fields = {}) {
    const meta = typeof cinemaKindMeta === "function" ? cinemaKindMeta(kind) : null;
    const path = meta?.api || "/api/cinema/character";
    const key = meta?.key || "characters";
    const fold = meta?.fold || "characters";
    setCinemaFold(fold, true);
    clearTimeout(cinemaPreviewTimer);
    cinemaSaveGen += 1;
    abortCinemaSaves();
    // Flush any pending local deletes to disk before creating a new card
    try {
      await saveCinema(true);
    } catch {
      /* continue — create may still work */
    }
    try {
      const r = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: "", trigger: "", ...fields }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      const c = ensureCinema();
      const list = Array.isArray(c[key]) ? c[key].slice() : [];
      if (data && data.id) {
        const i = list.findIndex((x) => String(x.id || "") === String(data.id));
        if (i >= 0) list[i] = data;
        else list.push(data);
        c[key] = list;
      }
      setCinemaFold(fold, true);
      renderCinemaAssetCards(kind, { force: true });
      renderCinema();
      const hostSel = meta?.host ? "#" + meta.host : "#cinema-chars";
      const card = document.querySelector(
        hostSel + ' .cinema-card[data-id="' + (data.id || "") + '"]'
      );
      const name = card?.querySelector("[data-field=name]");
      card?.scrollIntoView({ block: "nearest", behavior: "smooth" });
      name?.focus();
      return data;
    } catch (e) {
      toast(String(e.message || e));
      await loadCinema();
    }
  }

  function deleteCinemaShot(shotId) {
    const id = String(shotId || "").trim();
    if (!id) return;
    cinemaForceLocalShots = true;
    cinemaSaveGen += 1;
    flushCinemaFields();
    const c = ensureCinema();
    const before = (c.shots || []).length;
    c.shots = (c.shots || []).filter((s) => String(s.id) !== id);
    if (c.shots.length === before) {
      $("cinema-shots")
        ?.querySelectorAll(".cinema-shot")
        .forEach((card) => {
          if (card.dataset.id === id) card.remove();
        });
    }
    if (!c.shots.length) c.script = "";
    const active = document.activeElement;
    if (active && $("cinema-shots")?.contains(active)) active.blur();
    renderCinemaShots();
    renderCinema();
    void saveCinema(true);
  }

  function duplicateCinemaShot(shotId) {
    const c = ensureCinema();
    const shots = c.shots || [];
    const index = shots.findIndex((shot) => String(shot.id) === String(shotId));
    if (index < 0) return;
    const source = shots[index];
    const clone = {
      ...source,
      id: typeof crypto?.randomUUID === "function"
        ? crypto.randomUUID()
        : `shot-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      structured: source.structured ? { ...source.structured } : undefined,
      enabled: source.enabled !== false,
      physical_events: Array.isArray(source.physical_events)
        ? source.physical_events.map((event, index) => ({
            ...event,
            id: "copy-" + Date.now().toString(36) + "-" + index,
          }))
        : source.physical_events,
    };
    cinemaForceLocalShots = true;
    shots.splice(index + 1, 0, clone);
    if (clone.chapter) setCinemaChapterOpen(clone.chapter, true);
    renderCinemaShots();
    renderCinema();
    void saveCinema(true);
  }

  async function patchCinemaAsset(kind, id, fields) {
    const aid = String(id || "").trim();
    if (!aid) return false;
    // Deleted cards must not be re-created by a late PATCH
    if (!cinemaItem(kind, aid)) return false;
    const assetKey = `${kind}:${aid}`;
    const version = nextCinemaAssetVersion(kind, aid);
    const item = cinemaItem(kind, aid);
    if (item) Object.assign(item, fields);
    const meta = cinemaKindMeta(kind);
    const path = `${meta.api}/${encodeURIComponent(aid)}`;
    try {
      const r = await fetch(path, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(fields),
      });
      const data = await r.json().catch(() => ({}));
      if (r.status === 404) return false;
      if (!r.ok) throw new Error(errDetail(data));
      if ((cinemaAssetVersions.get(assetKey) || 0) !== version) return false;
      if (!cinemaItem(kind, aid)) return false;
      const key = meta.key;
      const idx = (state.cinema[key] || []).findIndex((x) => String(x.id || "") === aid);
      if (idx >= 0) state.cinema[key][idx] = data;
      return true;
    } catch (e) {
      if ((cinemaAssetVersions.get(assetKey) || 0) !== version) return false;
      toast(String(e.message || e));
      return false;
    }
  }

  async function uploadCinemaImage(kind, id, files) {
    const list = files ? [...files].filter(Boolean) : [];
    if (!list.length) return;
    const item = cinemaItem(kind, id);
    const have = cinemaAssetImages(item).length;
    const room = Math.max(0, 5 - have);
    if (!room) {
      toast(tt("cinema.imgFull"));
      return;
    }
    const take = list.slice(0, room);
    const images = cinemaAssetImages(item).map((x) => ({
      name: x.name || "",
      file: x.file,
      url: x.url,
    }));
    for (const file of take) {
      toast(tf("toast.uploading", { name: file.name }));
      const previewUrl = URL.createObjectURL(file);
      images.push({ name: file.name, file: `preview:${file.name}`, url: previewUrl });
      if (item) {
        item.images = images.slice();
        renderCinemaAssetCards(kind, { force: true });
        renderCinema();
      }
      try {
        const fd = new FormData();
        fd.append("file", file);
        const r = await fetch("/api/refs/upload", { method: "POST", body: fd });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(errDetail(data));
        images.splice(images.length - 1, 1);
        URL.revokeObjectURL(previewUrl);
        images.push({ name: "", file: data.name, url: data.url });
        await patchCinemaAsset(kind, id, { images });
        renderCinemaAssetCards(kind, { force: true });
        renderCinema();
      } catch (e) {
        images.splice(images.length - 1, 1);
        URL.revokeObjectURL(previewUrl);
        if (item) {
          item.images = images.slice();
          renderCinemaAssetCards(kind, { force: true });
          renderCinema();
        }
        toast(String(e.message || e));
        return;
      }
    }
    await patchCinemaAsset(kind, id, { images });
    renderCinemaAssetCards(kind, { force: true });
    renderCinema();
    toast(tt("cinema.imgBound"));
  }

  async function removeCinemaImage(kind, id, file) {
    const item = cinemaItem(kind, id);
    if (!item || !file) return;
    const filmId = ensureCinema().film_id;
    clearTimeout(cinemaPreviewTimer);
    cinemaSaveGen += 1;
    abortCinemaSaves();
    const version = nextCinemaAssetVersion(kind, id);
    const r = await fetch(`/api/cinema/asset-image/${encodeURIComponent(kind)}/${encodeURIComponent(id)}/${encodeURIComponent(file)}`, { method: "DELETE" });
    const data = await r.json().catch(() => ({}));
    const key = cinemaKindMeta(kind).key;
    if (r.status === 404) {
      // A reset or another window may already have removed this image/card.
      const fresh = await fetch("/api/cinema");
      if (!fresh.ok) throw new Error(errDetail(data) || tt("err.imageDeleteFailed"));
      const cinema = await fresh.json();
      if (cinema.film_id !== filmId || ensureCinema().film_id !== filmId ||
          cinemaAssetVersions.get(`${kind}:${id}`) !== version) return;
      const asset = (cinema[key] || []).find(x => String(x.id || "") === String(id));
      if (asset && cinemaAssetImages(asset).some(x => x.file === file)) {
        throw new Error(errDetail(data) || tt("err.imageDeleteFailed"));
      }
      ensureCinema()[key] = (ensureCinema()[key] || []).flatMap(x =>
        String(x.id || "") === String(id) ? (asset ? [asset] : []) : [x]);
      renderCinemaAssetCards(kind, { force: true });
      renderCinema();
      return;
    }
    if (!r.ok) throw new Error(errDetail(data) || tt("err.imageDeleteFailed"));
    if (ensureCinema().film_id !== filmId || cinemaAssetVersions.get(`${kind}:${id}`) !== version) return;
    const index = (ensureCinema()[key] || []).findIndex((x) => String(x.id || "") === String(id));
    if (index >= 0 && data.asset) ensureCinema()[key][index] = data.asset;
    renderCinemaAssetCards(kind, { force: true });
    renderCinema();
    toast(tt("cinema.deleteImage"));
  }

  async function ingestCinemaRole() {
    const text = ($("cinema-role-script")?.value || "").trim();
    ensureCinema().role_script = text;
    const c = ensureCinema();
    if (c.duration) setDuration(Number(c.duration) || state.duration || 5);
    const purpose = c.setup && c.setup.purpose && c.setup.purpose !== "auto" ? c.setup.purpose : "";
    if (purpose) {
      state.projectPurpose = purpose;
      state.projectSilent = purpose === "music_video" || cinemaAudio().mode === "silent";
    }
    const style = c.setup && c.setup.style && c.setup.style !== "auto" ? c.setup.style : "";
    if (style) state.projectStyle = style;
    syncProjectChips();
    state.cinemaDirector = true;
    await saveCinema(true);
    setDirectorModal(true);
    appendDirectorMsg(
      "assistant",
      tt("cinema.directorOpen")
    );
    const msg = text
      ? tt("cinema.directorBuild") + "\n\n" + text
      : tt("cinema.directorAsk");
    await directorSend(msg);
  }

  async function generateCinemaShots() {
    const btn = $("btn-cinema-generate-shots");
    if (btn) btn.disabled = true;
    try {
      await saveCinema(true);
      const c = ensureCinema();
      const chars = (c.characters || []).filter((x) => String(x.name || "").trim());
      const locs = (c.locations || []).filter((x) => String(x.name || "").trim());
      if (!chars.length && !locs.length) {
        toast(tt("cinema.needCast"));
        return;
      }
      toast(tt("cinema.writingShots"));
      const r = await fetch("/api/cinema/generate-shots", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          duration: Number($("cinema-duration")?.value) || c.duration || state.duration || 5,
          logline: (c.title || "").trim() || null,
          prompt_rewriter_enabled: !!$("prompt-rewriter-enabled")?.checked,
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (data.cinema) {
        const base = emptyCinema();
        state.cinema = {
          ...base,
          ...data.cinema,
          setup: { ...base.setup, ...(data.cinema.setup || {}) },
          audio: { ...base.audio, ...(data.cinema.audio || {}) },
        };
        renderCinema();
      }
      toast(tf("cinema.shotsWritten", { n: data.shot_count || 0 }));
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function runCinemaDirector() {
    const btn = $("btn-cinema-director");
    if (btn) btn.disabled = true;
    try {
      await saveCinema(true);
      const c = ensureCinema();
      const chars = (c.characters || []).filter((x) => String(x.name || "").trim());
      const locs = (c.locations || []).filter((x) => String(x.name || "").trim());
      const role = String(c.role_script || $("cinema-role-script")?.value || "").trim();
      if (!chars.length && !locs.length && role.length < 40) {
        toast(tt("cinema.needCastOrRole"));
        return;
      }
      toast(tt("cinema.directorRunning"));
      const clip = Number($("cinema-duration")?.value) || c.duration || state.duration || 5;
      const r = await fetch("/api/cinema/director", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({
          stream: true,
          duration: clip,
          lora_names: (collectLoraPayload().lora_name || "").split("|").filter(Boolean),
          logline: (c.title || "").trim() || null,
          prompt_rewriter_enabled: !!$("prompt-rewriter-enabled")?.checked,
          ui_lang: uiLang(),
        }),
      });
      if (!r.ok) {
        const data = await r.json().catch(() => ({}));
        throw new Error(errDetail(data) || tt("err.directorStream"));
      }
      const reader = r.body?.getReader();
      if (!reader) throw new Error(tt("err.directorStream"));
      const dec = new TextDecoder();
      let buf = "";
      let result = null;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const parts = buf.split("\n\n");
        buf = parts.pop() || "";
        for (const block of parts) {
          const line = block.split("\n").find((l) => l.startsWith("data: "));
          if (!line) continue;
          let ev;
          try {
            ev = JSON.parse(line.slice(6));
          } catch {
            continue;
          }
          if (ev.type === "status" && ev.text) {
            toast(localizeSystemLabel(ev.text));
          } else if (ev.type === "error") {
            throw new Error(ev.detail || tt("err.directorStream"));
          } else if (ev.type === "result" && ev.data) {
            result = ev.data;
          }
        }
      }
      if (!result || !result.cinema) {
        throw new Error(tt("cinema.directorFailed"));
      }
      const base = emptyCinema();
      state.cinema = {
        ...base,
        ...result.cinema,
        setup: { ...base.setup, ...(result.cinema.setup || {}) },
        audio: { ...base.audio, ...(result.cinema.audio || {}) },
      };
      renderCinema();
      toast(tf("cinema.directorDone", { n: result.shot_count || 0 }));
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function syncFilmModeSummary() {
    const total = Number($("cinema-film-total")?.value) || 60;
    const clip = Number($("cinema-duration")?.value) || Number(ensureCinema().duration) || 10;
    const seg = Number($("cinema-film-segment")?.value) || 6;
    const shots = Math.max(1, Math.ceil(total / clip));
    const segs = Math.max(1, Math.ceil(shots / seg));
    const el = $("cinema-film-summary");
    if (el) {
      el.textContent = tf("filmMode.summary", {
        total: String(total),
        clip: String(clip),
        sec: tt("sec"),
        shots: String(shots),
        segs: String(segs),
        segSize: String(seg),
      });
    }
  }

  function syncFilmStillsWarn(names) {
    const el = $("cinema-film-stills-warn");
    if (!el) return;
    const list = Array.isArray(names) ? names.filter(Boolean) : [];
    if (!list.length) {
      el.classList.add("hidden");
      el.textContent = "";
      return;
    }
    el.classList.remove("hidden");
    el.textContent = tf("filmMode.missingStills", { names: list.join(", ") });
  }

  async function produceCinemaFilm(opts) {
    opts = opts || {};
    const btn = $("btn-cinema-produce-film");
    if (btn) btn.disabled = true;
    state.filmPlanBusy = true;
    try {
      await waitForDraftLora();
      await saveCinema(true);
      const cine = ensureCinema();
      const shots = (cine.shots || []).filter(
        (s) => (s.text || "").trim() && s.enabled !== false
      );
      if (!shots.length) {
        toast(tt("filmMode.needShots"));
        return;
      }
      const audio = cinemaAudio();
      const filmMode = audio.mode !== "silent";
      const purpose =
        cine.setup && cine.setup.purpose && cine.setup.purpose !== "auto"
          ? cine.setup.purpose
          : "short_film";
      if ($("cinema-lora-select") && $("lora-select")) {
        syncLoraSelection(selectedLoraIds("cinema-lora-select"));
      }
      const r = await fetch("/api/cinema/produce-film", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          total_sec: Number($("cinema-film-total")?.value) || 60,
          clip_sec: Number($("cinema-duration")?.value) || cine.duration || 10,
          segment_size: Number($("cinema-film-segment")?.value) || 6,
          auto_concat: !!$("cinema-film-auto-concat")?.checked,
          reset_plan: opts.reset_plan !== false && !opts.advance,
          advance: !!opts.advance,
          segment_index: opts.segment_index,
          shots,
          setup: cine.setup || {},
          aspect: state.aspect || "16:9",
          quality: normalizeQuality(cine.quality || state.quality || "736"),
          steps: Number($("cinema-steps")?.value) || cine.steps || 20,
          seed: Number($("cinema-seed")?.value) || -1,
          silent_audio: !filmMode,
          purpose,
          brief: state.directorBrief || undefined,
          post_pass: state.postPass || "",
          ...collectLoraPayload(),
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (data.cinema_batch) {
        audio.last_batch = data.cinema_batch;
        await saveCinema(true);
        renderCinemaAudio();
      }
      syncFilmStillsWarn(data.missing_stills);
      if (Array.isArray(data.missing_stills) && data.missing_stills.length) {
        toast(tf("filmMode.missingStillsToast", { names: data.missing_stills.join(", ") }));
      }
      toast(
        opts.advance
          ? tf("filmMode.segmentQueued", {
              seg: String((data.segment_index || 0) + 1),
              total: String(data.segment_count || 1),
            })
          : tf("filmMode.started", {
              seg: String((data.segment_index || 0) + 1),
              total: String(data.segment_count || 1),
              n: String(data.count || 0),
            })
      );
      setProdLane("director");
      await refreshJobs();
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      state.filmPlanBusy = false;
      if (btn) btn.disabled = false;
    }
  }

  async function pollFilmPlan() {
    if (state.filmPlanBusy) return;
    try {
      const st = await fetch("/api/cinema/film-plan").then((r) => r.json());
      const plan = st.plan;
      if (!plan || plan.status === "concat" || plan.concat_done) return;
      syncFilmStillsWarn(st.missing_stills);
      const autoConcat = !!$("cinema-film-auto-concat")?.checked;
      const segCount = Number(plan.segment_count) || 1;
      const cur = Number(plan.current_segment) || 0;
      if (st.segment_complete && cur < segCount - 1) {
        state.filmPlanBusy = true;
        await produceCinemaFilm({ advance: true, reset_plan: false });
        state.filmPlanBusy = false;
        return;
      }
      if (st.all_complete && autoConcat && !plan.concat_done) {
        if (!state._filmConcatAsked) {
          state._filmConcatAsked = true;
          const ok = tConfirm("confirm.filmConcat");
          if (!ok) return;
        }
        state.filmPlanBusy = true;
        const r = await fetch("/api/cinema/film-plan/concat", { method: "POST" });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(errDetail(data));
        toast(tt("filmMode.concatOk"));
        if (data.final_url) window.open(data.final_url, "_blank");
        renderCinemaAudio();
        state.filmPlanBusy = false;
      }
    } catch {
      state.filmPlanBusy = false;
    }
  }

  async function confirmCinemaLint(shots, duration) {
    let data;
    try {
      const r = await fetch("/api/cinema/lint", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shots, duration }),
      });
      if (!r.ok) return true;
      data = await r.json();
    } catch {
      return true;
    }
    const issues = (data.issues || []).filter((i) => i.level !== "info");
    if (!issues.length) return true;
    const lines = issues.slice(0, 12).map((i) => {
      const params = {};
      Object.keys(i.params || {}).forEach((k) => {
        params[k] = i.params[k] == null ? "" : String(i.params[k]);
      });
      const mark = i.level === "error" ? "✖" : "⚠";
      return `${mark} ${tf("lint.scene", { n: i.index })}: ${tf("lint." + i.code, params)}`;
    });
    if (issues.length > 12) lines.push(tf("lint.more", { n: issues.length - 12 }));
    return tConfirm("lint.confirm", {
      e: (data.counts && data.counts.error) || 0,
      w: (data.counts && data.counts.warn) || 0,
      list: lines.join("\n"),
    });
  }

  function polishNote(report) {
    if (!report || (!report.audio_leveled && !report.color_matched)) return "";
    return tf("cinema.polishNote", {
      a: report.audio_leveled || 0,
      c: report.color_matched || 0,
    });
  }

  async function redoFailedCinemaShots() {
    const btn = $("btn-cinema-redo-failed");
    if (btn) btn.disabled = true;
    try {
      const r = await fetch("/api/cinema/redo-failed", { method: "POST" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      let msg = data.count
        ? tf("cinema.redoFailedOk", { n: data.count })
        : tt("cinema.redoFailedNone");
      if ((data.skipped || []).length) msg += tf("cinema.redoFailedSkipped", { n: data.skipped.length });
      if (data.never_made) msg += tf("cinema.redoFailedNever", { n: data.never_made });
      toast(msg);
      if (data.count) await refreshJobs();
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function produceCinema(opts) {
    opts = opts && typeof opts === "object" ? opts : {};
    const btn = $("btn-cinema-produce");
    if (btn) btn.disabled = true;
    startImageStudioQueuePoll();
    try {
      await waitForDraftLora();
      const c = ensureCinema();
      flushCinemaFields();
      const draft = $("cinema-shot-draft");
      const leftover = (draft?.value || "").trim();
      if (leftover) {
        c.shots = c.shots || [];
        c.shots.push({
          id: cinemaId(),
          text: leftover,
          mode: "t2v",
          chapter: cinemaActiveChapter(),
        });
        if (draft) draft.value = "";
      }
      await saveCinema(true);
      const chapterScope =
        opts.chapter != null
          ? String(opts.chapter || "").trim()
          : Array.isArray(opts.shots)
            ? ""
            : opts.all ? "" : cinemaActiveChapter();
      const idAllow = Array.isArray(opts.shots)
        ? new Set(
            opts.shots
              .map((s) => String((s && s.id) || s || "").trim())
              .filter(Boolean)
          )
        : null;
      const shots = (ensureCinema().shots || [])
        .map((s) => ({
          ...s,
          id: s.id,
          text: (s.text || "").trim(),
          mode: s.mode === "continue" ? "continue" : "t2v",
          mode_locked: !!s.mode_locked,
          section_id: s.section_id || s.sectionId || "",
          enabled: s.enabled !== false,
          chapter: cinemaChapterOf(s),
        }))
        .filter((s) => {
          if (!s.text || !s.enabled) return false;
          if (idAllow && idAllow.size) return idAllow.has(String(s.id || ""));
          if (chapterScope) return s.chapter === chapterScope;
          return true;
        });
      if (!shots.length) {
        toast(
          chapterScope
            ? tf("cinema.produceChapterEmpty", { chapter: chapterScope })
            : tt("cinema.addShotFirst")
        );
        return;
      }
      const studioMode = cinemaStudioMode();
      const wantSeamless = studioMode === "seamless";
      if (shots.some(s => s.mode === 'continue')) {
        if (!(globalThis.isDirectorContinuumReady?.() ?? !!state.multishot)) {
          toast(tt("cinema.modeSeamlessNeedPack"));
          return;
        }
        /* Continuum groups up to 16 sections per take. */
      }
      const lintDuration = Number($("cinema-duration")?.value) || c.duration || 5;
      if (!(await confirmCinemaLint(shots, lintDuration))) return;
      const audio = cinemaAudio();
      const filmMode = audio.mode !== "silent";
      const purpose =
        c.setup && c.setup.purpose && c.setup.purpose !== "auto"
          ? c.setup.purpose
          : "short_film";
      if ($("cinema-lora-select") && $("lora-select")) {
        syncLoraSelection(selectedLoraIds("cinema-lora-select"));
        const spec = currentLoraSpec();
        if (spec && spec.file && spec.ready) {
          state.loraApplied = true;
          state.loraId = spec.id;
          state.loraStrength = spec.strength;
        } else if (!spec || !spec.file) {
          state.loraApplied = false;
          state.loraId = "";
        }
      }
      let seed = Number($("cinema-seed")?.value);
      if (!Number.isFinite(seed)) seed = numOr("seed", -1);
      if ($("cinema-seed-lock")?.checked) {
        const prev = (state.jobs || [])
          .filter((j) => j.cinema_batch && Number(j.seed) >= 0)
          .slice(-1)[0];
        if (prev) seed = Number(prev.seed);
      }
      const cine = ensureCinema();
      cine.seed = seed;
      const queueShots = shots;
      const takeCount = Math.max(1, Math.min(3, Number(cine.take_count) || 1));
      const produceOnce = async (passSeed, prepareSheets) => {
        const response = await fetch("/api/cinema/produce", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            shots: queueShots,
            setup: cine.setup || {},
            audio,
            duration: Number($("cinema-duration")?.value) || cine.duration || 5,
            aspect: state.aspect || "16:9",
            quality: normalizeQuality(cine.quality || state.quality || "736"),
            steps: Number($("cinema-steps")?.value) || cine.steps || 20,
            seed: passSeed,
            sage_attention: "disabled",
            purpose,
            silent_audio: !filmMode,
            link_continue: true,
            seamless: wantSeamless,
            seamless_backend: globalThis.getDirectorContinuumBackend?.() || 'continuum',
            continuum_grouping: cine.continuum_grouping || 'cuts',
            prepare_sheets: prepareSheets,
            force_sheets: !!$("cinema-force-sheets")?.checked,
            image_provider: normalizeCinemaImageProvider(cine.image_provider),
            post_pass: state.postPass || "",
            take_count: takeCount,
            take_mode: cine.take_mode === "director" ? "director" : "seed",
            take_vary_seed: !!cine.take_vary_seed,
            ...collectLoraPayload(),
          }),
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(errDetail(payload));
        return payload;
      };
      let data = await produceOnce(seed, true);
      if (data.cinema_batch) {
        audio.last_batch = data.cinema_batch;
        await saveCinema(true);
        renderCinemaAudio();
      }
      const chapterLabel =
        chapterScope ||
        (shots.length === 1 ? cinemaChapterOf(shots[0]) : "") ||
        cinemaActiveChapter();
      if (data.phase === "pilot_review" || data.phase === "pilot_running") {
        toast(data.phase === "pilot_review" ? tt("cinema.phase2.review") : tt("cinema.phase2.running"));
        if (globalThis.H3DirectorPhase2) globalThis.H3DirectorPhase2.status(data.message || "");
        setProdLane("director");
        await refreshJobs();
        return;
      }
      if (data.phase === "sheets") {
        const n = Array.isArray(data.sheets_queued) ? data.sheets_queued.length : 0;
        toast(
          (n ? tf("cinema.produceSheetsFirst", { n: String(n) }) : tt("cinema.produceSheetsWait")) +
            (chapterLabel ? " · " + chapterLabel : "")
        );
        setProdLane("director");
        await refreshJobs();
        return;
      }
      const skipped = Number(data.skipped_done || 0);
      if (!(data.count || (data.jobs || []).length)) {
        toast(
          skipped
            ? tf("cinema.produceAllDone", { n: String(skipped) })
            : chapterLabel
              ? tf("cinema.produceChapterEmpty", { chapter: chapterLabel })
              : tt("cinema.addShotFirst")
        );
        setProdLane("director");
        await refreshJobs();
        return;
      }
      const skipTxt = skipped ? tf("cinema.produceSkippedDone", { n: String(skipped) }) : "";
      const scopeTxt = chapterLabel
        ? tf("cinema.produceChapterScoped", {
            chapter: chapterLabel,
            n: String(data.count || queueShots.length),
          })
        : "";
      toast(
        (scopeTxt ||
          (data.still_lock && wantSeamless && globalThis.getDirectorContinuumBackend?.() !== "continuum"
            ? tt("cinema.stillOverSeamless")
            : data.seamless
              ? tf("cinema.produceSeamless", {
                  n: data.count || queueShots.length,
                  takes: data.takes || Math.max(1, Math.ceil((data.count || queueShots.length) / 8)),
                })
              : studioMode === "assets"
                ? tf("cinema.produceAssets", { n: data.count || 0 })
                : filmMode
                  ? tf("cinema.produceFilm", { n: data.count || 0 })
                  : tf("cinema.produceSilent", { n: data.count || 0 }))) + skipTxt
      );
      renderCinemaShots();
      fillPromptFromShots(queueShots.map((s) => s.text));
      setQueueFromTexts(queueShots.map((s) => s.text));
      setProdLane("director");
      await refreshJobs();
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      stopImageStudioQueuePoll();
      if (btn) btn.disabled = !(ensureCinema().shots || []).some((s) => s.enabled !== false && String(s.text || "").trim());
    }
  }

  async function regenerateCinemaAsset(kind, assetId, button, sheetOptions = {}) {
    const item = cinemaItem(kind, assetId);
    if (!item || !(item.name || "").trim()) return;
    if (!sheetOptions.ref_image && item.source_ref) {
      sheetOptions = { ...sheetOptions, ref_image: item.source_ref, ref_images: [item.source_ref] };
    }
    if (button) button.disabled = true;
    startImageStudioQueuePoll();
    try {
      const cine = ensureCinema();
      await saveCinema(true);
      const r = await fetch("/api/cinema/generate-sheet", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          kind, asset_id: assetId, name: item.name, notes: item.notes || "",
          style: cine.setup?.style !== "auto" ? cine.setup?.style : null,
          duration: Number($("cinema-duration")?.value) || cine.duration || 5,
          quality: normalizeQuality(cine.quality || "736"),
          steps: Number($("cinema-steps")?.value) || cine.steps || 20,
          aspect: state.aspect || "16:9",
          image_provider: normalizeCinemaImageProvider(cine.image_provider),
          production_method: cinemaImageProductionMethod(),
          ...sheetOptions,
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      toast(tf("cinema.sheetQueuedToast", { name: item.name }));
      setProdLane("director");
      await refreshJobs();
      return true;
    } catch (e) {
      toast(String(e.message || e));
      return false;
    } finally {
      stopImageStudioQueuePoll();
      if (button?.isConnected) button.disabled = false;
    }
  }

  async function reproduceCinemaOne(shotId, button) {
    if (button) button.disabled = true;
    try {
      // Do not save current controls or recompose the edited card: this action
      // deliberately repeats the historical job, including its parent and seed.
      const cine = ensureCinema();
      const shotIndex = (cine.shots || []).findIndex(s => s.id === shotId);
      const source = cinemaJobForShot(shotId, shotIndex);
      const r = await fetch("/api/cinema/reproduce-one", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({shot_id: shotId, expected_film_id: cine.film_id,
          source_job_id: source?.id || null}),
      });
      const data = await r.json().catch(() => ({}));
      if (r.status === 404 && data.detail === "Not Found") {
        throw new Error(tt("cinema.reproduceRestart"));
      }
      if (!r.ok) throw new Error(errDetail(data));
      toast(tt("cinema.reproduceExactQueued"));
      setProdLane("director");
      await refreshJobs();
      renderCinemaShots();
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      if (button?.isConnected) button.disabled = false;
    }
  }

  async function reproduceClip(clipId, button) {
    if (!clipId) return;
    if (button) button.disabled = true;
    try {
      const response = await fetch(`/api/clips/${encodeURIComponent(clipId)}/reproduce`, {method: "POST"});
      const data = await response.json().catch(() => ({}));
      if (response.status === 404 && data.detail === "Not Found") {
        throw new Error(tt("cinema.reproduceRestart"));
      }
      if (!response.ok) throw new Error(errDetail(data));
      toast(tt(data.already_queued ? "clip.reproduceBusy" : "clip.reproduceQueued"));
      setProdLane(data.job?.lane || "scene");
      await refreshJobs();
    } catch (error) {
      toast(String(error.message || error));
    } finally {
      if (button?.isConnected) button.disabled = false;
    }
  }

  async function produceCinemaOne(shotId, button, opts) {
    const shot = cinemaShotById(shotId);
    const options = opts && typeof opts === "object" ? opts : {};
    if (!shot || !(shot.text || "").trim()) {
      const err = new Error(tt("cinema.addShotFirst"));
      if (options.throwOnError) throw err;
      toast(err.message);
      return false;
    }
    if (button) button.disabled = true;
    startImageStudioQueuePoll();
    try {
      await waitForDraftLora();
      flushCinemaFields();
      await saveCinema(true);
      const cine = ensureCinema();
      const audio = cinemaAudio();
      const quality = normalizeQuality(cine.quality || state.quality || "736");
      const seedValue = Number.isFinite(options.seed) ? options.seed : Number($("cinema-seed")?.value);
      const payload = {
        shot_id: shotId,
        duration: Number(shot.durationSec || shot.duration || $("cinema-duration")?.value) || cine.duration || 5,
        aspect: state.aspect || "16:9", quality,
        steps: Number($("cinema-steps")?.value) || cine.steps || 20,
        seed: Number.isFinite(seedValue) ? seedValue : -1,
        silent_audio: audio.mode === "silent",
        purpose: cine.setup?.purpose !== "auto" ? cine.setup?.purpose : "short_film",
        sage_attention: "disabled", post_pass: state.postPass || "",
        image_provider: normalizeCinemaImageProvider(cine.image_provider),
        ...collectLoraPayload(),
      };
      const r = await fetch("/api/cinema/produce-one", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (!options.quiet) toast(tt("cinema.singleQueued"));
      setProdLane("director");
      await refreshJobs();
      renderCinemaShots();
      return true;
    } catch (e) {
      if (options.throwOnError) throw e;
      toast(String(e.message || e));
      return false;
    } finally {
      stopImageStudioQueuePoll();
      if (button?.isConnected) button.disabled = false;
    }
  }

  async function uploadCinemaScore(file) {
    if (!file) return;
    try {
      const fd = new FormData();
      fd.append("file", file);
      const r = await fetch("/api/music/upload", { method: "POST", body: fd });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      const audio = cinemaAudio();
      audio.score_id = (data.music && data.music.id) || "";
      audio.score_name = (data.music && data.music.filename) || file.name;
      renderCinemaAudio();
      await saveCinema(true);
      toast(tt("cinema.scoreLocked"));
      return true;
    } catch (e) {
      toast(String(e.message || e));
      return false;
    }
  }

  async function deleteUploadedMusic(id, kind) {
    const musicId = String(id || "").trim();
    if (!musicId || !tConfirm("confirm.removeSong")) return;
    try {
      const r = await fetch(`/api/music/${encodeURIComponent(musicId)}`, { method: "DELETE" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data) || tt("err.songDeleteFailed"));
      if (state.musicId === musicId) {
        state.musicId = null;
        state.musicMeta = null;
        updateMusicMetaUi();
      }
      const audio = cinemaAudio();
      if (audio.score_id === musicId) {
        audio.score_id = "";
        audio.score_name = "";
        renderCinemaAudio();
        await saveCinema(true);
      }
      tToast(kind === "cinema" ? "toast.musicRemovedFilm" : "toast.musicRemovedSong");
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  async function muxCinemaScore() {
    const audio = cinemaAudio();
    if (!audio.score_id) {
      toast(tt("cinema.needScore"));
      return;
    }
    const btn = $("btn-cinema-mux");
    if (btn) btn.disabled = true;
    try {
      const r = await fetch("/api/cinema/mux", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          batch_id: audio.last_batch || "",
          score_id: audio.score_id,
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (data.batch_id) audio.last_batch = data.batch_id;
      renderCinemaAudio();
      toast(tf("toast.filmClipsReady", { n: String(data.clips || 0) }) + polishNote(data.polish));
      if (data.final_url) window.open(data.final_url, "_blank");
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      renderCinemaAudio();
    }
  }

  function syncMergeToolbar() {
    const n = finishedClipsForMerge().length;
    const mergeBtn = $("btn-merge-clips");
    if (mergeBtn) {
      mergeBtn.disabled = n < 2;
      mergeBtn.title = n < 2 ? tt("merge.needTwo") : tt("merge.openPicker");
    }
    if (!state.galleryMergeMode) {
      const galleryConcat = $("btn-gallery-concat");
      if (galleryConcat) {
        galleryConcat.disabled = n < 2;
        galleryConcat.title = n < 2 ? tt("merge.needTwo") : tt("merge.openPicker");
      }
    } else {
      syncGalleryMergeHeader();
    }
  }

  function finishedClipsForMerge() {
    const seen = new Set();
    const out = [];
    const add = (j) => {
      if (!j || !j.id || seen.has(j.id)) return;
      const st = String(j.status || "done").toLowerCase();
      if (st && st !== "done") return;
      seen.add(j.id);
      out.push(j);
    };
    (state.jobs || []).forEach(add);
    (state.galleryItems || []).forEach(add);
    out.sort((a, b) => {
      const ba = Number(a.batch_index) || 0;
      const bb = Number(b.batch_index) || 0;
      if (ba && bb && ba !== bb) return ba - bb;
      const ta = Number(a.done_at || a.created_at || 0);
      const tb = Number(b.done_at || b.created_at || 0);
      return tb - ta;
    });
    return out;
  }

  function syncGalleryMergeHeader() {
    const panel = $("gallery-panel");
    const hint = $("gallery-merge-hint");
    const count = $("gallery-merge-count");
    const cancel = $("btn-gallery-merge-cancel");
    const concat = $("btn-gallery-concat");
    const orderHint = $("gallery-order-hint");
    const picked = state.mergePickIds || [];
    const on = !!state.galleryMergeMode;
    panel?.classList.toggle("gallery-merge-mode", on);
    hint?.classList.toggle("hidden", !on);
    count?.classList.toggle("hidden", !on);
    cancel?.classList.toggle("hidden", !on);
    orderHint?.classList.toggle("hidden", on);
    if (hint && on) hint.textContent = tt("merge.galleryHint");
    if (count && on) {
      count.textContent =
        picked.length >= 2
          ? tf("merge.countOk", { n: String(picked.length) })
          : tf("merge.countNeed", { n: String(picked.length) });
    }
    if (concat) {
      if (on) {
        concat.textContent = tt("merge.ok");
        concat.classList.add("cta");
        concat.classList.remove("btn-secondary");
        concat.disabled = picked.length < 2;
      } else {
        concat.textContent = tt("merge.toolbar");
        concat.classList.remove("cta");
        concat.classList.add("btn-secondary");
        concat.disabled = finishedClipsForMerge().length < 2;
      }
    }
  }
  window.syncGalleryMergeHeader = syncGalleryMergeHeader;

  function patchGalleryMergeBadges() {
    const picked = state.mergePickIds || [];
    document.querySelectorAll("#gallery-grid .gallery-card").forEach((card) => {
      const id = card.dataset.id;
      if (!id) return;
      const order = picked.indexOf(id);
      const sel = order >= 0;
      card.classList.toggle("is-merge-picked", sel);
      const badge = card.querySelector(".gallery-merge-badge");
      if (badge) {
        badge.textContent = sel ? String(order + 1) : "";
        badge.classList.toggle("is-on", sel);
      }
      const ring = card.querySelector(".gallery-merge-ring");
      ring?.classList.toggle("is-on", sel);
    });
    syncGalleryMergeHeader();
  }

  function toggleGalleryMergePick(id) {
    if (!state.galleryMergeMode || !id) return;
    const ids = state.mergePickIds || (state.mergePickIds = []);
    const i = ids.indexOf(id);
    if (i >= 0) ids.splice(i, 1);
    else ids.push(id);
    patchGalleryMergeBadges();
  }

  function exitGalleryMergeMode() {
    state.galleryMergeMode = false;
    state.mergePickIds = [];
    syncGalleryMergeHeader();
    if ($("view-gallery") && !$("view-gallery").classList.contains("hidden")) {
      void renderGallery();
    } else {
      patchGalleryMergeBadges();
    }
  }

  function galleryMergeUiLive() {
    return !!(
      state.galleryMergeMode &&
      $("gallery-grid")?.querySelector(".gallery-card .gallery-merge-pick")
    );
  }

  function refreshGalleryMergeUi() {
    syncGalleryMergeHeader();
    if (galleryMergeUiLive()) {
      document.querySelectorAll("#gallery-grid .gallery-merge-pick").forEach((btn) => {
        btn.classList.remove("hidden");
      });
      patchGalleryMergeBadges();
      return;
    }
    void renderGallery();
  }

  async function enterGalleryMergeMode(opts) {
    opts = opts || {};
    if (!state.galleryItems.length) {
      try {
        const data = await fetch("/api/gallery").then((r) => r.json());
        state.galleryItems = data.items || [];
      } catch {
        state.galleryItems = [];
      }
    }
    state.galleryMergeMode = true;
    state.mergePickIds = [];
    const batchId = (opts.batchId || "").trim();
    if (batchId) {
      const batchClips = finishedClipsForMerge()
        .filter((j) => String(j.cinema_batch || "") === batchId)
        .sort((a, b) => (Number(a.batch_index) || 0) - (Number(b.batch_index) || 0));
      if (batchClips.length >= 2) {
        state.mergePickIds = batchClips.map((j) => j.id);
        toast(tf("merge.preselected", { n: String(batchClips.length) }));
      }
    }
    setDirectorLlmOpen(false);
    $("view-settings")?.classList.add("hidden");
    $("view-support")?.classList.add("hidden");
    $("view-gallery")?.classList.remove("hidden");
    refreshGalleryMergeUi();
    if (!state.galleryItems.length) toast(tt("merge.empty"));
  }

  async function submitClipMerge() {
    const ids = (state.mergePickIds || []).filter(Boolean);
    if (ids.length < 2) {
      toast(tt("merge.needTwo"));
      return;
    }
    const concat = $("btn-gallery-concat");
    if (concat) concat.disabled = true;
    try {
      let batchId = "";
      try {
        batchId = cinemaAudio().last_batch || "";
      } catch {
        batchId = "";
      }
      const r = await fetch("/api/clips/concat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_ids: ids,
          batch_id: batchId,
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (data.batch_id) {
        try {
          const audio = cinemaAudio();
          audio.last_batch = data.batch_id;
          renderCinemaAudio();
        } catch {
          /* gallery-only merge */
        }
      }
      exitGalleryMergeMode();
      toast(tf("cinema.concatOk", { n: data.clips || ids.length }) + polishNote(data.polish));
      if (data.final_url) window.open(data.final_url, "_blank");
      await renderGallery();
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      syncGalleryMergeHeader();
    }
  }

  async function concatCinemaFilm() {
    let batchId = "";
    try {
      batchId = cinemaAudio().last_batch || "";
    } catch {
      batchId = "";
    }
    await enterGalleryMergeMode({ batchId });
  }

  function onGalleryConcatClick() {
    if (state.galleryMergeMode) {
      const n = (state.mergePickIds || []).length;
      if (n < 2) {
        toast(tt("merge.needTwo"));
        return;
      }
      void submitClipMerge();
      return;
    }
    if (state.galleryVideoSelectMode) {
      state.galleryVideoSelectMode = false;
      state.galleryVideoPickIds = [];
    }
    void enterGalleryMergeMode({});
  }

  async function stillFromGalleryClip(job) {
    const chars = ensureCinema().characters || [];
    if (!chars.length) {
      toast(tt("cinema.needChar"));
      void openCinemaStudio();
      return;
    }
    const lines = chars.map((c, i) => i + 1 + ") " + (c.name || tt("cinema.untitled")));
    const pick = window.prompt(tt("cinema.stillPick") + "\n" + lines.join("\n"), "1");
    const idx = Number(pick) - 1;
    const asset = chars[idx];
    if (!asset) return;
    try {
      const r = await fetch("/api/cinema/still-from-clip", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: job.id, asset_id: asset.id, kind: "character" }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      const list = ensureCinema().characters || [];
      const i = list.findIndex((x) => x.id === asset.id);
      if (i >= 0) list[i] = data;
      renderCinema();
      toast(tf("cinema.stillSaved", { name: asset.name || "asset" }));
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  async function fillContinueSource() {
    const sel = $("continue-source");
    if (!sel) return;
    if (document.activeElement === sel) return;
    if (!state.galleryItems.length) {
      try {
        const data = await fetch("/api/gallery").then((r) => r.json());
        state.galleryItems = data.items || [];
      } catch {
        state.galleryItems = [];
      }
    }
    const prev = state.continueSourceManual ? (state.continueFrom || sel.value || "") : "";
    const seen = new Set();
    const pool = [];
    const add = (j, tag) => {
      if (!j || !j.id || seen.has(j.id)) return;
      seen.add(j.id);
      pool.push({ job: j, tag });
    };
    state.jobs
      .filter((j) => ["done", "running", "queued"].includes(j.status))
      .sort((a, b) => (Number(b.created_at) || 0) - (Number(a.created_at) || 0))
      .forEach((j) => {
        const tag =
          j.status === "done" ? tt("job.continueTagDone") : j.status === "running" ? tt("job.continueTagRunning") : tt("job.continueTagQueued");
        add(j, tag);
      });
    (state.galleryItems || []).forEach((g) => add(g, tt("job.continueTagGallery")));
    const sig = pool.map((x) => x.job.id + ":" + x.tag).join("|");
    if (sig !== state._continueSourceSig || sel.options.length !== pool.length) {
      state._continueSourceSig = sig;
      sel.replaceChildren();
      pool.forEach((x, i) => {
        const j = x.job;
        const opt = document.createElement("option");
        opt.value = j.id;
        const label = (j.prompt || "").slice(0, 42).replace(/\s+/g, " ");
        opt.textContent = tf("cont.sourceOption", {
          i: String(i + 1),
          tag: x.tag,
          dur: String(jobVideoSeconds(j) || "?"),
          sec: tt("sec"),
          label: label || j.id.slice(0, 8),
        });
        sel.appendChild(opt);
      });
    }
    const selected = prev && pool.some((x) => x.job.id === prev) ? prev : (pool[0]?.job.id || "");
    const changed = selected !== state.continueFrom;
    if (selected) {
      sel.value = selected;
      if (changed) {
        state.continueFrom = selected;
        if (state.produceMode === "continue") void setContinueMode(selected, { silent: true });
      }
    } else {
      sel.value = "";
      clearContinueMode();
    }
  }

  function playerStage() {
    return $("player-stage");
  }

  function playerOwnsFullscreen() {
    const stage = playerStage();
    const full = document.fullscreenElement;
    return !!(stage && full && (full === stage || stage.contains(full)));
  }

  function exitPlayerFullscreen() {
    if (!playerOwnsFullscreen()) return;
    const exit = document.exitFullscreen?.();
    if (exit && typeof exit.catch === "function") void exit.catch(() => {});
  }

  function paintPlayerFullscreen() {
    const button = $("btn-player-fullscreen");
    const stage = playerStage();
    if (!button || !stage) return;
    const open = playerOwnsFullscreen();
    const label = window.t?.(open ? "motion.exitFullscreen" : "motion.fullscreen") || (open ? "Küçült" : "Tam ekran");
    button.textContent = label;
    button.title = label;
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-pressed", String(open));
    button.disabled = !stage.classList.contains("has-video");
  }

  async function togglePlayerFullscreen() {
    const stage = playerStage();
    if (!stage?.classList.contains("has-video")) return;
    try {
      if (playerOwnsFullscreen()) await document.exitFullscreen?.();
      else await stage.requestFullscreen?.();
    } catch {
      /* The browser can reject fullscreen when the document is inactive. */
    }
  }

  function clearPlayer(opts) {
    const quiet = !!(opts && opts.quiet);
    const player = $("player");
    const stage = playerStage();
    exitPlayerFullscreen();
    if (player) {
      player.pause();
      player.removeAttribute("src");
      player.removeAttribute("poster");
      player.load();
    }
    stage?.classList.add("cleared");
    stage?.classList.remove("has-video");
    $("btn-player-close")?.classList.add("hidden");
    $("btn-player-delete")?.classList.add("hidden");
    paintPlayerFullscreen();
    $("btn-reproduce")?.classList.add("hidden");
    $("btn-player-next")?.classList.add("hidden");
    $("btn-player-prev")?.classList.add("hidden");
    $("btn-download")?.setAttribute("href", "#");
    state.playerCleared = true;
    state.selectedJobId = null;
    document.dispatchEvent(new CustomEvent('h3-player-clip', {detail:null}));
    setClipPrompt("");
    if (!quiet) tToast("toast.playerClosed");
  }

  /** FIFO üretim sırası: önce eklenen / düşük batch_index önde. */
  function productionOrderCmp(a, b) {
    const ca = Number(a.created_at) || 0;
    const cb = Number(b.created_at) || 0;
    if (ca !== cb) return ca - cb;
    const ba = Number(a.batch_index) || 0;
    const bb = Number(b.batch_index) || 0;
    if (ba !== bb) return ba - bb;
    return String(a.id || "").localeCompare(String(b.id || ""));
  }

  function queueOrderCmp(a, b) {
    if (a.status !== b.status) return a.status === "running" ? -1 : 1;
    const pa = Number(a.queue_position);
    const pb = Number(b.queue_position);
    if (Number.isFinite(pa) && Number.isFinite(pb) && pa !== pb) return pa - pb;
    return productionOrderCmp(a, b);
  }

  function showPlayerVideo(url, jobId, prompt, downloadName, { autoplay = false } = {}) {
    const player = $("player");
    const stage = playerStage();
    if (!player || !url) return;
    state.playerCleared = false;
    state.selectedJobId = jobId || state.selectedJobId;
    if (prompt !== undefined) setClipPrompt(prompt);
    stage?.classList.remove("cleared");
    stage?.classList.add("has-video");
    $("btn-player-close")?.classList.remove("hidden");
    $("btn-player-delete")?.classList.remove("hidden");
    paintPlayerFullscreen();
    const playUrl = url.split("?")[0];
    const current = String(player.getAttribute("src") || "").split("?")[0];
    player.removeAttribute("poster");
    if (current !== playUrl) player.src = playUrl + (playUrl.includes("?") ? "&" : "?") + "t=" + Date.now();
    if (autoplay) void player.play().catch((error) => {
      if (error.name !== "AbortError") toast(error.message);
    });
    const job =
      (jobId && state.jobs && state.jobs.find((j) => j.id === jobId)) ||
      (jobId && state.galleryItems && state.galleryItems.find((j) => j.id === jobId)) ||
      null;
    if (job && prompt !== undefined) setClipPrompt(prompt, jobProductionMeta(job), job.seed);
    $("btn-reproduce")?.classList.toggle("hidden", !jobId);
    document.dispatchEvent(new CustomEvent('h3-player-clip', {detail:job}));
    const name =
      downloadName ||
      job?.download_name ||
      (jobId
        ? `h3_clip_${String(jobId).replace(/-/g, "").slice(0, 8)}.mp4`
        : "h3_clip.mp4");
    const dl = $("btn-download");
    if (dl) {
      const base = playUrl.split("?")[0];
      dl.href = base + (base.includes("?") ? "&" : "?") + "dl=1";
      dl.setAttribute("download", name);
      dl.removeAttribute("aria-disabled");
    }
    syncPlayerNavigation();
    if (!state.galleryLoaded || !(state.galleryItems || []).some((item) => item.id === jobId)) {
      void refreshPlayerNavigation(jobId);
    }
  }

  function playerVideoItems() {
    const byId = new Map();
    const add = (item) => {
      if (!item?.id || byId.has(item.id)) return;
      const status = String(item.status || "done").toLowerCase();
      const url = item.url || item.output?.url || `/api/gallery/${item.id}/video`;
      if (status !== "done" || !url) return;
      byId.set(item.id, { ...item, url });
    };
    (state.galleryItems || []).forEach(add);
    if (!state.galleryLoaded) (state.jobs || []).forEach(add);
    return [...byId.values()].sort((a, b) => {
      const ta = Number(a.done_at || a.created_at || 0);
      const tb = Number(b.done_at || b.created_at || 0);
      if (tb !== ta) return tb - ta;
      return (Number(b.batch_index) || 0) - (Number(a.batch_index) || 0);
    });
  }

  async function refreshPlayerNavigation(selectedId) {
    try {
      const response = await fetch("/api/gallery");
      if (!response.ok) throw new Error("gallery unavailable");
      const data = await response.json();
      state.galleryItems = Array.isArray(data.items) ? data.items : [];
      state.galleryLoaded = true;
    } catch {
      // Keep in-memory jobs as a fallback while the gallery is unavailable.
    }
    if (!selectedId || state.selectedJobId === selectedId) syncPlayerNavigation();
    return playerVideoItems();
  }

  function adjacentVideoAfterDeletion(items, selectedId, deletedIds) {
    const removed = new Set(deletedIds);
    const index = items.findIndex((item) => item.id === selectedId);
    if (index < 0) return null;
    // The list is newest first: prefer the previous (older) video.
    return items.slice(index + 1).find((item) => !removed.has(item.id)) ||
      items.slice(0, index).reverse().find((item) => !removed.has(item.id)) || null;
  }

  function syncPlayerNavigation(items) {
    const current = state.selectedJobId;
    const list = items || playerVideoItems();
    const index = list.findIndex((item) => item.id === current);
    const hasVideo = index >= 0;
    const next = $("btn-player-next");
    const prev = $("btn-player-prev");
    [next, prev].forEach((button) => button?.classList.toggle("hidden", !hasVideo));
    // Gallery is newest → oldest: left = next/newer, right = previous/older.
    if (next) next.disabled = !hasVideo || index <= 0;
    if (prev) prev.disabled = !hasVideo || index >= list.length - 1;
  }

  async function navigatePlayerVideo(direction) {
    const list = await refreshPlayerNavigation(state.selectedJobId);
    const index = list.findIndex((item) => item.id === state.selectedJobId);
    if (index < 0) return;
    const target = direction === "previous" ? list[index + 1] : list[index - 1];
    if (!target) return;
    showPlayerVideo(target.url, target.id, target.prompt || "", target.download_name || "");
    const meta = `${target.duration != null ? target.duration + tt("sec") + " · " : ""}${target.width || "?"}×${target.height || "?"}`;
    setClipPrompt(target.prompt || "", meta, target.seed);
    syncPlayerNavigation(list);
  }

  function appendDirectorMsg(role, content) {
    const text = (content == null ? "" : String(content)).trimEnd();
    if (!text && role === "assistant") return;
    const log = $("director-log");
    if (!log) return;
    const msg = { role, content: text };
    const session = findSession(state.directorSessionId);
    if (session) {
      session.messages = session.messages || [];
      session.messages.push(msg);
    }
    log.appendChild(createDirectorMessage(role, text));
    log.scrollTop = log.scrollHeight;
  }

  let directorActivityToken = 0;
  let directorActivityTimer;
  let directorActivityStarted = 0;
  let dirThinkActivityToken;

  function updateDirectorActivity(token, stage, detail = "") {
    if (token !== directorActivityToken) return;
    const labels = document.documentElement.lang === "tr"
      ? { thinking: "Düşünüyor", writing: "Yanıtı hazırlıyor", applying: "Uyguluyor", queueing: "Üretime aktarıyor", rewriting: "Planı düzenliyor", connecting: "Yönetmene bağlanıyor" }
      : { thinking: "Thinking", writing: "Preparing response", applying: "Applying", queueing: "Sending to production", rewriting: "Revising the plan", connecting: "Connecting to the director" };
    $("director-activity").hidden = false;
    $("director-activity").dataset.stage = stage;
    $("director-activity-label").textContent = labels[stage] || labels.thinking;
    $("director-activity-detail").textContent = String(detail).slice(0, 180);
  }

  function beginDirectorActivity(stage, detail = "") {
    const token = ++directorActivityToken;
    clearInterval(directorActivityTimer);
    directorActivityStarted = Date.now();
    $("director-activity-elapsed").textContent = "0s";
    updateDirectorActivity(token, stage, detail);
    directorActivityTimer = setInterval(() => {
      $("director-activity-elapsed").textContent = Math.floor((Date.now() - directorActivityStarted) / 1000) + "s";
    }, 1000);
    return token;
  }

  function endDirectorActivity(token) {
    if (token !== directorActivityToken) return;
    clearInterval(directorActivityTimer);
    $("director-activity").hidden = true;
  }

  function createDirectorMessage(role, text) {
    const message = document.createElement("div");
    message.className = `dir-msg ${role}`;
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = role === "user" ? tt("dir.you") : tt("dir.who");
    message.append(who);
    const content = text || tt("dir.empty");
    if (role === "user") {
      message.append(document.createTextNode(content));
      return message;
    }
    const parts = String(content).split(/(\*\*[^*\n]+\*\*)/g);
    for (let index = 0; index < parts.length; index++) {
      const part = parts[index];
      if (index % 2) {
        const emphasis = document.createElement("strong");
        emphasis.textContent = part.slice(2, -2);
        message.append(emphasis);
      } else if (part) {
        message.append(document.createTextNode(part));
      }
    }
    return message;
  }
  let _dirThinkTimer = null;
  let _dirThinkStarted = 0;
  let _dirThinkFull = "";

  function clearDirectorThinking() {
    endDirectorActivity(dirThinkActivityToken);
    if (_dirThinkTimer) {
      clearInterval(_dirThinkTimer);
      _dirThinkTimer = null;
    }
    _dirThinkFull = "";
    document.getElementById("director-thinking")?.remove();
  }

  function beginDirectorThinking(label) {
    clearDirectorThinking();
    dirThinkActivityToken = beginDirectorActivity("thinking", label || "");
    const log = $("director-log");
    if (!log) return null;
    const div = document.createElement("div");
    div.id = "director-thinking";
    div.className = "dir-msg assistant thinking";
    div.innerHTML =
      `<span class="who">${tt("dir.who")}</span>` +
      `<div class="think-meta"><span class="think-dots">${tt("dir.thinkDots")}</span>` +
      `<span class="think-elapsed">0s</span></div>` +
      `<div class="think-body"></div>`;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    _dirThinkStarted = Date.now();
    _dirThinkFull = "";
    const body = div.querySelector(".think-body");
    const elapsed = div.querySelector(".think-elapsed");
    if (label) body.textContent = label;
    else body.textContent = "";
    _dirThinkTimer = setInterval(() => {
      const el = document.getElementById("director-thinking");
      if (!el) return;
      const sec = Math.floor((Date.now() - _dirThinkStarted) / 1000);
      const e = el.querySelector(".think-elapsed");
      if (e) e.textContent = `${sec}s`;
      log.scrollTop = log.scrollHeight;
    }, 1000);
    return div;
  }

  function updateDirectorThinking(ev) {
    const el = document.getElementById("director-thinking");
    if (!el) return;
    const body = el.querySelector(".think-body");
    if (!body) return;
    const type = (ev && ev.type) || "";
    if (type === "thinking") {
      el.classList.add("has-content");
      updateDirectorActivity(dirThinkActivityToken, "thinking");
      _dirThinkFull = (ev.full || _dirThinkFull + (ev.text || "")).slice(-1600);
      body.textContent = _dirThinkFull;
      el.classList.remove("answering");
    } else if (type === "answer") {
      el.classList.add("has-content");
      updateDirectorActivity(dirThinkActivityToken, "writing");
      el.classList.add("answering");
      _dirThinkFull = (_dirThinkFull + (ev.text || "")).slice(-2000);
      body.textContent = _dirThinkFull;
      const dots = el.querySelector(".think-dots");
      if (dots) dots.textContent = tt("dir.writing");
    } else if (type === "status" && ev.text) {
      updateDirectorActivity(dirThinkActivityToken, "thinking", localizeSystemLabel(ev.text));
      if (!_dirThinkFull) body.textContent = localizeSystemLabel(ev.text);
    }
    $("director-log").scrollTop = $("director-log").scrollHeight;
  }

  function renderDirectorMessages(messages) {
    const log = $("director-log");
    if (!log) return;
    const panelWasOpen = !!$("director-shot-panel")?.open;
    log.innerHTML = "";
    for (const m of messages || []) {
      if (m.role === "system") continue;
      const body = m.content;
      if (body == null || String(body).trim() === "") continue;
      appendDirectorMsg(m.role === "user" ? "user" : "assistant", body);
    }
    if (state.directorBrief) {
      renderDirectorShotPanel(state.directorBrief, { open: panelWasOpen });
    }
    log.scrollTop = log.scrollHeight;
  }

  function _shotPromptText(shot) {
    if (!shot || typeof shot !== "object") return "";
    return (
      (shot.h3Prompt || shot.prompt || shot.action || shot.description || "")
    ).toString().trim();
  }

  function renderDirectorShotPanel(brief, opts) {
    const log = $("director-log");
    if (!log) return;
    const shots = (brief && Array.isArray(brief.shots) ? brief.shots : []).filter(Boolean);
    const existing = $("director-shot-panel");
    if (!shots.length) {
      existing?.remove();
      return;
    }
    const keepOpen = opts && typeof opts.open === "boolean"
      ? opts.open
      : !!(existing && existing.open);
    const panel = document.createElement("details");
    panel.id = "director-shot-panel";
    panel.className = "dir-shot-panel";
    panel.open = keepOpen;

    const n = shots.length;
    const need = brief.expectedShotCount || n;
    const clip = brief.clipDurationSec || state.duration || 5;
    const total = brief.totalDurationSec || n * clip;
    const title = (brief.title || brief.logline || "").toString().trim();

    const summary = document.createElement("summary");
    summary.innerHTML =
      `<span class="dir-shot-sum-main">${tf("dir.shotViewMain", { n, extra: need && need !== n ? tf("dir.shotViewExtra", { need }) : "" })}</span>` +
      `<span class="dir-shot-sum-meta">${tf("dir.shotSumMeta", { clip, total, sec: tt("sec") })}</span>`;
    panel.appendChild(summary);

    const body = document.createElement("div");
    body.className = "dir-shot-body";
    if (title) {
      const h = document.createElement("div");
      h.className = "dir-shot-title";
      h.textContent = title;
      body.appendChild(h);
    }
    const hint = document.createElement("p");
    hint.className = "dir-shot-hint muted";
    hint.textContent = tt("dir.shotPanelHint");
    body.appendChild(hint);

    const list = document.createElement("div");
    list.className = "dir-shot-list";
    shots.forEach((shot, i) => {
      const item = document.createElement("article");
      item.className = "dir-shot-item";
      const dur = shot.durationSec || clip;
      const link = (shot.linkToPrev || "standalone").toString();
      const head = document.createElement("div");
      head.className = "dir-shot-head";
      head.textContent = tf("dir.shotHead", { i: i + 1, dur, sec: tt("sec"), link });
      const pre = document.createElement("pre");
      pre.className = "dir-shot-prompt";
      pre.textContent = _shotPromptText(shot) || tt("clip.empty");
      item.appendChild(head);
      if (shot.camera) {
        const cam = document.createElement("div");
        cam.className = "dir-shot-cam muted";
        cam.textContent = shot.camera;
        item.appendChild(cam);
      }
      item.appendChild(pre);
      list.appendChild(item);
    });
    body.appendChild(list);

    const actions = document.createElement("div");
    actions.className = "dir-shot-actions";
    const btnRw = document.createElement("button");
    btnRw.type = "button";
    btnRw.className = "btn-secondary";
    btnRw.textContent = tt("plan.rewrite");
    btnRw.onclick = (e) => {
      e.preventDefault();
      e.stopPropagation();
      void rewriteDirectorShots();
    };
    const btnQ = document.createElement("button");
    btnQ.type = "button";
    btnQ.className = "cta";
    btnQ.textContent = queueBtnLabel(n);
    btnQ.onclick = (e) => {
      e.preventDefault();
      e.stopPropagation();
      applyBrief(true);
    };
    actions.appendChild(btnRw);
    actions.appendChild(btnQ);
    const btnClose = document.createElement("button");
    btnClose.type = "button";
    btnClose.className = "btn-ghost";
    btnClose.textContent = tt("dir.closeKeep");
    btnClose.onclick = (e) => {
      e.preventDefault();
      e.stopPropagation();
      panel.open = false;
      $("director-msg")?.focus();
    };
    const btnPlan = document.createElement("button");
    btnPlan.type = "button";
    btnPlan.className = "btn-secondary";
    btnPlan.textContent = tt("dir.editPlan");
    btnPlan.onclick = (e) => {
      e.preventDefault();
      e.stopPropagation();
      setDirectorTab("plan");
    };
    actions.appendChild(btnPlan);
    actions.appendChild(btnClose);
    body.appendChild(actions);

    panel.appendChild(body);
    existing?.remove();
    log.appendChild(panel);
    log.scrollTop = log.scrollHeight;
  }

  function applyCinemaFromDirector(data) {
    const cine = data && data.cinema;
    // Never resurrect cards from a null/stale cinema payload
    if (!cine || typeof cine !== "object") return;
    if (!Array.isArray(cine.characters) && !Array.isArray(cine.locations) && !Array.isArray(cine.shots)) {
      return;
    }
    const base = emptyCinema();
    state.cinema = {
      ...base,
      ...cine,
      setup: { ...base.setup, ...(cine.setup || {}) },
      audio: { ...base.audio, ...(cine.audio || {}) },
    };
    renderCinema();
    toast(
      tf("cinema.roleDone", {
        c: (state.cinema.characters || []).length,
        l: (state.cinema.locations || []).length,
        s: (state.cinema.shots || []).length,
      })
    );
  }

  function scrubDirectorBriefName(name) {
    const n = String(name || "").trim().toLowerCase();
    if (!n || !state.directorBrief) return;
    const brief = { ...state.directorBrief };
    const filterNamed = (arr) =>
      (Array.isArray(arr) ? arr : []).filter(
        (x) => String((x && x.name) || "").trim().toLowerCase() !== n
      );
    brief.characters = filterNamed(brief.characters);
    brief.locations = filterNamed(brief.locations);
    state.directorBrief = brief;
    if ((brief.shots || []).length) {
      renderDirectorShotPanel(brief, { open: !!$("director-shot-panel")?.open });
      if (state.directorTab === "plan") renderDirectorPlanBoard();
    }
  }

  function syncDirectorBriefFromResponse(data) {
    if (!handmadeSceneWorkflow()) applyCinemaFromDirector(data);
    const brief = data && data.brief;
    if (data?.ready) fillHandmadeSections(brief);
    const shots = brief && Array.isArray(brief.shots) ? brief.shots : [];
    if (shots.length) {
      state.directorBrief = brief;
      renderDirectorShotPanel(brief, { open: !!$("director-shot-panel")?.open });
      if (state.directorTab === "plan") renderDirectorPlanBoard();
      return;
    }
    if (data && data.ready === false && !shots.length) {
      // Don't wipe an existing brief on a casual reply that omitted brief
      if (!state.directorBrief) return;
    }
    if (data && data.ready && !shots.length && state.directorBrief) {
      renderDirectorShotPanel(state.directorBrief);
    }
  }

  function hydratePlanFromCinema() {
    if ((state.directorBrief?.shots || []).length) return;
    const c = typeof ensureCinema === "function" ? ensureCinema() : state.cinema;
    const shots = (c && c.shots) || [];
    if (!shots.length) return;
    const clip = Number(c.duration) || state.duration || 5;
    state.directorBrief = {
      logline: c.title || "",
      clipDurationSec: clip,
      expectedShotCount: shots.length,
      shots: shots.map((s, i) => ({
        durationSec: clip,
        camera: "",
        action: "",
        dialogue: [],
        h3Prompt: s.text || "",
        linkToPrev: s.mode === "continue" ? "continue" : "standalone",
      })),
    };
  }

  function renderDirectorPlanBoard() {
    const host = $("director-plan-shots");
    const meta = $("director-plan-meta");
    if (!host) return;
    hydratePlanFromCinema();
    const brief = state.directorBrief || {};
    const shots = Array.isArray(brief.shots) ? brief.shots : [];
    const clip = brief.clipDurationSec || state.duration || 5;
    const n = shots.length;
    if (meta) {
      const title = (brief.logline || brief.title || "").toString().trim();
      meta.textContent = n
        ? `${n} shot · ${clip}${tt("sec")}` + (title ? ` · ${title}` : "")
        : tt("plan.empty");
    }
    if (!n) {
      host.innerHTML = '<p class="muted">' + tt("plan.boardEmpty") + "</p>";
      return;
    }
    host.innerHTML = shots
      .map((shot, i) => {
        const link = (shot.linkToPrev || "standalone").toString();
        const prompt = _shotPromptText(shot);
        return (
          '<article class="dir-plan-shot" data-idx="' +
          i +
          '">' +
          '<div class="dir-plan-shot-head"><span>Shot ' +
          (i + 1) +
          '</span><button type="button" class="btn-ghost dir-plan-shot-del" title="' +
          htmlEsc(tt("cinema.del")) +
          '">' +
          htmlEsc(tt("cinema.del")) +
          "</button></div>" +
          "<label>" +
          tt("plan.link") +
          ' <select data-field="link">' +
          '<option value="standalone"' +
          (link === "standalone" ? " selected" : "") +
          ">" +
          tt("plan.new") +
          "</option>" +
          '<option value="continue"' +
          (link === "continue" ? " selected" : "") +
          ">" +
          tt("plan.cont") +
          "</option>" +
          "</select></label>" +
          "<label>" +
          tt("plan.prompt") +
          ' <textarea rows="6" data-field="h3Prompt" placeholder="' +
          htmlEsc(tt("cinema.shotWhat")) +
          '">' +
          htmlEsc(prompt) +
          "</textarea></label>" +
          "</article>"
        );
      })
      .join("");
  }

  function collectPlanShotsFromDom() {
    const host = $("director-plan-shots");
    if (!host) return [];
    const clip = (state.directorBrief && state.directorBrief.clipDurationSec) || state.duration || 5;
    return [...host.querySelectorAll(".dir-plan-shot")].map((el, i) => {
      const prompt = (el.querySelector("[data-field=h3Prompt]")?.value || "").trim();
      return {
        durationSec: clip,
        camera: "",
        action: "",
        dialogue: [],
        h3Prompt: prompt,
        linkToPrev:
          el.querySelector("[data-field=link]")?.value || "standalone",
      };
    });
  }

  function deletePlanShot(idx) {
    const brief = state.directorBrief || {};
    const shots = Array.isArray(brief.shots) ? brief.shots.slice() : [];
    if (idx < 0 || idx >= shots.length) return;
    shots.splice(idx, 1);
    state.directorBrief = { ...brief, shots };
    renderDirectorPlanBoard();
    if (state.directorBrief.shots.length) {
      renderDirectorShotPanel(state.directorBrief, { open: !!$("director-shot-panel")?.open });
    } else {
      $("director-shot-panel")?.remove();
    }
  }

  async function saveDirectorPlan(applyCinema) {
    if (!state.directorSessionId) {
      tToast("toast.directorTalkFirst");
      return;
    }
    const shots = collectPlanShotsFromDom();
    if (!shots.length) {
      tToast("toast.noShotsToSave");
      return;
    }
    try {
      const r = await fetch("/api/director/plan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: state.directorSessionId,
          brief: state.directorBrief || {},
          shots,
          apply_cinema: !!applyCinema,
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (data.brief) state.directorBrief = data.brief;
      state.directorReady = !!data.ready;
      const session = findSession(state.directorSessionId);
      if (session && data.brief) {
        session.brief = data.brief;
        session.ready = !!data.ready;
      }
      setDirectorReadyUi(state.directorReady, data.shot_count || shots.length);
      renderDirectorPlanBoard();
      if (data.cinema) {
        state.cinema = { ...ensureCinema(), ...data.cinema };
        if (typeof renderCinema === "function") renderCinema();
      }
      tToast(applyCinema ? "toast.planSavedCinema" : "toast.planSaved");
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  function setDirectorUi(online, detail) {
    state.directorOnline = !!online;
    const st = $("director-status");
    st.textContent = detail;
    st.classList.toggle("on", !!online);
    st.classList.toggle("off", !online);
    // Input always typeable — only Send locks while busy (offline still allows drafting)
    $("director-msg").disabled = false;
    $("director-msg").readOnly = !!state.directorBusy;
    $("btn-director-send").disabled = !!state.directorBusy;
    document.querySelectorAll("#director-chips .chip").forEach((b) => {
      b.disabled = !!state.directorBusy;
    });
    // Sahne / Proje chips stay clickable while director thinks
    document.querySelectorAll("#scene-purpose-chips .chip, #scene-style-chips .chip").forEach((b) => {
      b.disabled = false;
    });
  }

  const LLM_KEY_FIELDS = [
    { id: "llm-openai-key", set: "openai_api_key_set", mask: "openai_api_key_masked", body: "openai_api_key" },
    { id: "llm-nvidia-key", set: "nvidia_api_key_set", mask: "nvidia_api_key_masked", body: "nvidia_api_key" },
    { id: "llm-gemini-key", set: "gemini_api_key_set", mask: "gemini_api_key_masked", body: "gemini_api_key" },
    { id: "llm-grok-key", set: "grok_api_key_set", mask: "grok_api_key_masked", body: "grok_api_key" },
    { id: "llm-claude-key", set: "claude_api_key_set", mask: "claude_api_key_masked", body: "claude_api_key" },
  ];

  const LLM_PROVIDER_KEY_SET = {
    openai: "openai_api_key_set",
    nvidia: "nvidia_api_key_set",
    gemini: "gemini_api_key_set",
    grok: "grok_api_key_set",
    claude: "claude_api_key_set",
  };

  function llmPubHasKey(pub, provider) {
    const p = (provider || "").toLowerCase();
    if (p === "ollama" || p === "lmstudio" || p === "llamacpp") return true;
    const field = LLM_PROVIDER_KEY_SET[p];
    return !!(field && pub && pub[field]);
  }

  const LOCAL_LLM_URLS = {
    ollama: {
      wrap: "llm-ollama-url-wrap",
      input: "llm-ollama-url",
      field: "ollama_base_url",
      ph: "http://127.0.0.1:11434",
    },
    lmstudio: {
      wrap: "llm-lmstudio-url-wrap",
      input: "llm-lmstudio-url",
      field: "lmstudio_base_url",
      ph: "http://127.0.0.1:1234/v1",
    },
    llamacpp: {
      wrap: "llm-llamacpp-url-wrap",
      input: "llm-llamacpp-url",
      field: "llamacpp_base_url",
      ph: "http://127.0.0.1:8080/v1",
    },
  };

  function syncLocalLlmUrlWraps(prov, pub) {
    const p = (prov || "ollama").toLowerCase();
    for (const [id, spec] of Object.entries(LOCAL_LLM_URLS)) {
      $(spec.wrap)?.classList.toggle("hidden", p !== id);
      const el = $(spec.input);
      if (el && pub && el.dataset.dirty !== "1") {
        el.value = pub[spec.field] || "";
        el.placeholder = spec.ph;
      }
    }
  }

  function _urlBodyForProvider(provider) {
    const spec = LOCAL_LLM_URLS[(provider || "").toLowerCase()];
    if (!spec) return {};
    const el = $(spec.input);
    return el ? { [spec.field]: (el.value || "").trim() } : {};
  }

  function syncProviderSelects(prov) {
    const p = (prov || "ollama").toLowerCase();
    if ($("llm-provider")) $("llm-provider").value = p;
    if ($("llm-provider-settings")) $("llm-provider-settings").value = p;
    syncLocalLlmUrlWraps(p, state.llmPub);
  }

  function syncModelSelects(model) {
    const m = (model || "").trim();
    if (!m) return;
    if ($("director-model")) $("director-model").value = m;
    if ($("director-model-settings")) $("director-model-settings").value = m;
  }

  function syncLlmKeyFields(pub) {
    if (!pub) return;
    for (const f of LLM_KEY_FIELDS) {
      const el = $(f.id);
      if (!el) continue;
      if (el.dataset.dirty === "1" && el.value.trim()) continue;
      if (pub[f.set]) {
        const mask = pub[f.mask] || tt("llm.keySaved");
        el.value = "";
        el.placeholder = "✓ " + mask + " (" + tt("llm.keySavedHint") + ")";
        el.classList.add("key-saved");
      } else {
        el.classList.remove("key-saved");
      }
    }
  }

  const FALLBACK_LLM_MODELS = {
    openai: ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1", "o4-mini"],
    nvidia: [
      "minimaxai/minimax-m3",
      "meta/llama-3.3-70b-instruct",
      "meta/llama-3.1-70b-instruct",
      "meta/llama-3.1-8b-instruct",
      "google/gemma-2-9b-it",
      "mistralai/mistral-nemo-12b-instruct",
    ],
    gemini: [
      "gemini-3.6-flash",
      "gemini-3.5-flash",
      "gemini-3.1-flash-lite",
      "gemini-3-flash-preview",
      "gemini-2.5-flash",
      "gemini-2.5-pro",
    ],
    grok: ["grok-3-mini", "grok-3", "grok-2-latest"],
    claude: [
      "claude-sonnet-4-20250514",
      "claude-3-5-haiku-latest",
      "claude-3-5-sonnet-latest",
      "claude-opus-4-20250514",
    ],
  };

  function _fillModelSelect(sel, models, preferred, opts) {
    if (!sel) return "";
    const reset = !!(opts && opts.reset);
    const prev = reset ? "" : sel.value;
    const list = [...(models || [])];
    const want = (prev || preferred || list[0] || "").trim();
    if (want && !list.includes(want)) list.unshift(want);
    sel.innerHTML = "";
    if (!list.length) {
      sel.innerHTML = `<option value="">${tt("llm.noModel")}</option>`;
      return "";
    }
    let picked = false;
    for (const name of list) {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      if (name === want) {
        opt.selected = true;
        picked = true;
      }
      sel.appendChild(opt);
    }
    if (!picked && sel.options.length) sel.options[0].selected = true;
    return (sel.options[sel.selectedIndex] && sel.options[sel.selectedIndex].value) || want || "";
  }

  function _selectedLlmProvider(which) {
    const fromDirector =
      ($("llm-provider") && $("llm-provider").value) ||
      ($("llm-provider-settings") && $("llm-provider-settings").value) ||
      "ollama";
    const fromSettings =
      ($("llm-provider-settings") && $("llm-provider-settings").value) ||
      ($("llm-provider") && $("llm-provider").value) ||
      "ollama";
    const pick = which === "settings" ? fromSettings : fromDirector;
    return String(pick).toLowerCase();
  }

  function _unsavedLlmKeyForProvider(provider) {
    const p = (provider || "").toLowerCase();
    const fieldByProv = {
      openai: "llm-openai-key",
      nvidia: "llm-nvidia-key",
      gemini: "llm-gemini-key",
      grok: "llm-grok-key",
      claude: "llm-claude-key",
    };
    const id = fieldByProv[p];
    if (!id) return "";
    const el = $(id);
    if (!el || el.dataset.dirty !== "1") return "";
    return (el.value || "").trim();
  }

  function _catalogForProvider(prov, pub) {
    const p = (prov || "ollama").toLowerCase();
    const cfg = pub || state.llmPub || {};
    if (p === "openai") {
      return {
        models: cfg.openai_models || FALLBACK_LLM_MODELS.openai,
        preferred: cfg.openai_model,
      };
    }
    if (p === "nvidia") {
      return {
        models: cfg.nvidia_models || FALLBACK_LLM_MODELS.nvidia,
        preferred: cfg.nvidia_model,
      };
    }
    if (p === "gemini") {
      return {
        models: cfg.gemini_models || FALLBACK_LLM_MODELS.gemini,
        preferred: cfg.gemini_model,
      };
    }
    if (p === "grok") {
      return {
        models: cfg.grok_models || FALLBACK_LLM_MODELS.grok,
        preferred: cfg.grok_model,
      };
    }
    if (p === "claude") {
      return {
        models: cfg.claude_models || FALLBACK_LLM_MODELS.claude,
        preferred: cfg.claude_model,
      };
    }
    if (p === "lmstudio") {
      return { models: state.lmstudioModels || [], preferred: cfg.lmstudio_model };
    }
    if (p === "llamacpp") {
      return { models: state.llamacppModels || [], preferred: cfg.llamacpp_model };
    }
    return { models: state.ollamaModels || [], preferred: cfg.ollama_model };
  }

  function fillDirectorModelsForProvider(prov, pub, opts) {
    const p = (prov || "ollama").toLowerCase();
    const useLive = opts && opts.liveModels && opts.liveModels.length;
    const cat = _catalogForProvider(p, pub);
    const models = useLive ? opts.liveModels : cat.models;
    const preferred =
      (opts && opts.preferred) ||
      cat.preferred ||
      (models && models[0]) ||
      "";
    const reset = !(opts && opts.keepSelection);
    const m1 = _fillModelSelect($("director-model"), models, preferred, { reset });
    const m2 = _fillModelSelect($("director-model-settings"), models, preferred, { reset });
    syncModelSelects(m1 || m2 || preferred);
  }

  function _setModelSelectLoading() {
    const label = tt("llm.loadingModels");
    for (const id of ["director-model", "director-model-settings"]) {
      const sel = $(id);
      if (!sel) continue;
      sel.innerHTML = `<option value="">${label}</option>`;
    }
  }

  function _rememberLiveModels(prov, models) {
    const p = (prov || "").toLowerCase();
    if (!models || !models.length) return;
    if (p === "ollama") state.ollamaModels = models;
    else if (p === "lmstudio") state.lmstudioModels = models;
    else if (p === "llamacpp") state.llamacppModels = models;
    else if (state.llmPub) {
      const key = p + "_models";
      if (state.llmPub[key] || p === "openai" || p === "nvidia" || p === "gemini" || p === "grok" || p === "claude") {
        state.llmPub[key] = models;
      }
    }
  }

  function _draftUrlForProvider(prov) {
    const spec = LOCAL_LLM_URLS[(prov || "").toLowerCase()];
    if (!spec) return "";
    return ($(spec.input)?.value || "").trim();
  }

  async function fetchLlmModels(prov) {
    const p = String(prov || "ollama").toLowerCase();
    const q = new URLSearchParams({ provider: p });
    const url = _draftUrlForProvider(p);
    if (url) q.set("base_url", url);
    const r = await fetch("/api/llm/models?" + q.toString());
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(errDetail(data));
    return data;
  }

  async function ensureLlmPub(opts) {
    const fresh = !!(opts && opts.fresh);
    if (
      !fresh &&
      state.llmPub &&
      (state.llmPub.gemini_models || state.llmPub.openai_models)
    ) {
      return state.llmPub;
    }
    try {
      const d = await fetch("/api/llm/settings").then((r) => r.json());
      state.llmPub = d;
      return d;
    } catch {
      return state.llmPub || {};
    }
  }

  async function onLlmProviderChanged(prov) {
    const p = String(prov || "ollama").toLowerCase();
    state.llmDraftProvider = p;
    const seq = ++state.llmModelsSeq;
    syncProviderSelects(p);
    const pub = await ensureLlmPub();
    if (state.llmModelsSeq !== seq) return;
    syncLlmSettingsUi({ ...pub, provider: p }, { provider: p });
    const cat = _catalogForProvider(p, pub);
    const local = p === "ollama" || p === "lmstudio" || p === "llamacpp";
    if (local && !(cat.models && cat.models.length)) {
      _setModelSelectLoading();
    } else {
      fillDirectorModelsForProvider(p, pub, { keepSelection: false });
    }
    try {
      const live = await fetchLlmModels(p);
      if (state.llmModelsSeq !== seq || state.llmDraftProvider !== p) return;
      if (live.models && live.models.length) {
        _rememberLiveModels(p, live.models);
        fillDirectorModelsForProvider(p, state.llmPub || pub, {
          liveModels: live.models,
          preferred: live.preferred,
          keepSelection: false,
        });
      } else if (local) {
        fillDirectorModelsForProvider(p, pub, { keepSelection: false });
      }
    } catch {
      if (state.llmModelsSeq === seq) {
        fillDirectorModelsForProvider(p, pub, { keepSelection: false });
      }
    }
  }

  function syncLlmSettingsUi(pub, probe) {
    const prov = (pub && pub.provider) || (probe && probe.provider) || "ollama";
    syncProviderSelects(prov);
    syncLocalLlmUrlWraps(prov, pub);
    const prodModelWrap = $("llm-prod-model-wrap");
    if (prodModelWrap) prodModelWrap.classList.remove("hidden");
    for (const f of LLM_KEY_FIELDS) {
      const el = $(f.id);
      if (!el || !pub) continue;
      if (pub[f.set] && !el.dataset.dirty) {
        const mask = pub[f.mask] || tt("llm.keySaved");
        el.placeholder = "✓ " + mask + " (" + tt("llm.keySavedHint") + ")";
        el.classList.add("key-saved");
      } else if (!el.dataset.dirty) {
        el.classList.remove("key-saved");
      }
    }
    syncLlmKeyFields(pub);
    const ready = {
      openai: pub && pub.openai_api_key_set,
      nvidia: pub && pub.nvidia_api_key_set,
      gemini: pub && pub.gemini_api_key_set,
      grok: pub && pub.grok_api_key_set,
      claude: pub && pub.claude_api_key_set,
    };
    const tips = {
      ollama: tt("llm.tip.ollama"),
      lmstudio: tt("llm.tip.lmstudio"),
      llamacpp: tt("llm.tip.llamacpp"),
      openai: ready.openai ? tt("llm.tip.openaiReady") : tt("llm.tip.openai"),
      nvidia: ready.nvidia ? tt("llm.tip.nvidiaReady") : tt("llm.tip.nvidia"),
      gemini: ready.gemini ? tt("llm.tip.geminiReady") : tt("llm.tip.gemini"),
      grok: ready.grok ? tt("llm.tip.grokReady") : tt("llm.tip.grok"),
      claude: ready.claude ? tt("llm.tip.claudeReady") : tt("llm.tip.claude"),
    };
    const hint = $("llm-settings-hint");
    if (hint) hint.textContent = tips[prov] || tt("llm.tipFallback");
    const prodHint = $("llm-prod-hint");
    if (prodHint) {
      prodHint.textContent = tf("llm.prodNow", { provider: prov });
    }
  }

  function _modelBodyForProvider(provider, model) {
    if (!model) return {};
    if (provider === "openai") return { openai_model: model };
    if (provider === "nvidia") return { nvidia_model: model };
    if (provider === "gemini") return { gemini_model: model };
    if (provider === "grok") return { grok_model: model };
    if (provider === "claude") return { claude_model: model };
    if (provider === "lmstudio") return { lmstudio_model: model };
    if (provider === "llamacpp") return { llamacpp_model: model };
    return { ollama_model: model };
  }

  async function _postLlmSettings(body) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 90000);
    try {
      const r = await fetch("/api/llm/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: ctrl.signal,
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      return data;
    } catch (e) {
      if (e && e.name === "AbortError") {
        throw new Error(tt("err.timeout90"));
      }
      throw e;
    } finally {
      clearTimeout(timer);
    }
  }

  function _setLlmBtnBusy(id, busy, busyLabelKey, idleLabelKey) {
    const btn = $(id);
    if (!btn) return;
    if (busy) {
      btn.dataset.busy = "1";
      btn.disabled = true;
      btn.textContent = tt(busyLabelKey) || btn.textContent;
    } else {
      delete btn.dataset.busy;
      btn.disabled = false;
      btn.textContent = tt(idleLabelKey) || btn.textContent;
    }
  }

  function _applyLlmProbeToDirectorUi(data, provider, model) {
    const prov = (data.provider || provider || "ollama").toLowerCase();
    const activeModel =
      model ||
      data.default_model ||
      _catalogForProvider(prov, data).preferred ||
      "model";
    state.llmProvider = prov;
    state.directorOnline = !!data.online;
    state.directorOfflineDetail = data.detail || "";
    if (data.online) {
      const nvidiaWarn = _directorNvidiaStatusLabel(activeModel, data.detail);
      setDirectorUi(
        true,
        nvidiaWarn || `${prov} · ${activeModel}`
      );
    } else {
      setDirectorUi(false, tf("dir.offline", { provider: prov }));
    }
  }

  /** Production drawer: switch active provider/model — uses keys already saved in Ayarlar. */
  async function saveLlmProviderOnly() {
    if ($("btn-llm-provider-save")?.dataset.busy === "1") return;
    const provider = _selectedLlmProvider("director");
    syncProviderSelects(provider);
    const model =
      ($("director-model") && $("director-model").value) ||
      ($("director-model-settings") && $("director-model-settings").value) ||
      "";
    syncModelSelects(model);
    _setLlmBtnBusy("btn-llm-provider-save", true, "ayar.llmApplying", "ayar.llmApply");
    const activity = beginDirectorActivity("connecting");
    try {
      let pub = await ensureLlmPub({ fresh: true });
      const unsavedKey = _unsavedLlmKeyForProvider(provider);
      if (!llmPubHasKey(pub, provider)) {
        if (unsavedKey) {
          directorLlmFeedback(
            tf("toast.llmKeyDirty", { provider }),
            "warn"
          );
          return;
        }
        directorLlmFeedback(
          tf("toast.llmNeedKey", { provider }),
          "warn"
        );
        return;
      }
      const data = await _postLlmSettings({
        provider,
        ..._modelBodyForProvider(provider, model),
        ..._urlBodyForProvider(provider),
      });
      state.llmPub = data;
      state.llmDraftProvider = (data.provider || provider || "").toLowerCase();
      syncProviderSelects(data.provider || provider);
      syncLlmKeyFields(data);
      const activeModel =
        model ||
        data.default_model ||
        _catalogForProvider(data.provider || provider, data).preferred;
      fillDirectorModelsForProvider(data.provider || provider, data, {
        liveModels: data.models,
        preferred: activeModel,
        keepSelection: true,
      });
      const msg = data.online
        ? data.detail && String(data.detail).startsWith("default_model_unavailable")
          ? _directorNvidiaStatusLabel(activeModel, data.detail) ||
            tf("toast.llmOn", {
              provider: data.provider || provider,
              model: data.default_model || activeModel || "ok",
            })
          : tf("toast.llmOn", {
              provider: data.provider || provider,
              model: data.default_model || activeModel || "ok",
            })
        : tf("toast.llmOff", { detail: data.detail || "?" });
      directorLlmFeedback(msg, data.online ? "ok" : "warn");
      _applyLlmProbeToDirectorUi(data, provider, activeModel);
    } catch (e) {
      directorLlmFeedback(String(e.message || e), "err");
    } finally {
      _setLlmBtnBusy("btn-llm-provider-save", false, "ayar.llmApplying", "ayar.llmApply");
      endDirectorActivity(activity);
    }
    void refreshDirectorStatus();
  }

  /** Top-right Settings: save API keys + provider. */
  async function saveLlmSettings() {
    if ($("btn-llm-save")?.dataset.busy === "1") return;
    const provider = _selectedLlmProvider("settings");
    const body = { provider };
    const model =
      ($("director-model-settings") && $("director-model-settings").value) ||
      ($("director-model") && $("director-model").value);
    const urlIn = $("llm-ollama-url");
    if (urlIn) body.ollama_base_url = urlIn.value.trim();
    const lmsIn = $("llm-lmstudio-url");
    if (lmsIn) body.lmstudio_base_url = lmsIn.value.trim();
    const llcIn = $("llm-llamacpp-url");
    if (llcIn) body.llamacpp_base_url = llcIn.value.trim();
    for (const f of LLM_KEY_FIELDS) {
      const el = $(f.id);
      if (el && el.value.trim()) body[f.body] = el.value.trim();
    }
    const oa = $("llm-openai-key");
    const nv = $("llm-nvidia-key");
    if (oa && nv && /^nvapi-/i.test((oa.value || "").trim()) && !(nv.value || "").trim()) {
      body.nvidia_api_key = oa.value.trim();
      body.openai_api_key = "";
      body.provider = "nvidia";
    }
    Object.assign(body, _modelBodyForProvider(provider, model));
    _setLlmBtnBusy("btn-llm-save", true, "settings.saveApiBusy", "settings.saveApi");
    try {
      const data = await _postLlmSettings(body);
      state.llmPub = data;
      state.llmDraftProvider = (data.provider || provider || "").toLowerCase();
      syncProviderSelects(data.provider || provider);
      syncLlmKeyFields(data);
      for (const f of LLM_KEY_FIELDS) {
        const el = $(f.id);
        if (el && el.value.trim()) {
          el.value = "";
          delete el.dataset.dirty;
        }
      }
      if (urlIn) delete urlIn.dataset.dirty;
      if (lmsIn) delete lmsIn.dataset.dirty;
      if (llcIn) delete llcIn.dataset.dirty;
      fillDirectorModelsForProvider(data.provider || provider, data, {
        liveModels: data.models,
        preferred:
          model ||
          data.default_model ||
          _catalogForProvider(data.provider || provider, data).preferred,
        keepSelection: true,
      });
      syncLlmSettingsUi(data, data);
      toast(
        data.online
          ? tf("toast.llmSavedOn", { provider: data.provider, model: data.default_model || "ok" })
          : tf("toast.llmSavedOff", { detail: data.detail || "?" })
      );
      _applyLlmProbeToDirectorUi(data, provider, model);
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      _setLlmBtnBusy("btn-llm-save", false, "settings.saveApiBusy", "settings.saveApi");
    }
    void refreshDirectorStatus();
  }

  function _directorNvidiaStatusLabel(activeModel, detail) {
    const d = String(detail || "");
    if (!d.startsWith("default_model_unavailable")) return null;
    if (/429|too many requests/i.test(d)) {
      return (
        tf("dir.nvidiaRateLimit", { model: activeModel })
      );
    }
    return (
      tf("dir.nvidiaModelDown", { model: activeModel })
    );
  }

  async function refreshDirectorStatus() {
    try {
      const s = await fetch("/api/director/status?lang=" + encodeURIComponent(uiLang())).then((r) => r.json());
      const provider = s.provider || (s.llm && s.llm.provider) || "ollama";
      state.llmProvider = provider;
      state.directorOfflineDetail = s.detail || "";
      if (s.llm) state.llmPub = s.llm;
      const models = s.models || [];
      if (provider === "ollama") state.ollamaModels = models;
      if (provider === "lmstudio") state.lmstudioModels = models;
      if (provider === "llamacpp") state.llamacppModels = models;
      const draft = (state.llmDraftProvider || "").toLowerCase();
      const browsing = draft && draft !== String(provider || "").toLowerCase();
      let savedModel = "";
      if (!browsing) {
        state.llmDraftProvider = String(provider || "").toLowerCase();
        syncProviderSelects(provider);
        syncLlmSettingsUi(s.llm || {}, s);
        const cat = _catalogForProvider(provider, s.llm || state.llmPub);
        savedModel = cat.preferred;
        fillDirectorModelsForProvider(provider, s.llm || state.llmPub, {
          liveModels: models,
          preferred: savedModel || s.default_model,
          keepSelection: true,
        });
      } else {
        syncLlmKeyFields(s.llm || state.llmPub);
      }
      const activeModel = browsing
        ? (s.default_model || "model")
        : (
            ($("director-model") && $("director-model").value) ||
            savedModel ||
            s.default_model ||
            "model"
          );
      if (s.online) {
        const nvidiaWarn = _directorNvidiaStatusLabel(activeModel, s.detail);
        state.directorOfflineDetail = nvidiaWarn ? s.detail || "" : "";
        const label = state.directorReady
          ? tt("dir.briefReady")
          : state.directorBusy
            ? tt("dir.thinkingStatus")
            : nvidiaWarn || `${provider} · ${activeModel}`;
        setDirectorUi(true, label);
        if (!$("director-log").children.length && s.opening && !state.directorSessions.length) {
          appendDirectorMsg("assistant", document.documentElement.lang === "tr"
            ? "Ne yapmak istediğini anlat. Açık bölümün ayarları ve referanslarıyla bir plan hazırlayıp aynı bölümde üretime aktarabilirim."
            : "Tell me what you want to create. I can prepare a plan using the active workspace's settings and references, then send it to production there.");
        }
      } else {
        const why = s.detail || "";
        let msg = tf("dir.offline", { provider });
        let help = tt("llm.helpOff");
        if (why === "api_key_missing") {
          help = tt("llm.help." + provider) || help;
        } else if (
          (provider === "ollama" || provider === "lmstudio" || provider === "llamacpp") &&
          why === "connect_refused"
        ) {
          help = tt("llm.help." + provider + "Refused") || help;
        } else if (
          (provider === "ollama" || provider === "lmstudio" || provider === "llamacpp") &&
          why === "timeout"
        ) {
          help = tt("llm.help." + provider + "Timeout") || help;
        } else if (why && why !== "offline") {
          help = `${provider}: ${why}`;
        }
        setDirectorUi(false, msg);
        if (!$("director-log").children.length && !state.directorSessions.length) {
          appendDirectorMsg("assistant", help);
        }
      }
    } catch {
      state.directorOfflineDetail = "";
      setDirectorUi(false, tt("llm.help.noApi"));
    }
  }

  function localizeSystemLabel(value) {
    const text = String(value || "");
    const labels = {"sırada": "ui.progress0", "tekrar sırada": "ui.progress1", "sırada (yeniden)": "ui.progress2", "iptal": "ui.progress3", "hata": "ui.progress4", "bitti": "ui.progress5", "Qwen görseli üretiliyor": "ui.progress6", "Comfy örnekliyor": "ui.progress7", "Comfy kuyruğunda": "ui.progress8", "çıktı bekleniyor": "ui.progress9", "Comfy’nin işi alması bekleniyor": "ui.progress10", "Yönetmen düşünüyor…": "ui.progress11", "Yeniden deniyor…": "ui.progress12", "kesildi — yeniden sırada": "ui.progress13", "Comfy’de sürüyor — yeniden bağlanılacak": "ui.progress14", "Comfy çıktısı bulundu — galeriye alınıyor": "ui.progress15", "bitti (Comfy çıktısı kurtarıldı)": "ui.progress16",
      "queued": "ui.progress0", "queued again": "ui.progress1", "queued (again)": "ui.progress2", "cancelled": "ui.progress3", "error": "ui.progress4", "done": "ui.progress5", "Comfy sampling": "ui.progress7", "In Comfy queue": "ui.progress8", "waiting for output": "ui.progress9", "Waiting for Comfy to pick up the job": "ui.progress10", "interrupted — queued again": "ui.progress13", "Still running in Comfy — reconnecting": "ui.progress14", "Comfy output found — adding to gallery": "ui.progress15", "done (Comfy output recovered)": "ui.progress16"};
    const parts = text.split(" · ");
    const sampling = /^(?:örnekleme|sampling) (\d+)\/(\d+)$/.exec(parts[0]);
    if (sampling) parts[0] = tf("ui.samplingCount", {step:sampling[1], max:sampling[2]});
    else if (labels[parts[0]]) parts[0] = tt(labels[parts[0]]);
    return parts.join(" · ");
  }

  function errDetail(data) {
    if (data == null) return "hata";
    const d = data.detail;
    if (typeof d === "string" && d.trim()) return d;
    if (typeof d === "object" && d !== null) {
      if (typeof d.code === "string" && d.code.startsWith("lora.")) return tt(d.code);
      if (typeof d.code === "string" && d.code.startsWith("sketch.")) {
        return tf(d.code, { files: (Array.isArray(d.missing) ? d.missing : []).join(", ") });
      }
      if (typeof d.code === "string" && d.code.startsWith("game.")) return tf(d.code, { detail: d.detail || "" });
      if (typeof d.message === "string" && d.message.trim()) return d.message;
      if (typeof d.detail === "string" && d.detail.trim()) return d.detail;
      const s = JSON.stringify(d);
      if (s && s !== "{}") return s;
    }
    if (Array.isArray(d)) return d.map((x) => x.msg || JSON.stringify(x)).join("; ");
    if (typeof data.message === "string" && data.message.trim()) return data.message;
    const s = JSON.stringify(data);
    return s && s !== "{}" ? s : tt("err.requestFailed");
  }

  function formatStreamError(detail) {
    if (detail == null) return tt("err.directorStream");
    if (typeof detail === "string") return detail.trim() || tt("err.directorStream");
    if (typeof detail === "object") {
      if (typeof detail.message === "string") return detail.message;
      if (typeof detail.detail === "string") return detail.detail;
      const s = JSON.stringify(detail);
      return s && s !== "{}" ? s : tt("err.directorStream");
    }
    return String(detail);
  }

  function updateProjectAudioHint() {
    const el = $("project-audio-hint");
    if (!el) return;
    const silent = state.projectSilent || state.projectPurpose === "music_video";
    if (state.projectPurpose === "music_video") {
      el.textContent = tt("project.mvHint");
    } else if (state.projectPurpose) {
      const label = purposeLabel(state.projectPurpose) || state.projectPurpose;
      const style = state.projectStyle
        ? ` · ${styleLabel(state.projectStyle) || state.projectStyle}`
        : "";
      el.textContent = tf("project.typeHint", { label, style });
    } else if (state.projectStyle) {
      el.textContent = tf("project.styleHint", {
        style: styleLabel(state.projectStyle) || state.projectStyle,
      });
    } else {
      el.textContent = tt("project.pickHint");
    }
    const ta = $("prompt");
    if (ta) {
      ta.placeholder = silent ? tt("prompt.phSilent") : tt("prompt.ph");
    }
    refreshModeHints();
  }

  function syncProjectChips() {
    const musicContext = directorTarget() === "music" ? window.H3MusicProduction?.directorContext?.() : null;
    document
      .querySelectorAll("#director-chips .chip, #scene-purpose-chips .chip, #scene-style-chips .chip")
      .forEach((btn) => {
        const g = btn.dataset.group;
        let on = false;
        if (g === "purpose") on = btn.dataset.purpose === state.projectPurpose;
        else if (g === "style") on = btn.dataset.style === (musicContext && btn.closest("#director-chips") ? musicContext.visual_style : state.projectStyle);
        else if (g === "clip") on = Number(btn.dataset.clip) === Number(musicContext?.clip_duration || state.duration);
        btn.classList.toggle("on", on);
        btn.setAttribute("aria-pressed", on ? "true" : "false");
      });
    const musicBar = $("director-music");
    if (musicBar) {
      const isMusicVideo = state.projectPurpose === "music_video";
      const inCinema = musicBar.parentElement?.id === "cinema-music-slot";
      musicBar.classList.toggle("music-mode", isMusicVideo);
      musicBar.classList.toggle("hidden", !inCinema && (!isMusicVideo || state.directorTab !== "chat"));
      if (isMusicVideo || inCinema) renderMusicLyricTimeline();
    }
    const badge = $("director-project");
    if (badge) {
      const bits = [];
      if (["scene", "director"].includes(directorTarget()) && state.projectPurpose) bits.push(purposeLabel(state.projectPurpose) || state.projectPurpose);
      const currentStyle = musicContext?.visual_style || state.projectStyle;
      if (currentStyle) bits.push(styleLabel(currentStyle) || currentStyle);
      bits.push(`${musicContext?.clip_duration || state.duration} ${tt("sec")}`);
      badge.textContent = bits.length ? tf("project.badge", { bits: bits.join(" · ") }) : tt("project.pick");
    }
    updateProjectAudioHint();
    const bg = $("bible-genre");
    if (bg && state.projectPurpose) bg.value = state.projectPurpose;
    const bs = $("bible-style");
    if (bs && state.projectStyle) bs.value = state.projectStyle;
  }

  function applyHandmadeDefaults() {
    const cinema = ensureCinema();
    cinema.duration = 5;
    cinema.quality = "480";
    cinema.steps = 8;
    setAspect("9:16");
    setDuration(cinema.duration);
    setQuality(cinema.quality);
    prepareDraftLora("draft");
    setCinemaStudioMode("seamless", { persist: false });
    renderCinemaKnobs();
    if (state.studioWorkspace === "scene") window.openContinuumSections?.();
  }

  function handmadeSceneWorkflow() {
    return state.projectPurpose === "handmade" && state.studioWorkspace === "scene";
  }

  function fillHandmadeSections(brief) {
    if (!handmadeSceneWorkflow()) return false;
    const prompts = (brief?.shots || []).map(shot => String(shot.h3Prompt || shot.prompt || "").trim());
    return prompts.length > 0 && prompts.every(Boolean) &&
      window.openContinuumSections?.(prompts);
  }

  function selectProjectChip(btn, opts) {
    if (!btn || btn.disabled) return;
    const g = btn.dataset.group;
    const fromScene = !!(opts && opts.fromScene);
    if (!fromScene && directorTarget() === "music") {
      window.H3MusicProduction?.setDirectorSettings?.({ style: btn.dataset.style, duration: btn.dataset.clip });
      syncProjectChips();
      return;
    }
    if (!fromScene) setDirectorOpen(true);
    if (g === "purpose") {
      const p = btn.dataset.purpose;
      state.projectPurpose = state.projectPurpose === p ? null : p;
      // Music video = silent visual only; all other purposes keep MiniMax audio
      state.projectSilent = state.projectPurpose === "music_video";
      if (state.projectPurpose === "handmade") {
        ensureCinema().setup.purpose = "handmade";
        applyHandmadeDefaults();
        window.H3BuildPlanner?.syncVisibility?.();
      } else if (ensureCinema().setup.purpose === "handmade") {
        ensureCinema().setup.purpose = state.projectPurpose || "auto";
        window.H3BuildPlanner?.syncVisibility?.();
      } else {
        window.H3BuildPlanner?.syncVisibility?.();
      }
      syncProjectChips();
      const label = purposeLabel(state.projectPurpose) || "—";
      if (!state.projectPurpose) {
        if (!fromScene) appendDirectorMsg("assistant", tt("dir.purposeCleared"));
        else toast(tt("toast.purposeCleared"));
        return;
      }
      let note = tf("dir.purposeSet", { label });
      if (state.projectPurpose === "music_video") {
        note += tt("dir.purposeMv");
        if (fromScene) toast(tt("toast.purposeMv")); } else {
        const extra = ["documentary", "explainer", "ad", "product_demo", "short_film", "intro", "outro"].includes(state.projectPurpose)
          ? tt("dir.extra." + state.projectPurpose)
          : "";
        note += tt("dir.purposeAv") + extra;
        if (fromScene) toast(tf("toast.purposeAv", { label }));
      }
      if (!fromScene) appendDirectorMsg("assistant", note);
      return;
    }
    if (g === "style") {
      const s = btn.dataset.style;
      state.projectStyle = state.projectStyle === s ? null : s;
      syncProjectChips();
      if (!state.projectStyle) {
        if (!fromScene) appendDirectorMsg("assistant", tt("dir.styleCleared"));
        else toast(tt("toast.styleCleared"));
        return;
      }
      const sl = styleLabel(state.projectStyle) || state.projectStyle;
      if (fromScene) toast(tf("toast.style", { style: sl }));
      else appendDirectorMsg("assistant", tf("dir.styleSet", { style: sl }));
      return;
    }
    if (g === "clip") {
      const d = Number(btn.dataset.clip) || 5;
      setDuration(d);
      syncProjectChips();
      appendDirectorMsg("assistant", tf("dir.clipSet", { d, sec: tt("sec") }));
    }
  }

  function _directorReplyLooksBroken(text) {
    const t = (text || "").trim();
    if (!t) return true;
    return /yanıt boş geldi|yanıt alınamadı|boş geldi|empty reply|no reply|reply was empty/i.test(t);
  }

  async function directorChatRequest(message, onProgress) {
    const targetContext = directorTargetContext();
    const instructions = {
      motion: "Help operate the active Motion workspace. Preserve the uploaded motion video and identity references. Write prompts for the selected Motion mode, not a standalone film. Return ready prompts in brief.shots when requested. Do not require a production-purpose selection.",
      music: "Help operate the Music Video workspace with its selected song interval and performer image. Write visual performance directions in brief.shots. Keep the requested section count. Normal mode uses the song as an audio reference. Continuum has an explicit experimental Sing the song option using the scene's exact audio interval as Driving Audio. Do not promise exact lip sync; visual-only Continuum uses song playback without audio guidance.",
      game: "Help operate Game / Sprites using its selected character and animations. Return a static character description of at most 400 characters in brief.shots[0].h3Prompt. Existing animation templates handle movement, fixed camera and background. Do not introduce cinematic camera movement or scenery.",
      influencer: "The AI Influencer workspace is in development. Help plan the request within that context.",
    };
    message += "\n\n[Active H3 Studio workspace]\n" + JSON.stringify(targetContext);
    if (instructions[targetContext.workspace]) message += "\n" + instructions[targetContext.workspace];
    const sections = handmadeSceneWorkflow()
      ? window.getVideoWorkflowPayload?.().continuum_segment_prompts : null;
    if (sections?.length) {
      const existing = sections.map((prompt, i) => prompt ? `Section ${i + 1}: ${prompt}` : "").filter(Boolean);
      message += `\n\nScene Continuum: ${sections.length} cards, ${state.duration || 5} seconds each. ` +
        "Use the current card count unless I explicitly request a new duration. " +
        "Return one finished English h3Prompt per card in brief.shots, in order, up to 16 cards. " +
        "Keep one continuous craft action per card and advance the material from the previous card. " +
        "Use the same hands, tools, workbench and lighting. Use workshop sounds only.";
      if (existing.length) message += "\nCurrent card drafts (use as context):\n" + existing.join("\n");
    }
    const payload = {
      lora_names: (collectLoraPayload().lora_name || "").split("|").filter(Boolean),
      session_id: state.directorSessionId,
      message,
      model: $("director-model").value || null,
      purpose: targetContext.workspace === "music" ? "music_video" : state.projectPurpose,
      visual_style: targetContext.visual_style || state.projectStyle,
      silent_audio: targetContext.workspace === "music" || state.projectSilent || state.projectPurpose === "music_video",
      clip_duration: targetContext.clip_duration || state.duration || 5,
      cinema_studio: targetContext.workspace === "director",
      expected_film_id: targetContext.workspace === "director" ? ensureCinema().film_id : undefined,
      prompt_rewriter_enabled: !!$("prompt-rewriter-enabled")?.checked,
      ui_lang: uiLang(),
    };
    // Prefer SSE stream so thinking shows in the same assistant row
    try {
      const r = await fetch("/api/director/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify(payload),
      });
      if (!r.ok || !r.body) {
        // Fall through to classic JSON
        throw new Error("stream_unavailable");
      }
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      let result = null;
      let err = null;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const chunks = buf.split("\n\n");
        buf = chunks.pop() || "";
        for (const chunk of chunks) {
          const line = chunk
            .split("\n")
            .map((l) => l.trim())
            .find((l) => l.startsWith("data:"));
          if (!line) continue;
          let ev;
          try {
            ev = JSON.parse(line.slice(5).trim());
          } catch {
            continue;
          }
          if (!ev || !ev.type) continue;
          if (ev.type === "result") {
            result = ev.data || ev;
          } else if (ev.type === "error") {
            err = new Error(ev.status === 409 ? tt(ev.detail) : formatStreamError(ev.detail));
            err.status = ev.status;
          } else if (typeof onProgress === "function") {
            onProgress(ev);
          }
        }
      }
      if (err) throw err;
      if (result) return result;
      throw new Error("stream_empty");
    } catch (e) {
      if (
        e &&
        !/stream_unavailable|stream_empty|Failed to fetch|NetworkError/i.test(
          String(e.message || e)
        ) &&
        e.status
      ) {
        throw e;
      }
      // Classic JSON fallback (older server / proxy without SSE)
      const r = await fetch("/api/director/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        const fallback =
          r.status === 500
            ? tt("err.server500")
            : `HTTP ${r.status}`;
        if (r.status === 409) throw new Error(tt(errDetail(data)));
        throw new Error(errDetail(data) === tt("err.requestFailed") ? fallback : errDetail(data));
      }
      return data;
    }
  }

  async function directorSend(text, opts) {
    const message = (text || "").trim();
    if (!message || state.directorBusy) return;
    const isRetry = !!(opts && opts.retry);
    setDirectorOpen(true);
    // Show chat while waiting for reply
    setDirectorModal(true);
    if (!state.directorOnline) {
      await refreshDirectorStatus();
      const prov = state.llmProvider || _selectedLlmProvider();
      const why = state.directorOfflineDetail || "";
      appendDirectorMsg(
        "assistant",
        why
          ? tf("dir.offlineDetail", { provider: prov, detail: why })
          : tt("dir.llmOfflineFull")
      );
      if (!state.directorOnline) return;
    }
    state.directorBusy = true;
    setDirectorUi(true, isRetry ? tt("dir.retryStatus") : tt("dir.thinkingStatus"));
    if (!isRetry) {
      appendDirectorMsg("user", message);
      $("director-msg").value = "";
    }
    beginDirectorThinking(isRetry ? tt("dir.retryStatus") : null);
    let handedOffRetry = false;
    try {
      const data = await directorChatRequest(message, updateDirectorThinking);
      clearDirectorThinking();
      state.directorSessionId = data.session_id;
      syncDirectorSessionFromResponse(data);
      state.directorReady = !!data.ready;
      let reply = (data.reply || "").trim();
      // Prefer full server history so mid/final replies always show
      if (Array.isArray(data.messages) && data.messages.length) {
        renderDirectorMessages(data.messages);
        const lastAsst = [...data.messages]
          .reverse()
          .find((m) => m.role === "assistant" && (m.content || "").trim());
        reply = ((lastAsst && lastAsst.content) || reply || "").trim();
      } else {
        appendDirectorMsg(
          "assistant",
          reply || tt("toast.emptyReply")
        );
      }
      // One automatic retry if still empty / legacy empty-error string
      if (!isRetry && _directorReplyLooksBroken(reply)) {
        appendDirectorMsg(
          "assistant",
          tt("toast.retryEmpty")
        );
        handedOffRetry = true;
        state.directorBusy = false;
        return directorSend(
          tt("dir.retryUserMsg"),
          { retry: true }
        );
      }
      syncDirectorBriefFromResponse(data);
      if (state.directorTab === "plan") renderDirectorPlanBoard();
      const nShots =
        data.shot_count ||
        (state.directorBrief && state.directorBrief.shots && state.directorBrief.shots.length) ||
        0;
      setDirectorReadyUi(state.directorReady || !!nShots, nShots);
      setDirectorUi(
        true,
        state.directorReady || nShots
          ? tf("dir.readyStatusFull", { n: String(nShots || "?") })
          : `Ollama · ${data.model || ""}`
      );
      setDirectorModal(true);
    } catch (e) {
      clearDirectorThinking();
      const msg = String(e.message || e);
      const prov = (state.llmProvider || $("llm-provider")?.value || "").toLowerCase();
      let hint = "";
      if (/403|forbidden|authorization failed/i.test(msg)) {
        hint =
          prov === "nvidia"
            ? tt("hint.nvidia403")
            : tt("hint.api403");
      } else if (/429|too many requests|rate limit/i.test(msg)) {
        hint =
          prov === "nvidia"
            ? tt("hint.nvidia429")
            : tt("hint.api429");
      } else if (
        (prov === "gemini" || /gemini/i.test(msg)) &&
        /gemini|api key|403|404|model|quota|invalid/i.test(msg)
      ) {
        hint = tt("hint.geminiModel");
      } else if (prov === "nvidia" || /nvidia|nvapi/i.test(msg)) {
        hint =
          tt("hint.nvidiaSetup");
      } else if (prov === "ollama" || /ollama/i.test(msg)) {
        hint = tt("hint.ollamaTry");
      } else {
        hint = tt("hint.checkSettings");
      }
      appendDirectorMsg("assistant", msg + hint);
      await refreshDirectorStatus();
    } finally {
      clearDirectorThinking();
      if (!handedOffRetry) {
        state.directorBusy = false;
        setDirectorUi(
          state.directorOnline,
          state.directorOnline ? $("director-status")?.textContent : tt("llm.help.noApi")
        );
        await refreshDirectorStatus();
        if (state.directorReady || (state.directorBrief && state.directorBrief.shots?.length)) {
          const n = state.directorBrief?.shots?.length || 0;
          setDirectorReadyUi(true, n);
          setDirectorUi(
            true,
            n ? tf("dir.readyStatusN", { n: String(n) }) : tt("dir.readyStatusQueue")
          );
          renderDirectorShotPanel(state.directorBrief);
        }
        $("director-msg").focus();
      }
    }
  }

  function setDirectorReadyUi(ready, shotCount) {
    state.directorReady = !!ready;
    const n =
      shotCount ||
      (state.directorBrief && state.directorBrief.shots && state.directorBrief.shots.length) ||
      0;
    const q = $("btn-queue-brief");
    const rw = $("btn-rewrite-brief");
    if (q) {
      q.classList.toggle("hidden", !state.directorReady);
      if (state.directorReady) {
        q.textContent = queueBtnLabel(n);
      }
    }
    if (rw) {
      rw.classList.toggle("hidden", !state.directorReady);
    }
    if (state.directorBrief && (state.directorBrief.shots || []).length) {
      renderDirectorShotPanel(state.directorBrief);
    } else {
      $("director-shot-panel")?.remove();
    }
    updateMusicMuxUi();
  }

  async function rewriteDirectorShots() {
    if (!state.directorSessionId) {
      toast(tt("plan.needSession"));
      return;
    }
    const btns = [$("btn-plan-rewrite"), $("btn-rewrite-brief")].filter(Boolean);
    const activity = beginDirectorActivity("rewriting");
    btns.forEach((b) => {
      b.disabled = true;
    });
    try {
      toast(tt("plan.rewriting"));
      if (state.directorTab === "plan") {
        await saveDirectorPlan(false);
      }
      const r = await fetch("/api/director/rewrite-shots", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: state.directorSessionId, force: true }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (data.brief) {
        state.directorBrief = data.brief;
        renderDirectorShotPanel(data.brief, { open: true });
        if (state.directorTab === "plan") renderDirectorPlanBoard();
      }
      toast(
        tf("plan.rewritten", { n: data.rewritten || 0 }) ||
          tf("toast.shotsRewritten", { n: String(data.rewritten || 0) })
      );
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      endDirectorActivity(activity);
      btns.forEach((b) => {
        b.disabled = false;
      });
    }
  }

  function lyricLines(text) {
    return String(text || "")
      .split(/\r?\n+/)
      .map((line) => line.trim())
      .filter(Boolean)
      .slice(0, 120);
  }

  function buildMusicLyricTimeline() {
    const duration = Number(state.musicMeta?.durationSec || 0);
    const lines = lyricLines(state.musicLyrics);
    if (!duration || !lines.length) {
      toast(tt("ui.musicNeedsLyrics"));
      return;
    }
    const weights = lines.map((line) => Math.max(1, line.split(/\s+/).filter(Boolean).length));
    const total = weights.reduce((sum, n) => sum + n, 0);
    let cursor = 0;
    state.musicLyricTimeline = lines.map((text, index) => {
      const end = index === lines.length - 1 ? duration : cursor + (duration * weights[index]) / total;
      const row = { start: Number(cursor.toFixed(2)), end: Number(end.toFixed(2)), text };
      cursor = end;
      return row;
    });
    renderMusicLyricTimeline();
    persistProductionLocal(collectProductionState());
  }

  function renderMusicLyricTimeline() {
    const host = $("music-lyric-timeline");
    const make = $("btn-music-timeline");
    if (!host) return;
    const enabled = !!state.musicId && lyricLines(state.musicLyrics).length > 0;
    if (make) make.disabled = !enabled || !!state.directorBusy;
    const rows = Array.isArray(state.musicLyricTimeline) ? state.musicLyricTimeline : [];
    host.classList.toggle("hidden", !rows.length);
    if (!rows.length) {
      host.innerHTML = "";
      return;
    }
    host.innerHTML =
      '<div class="music-lyric-timeline-head">' + htmlEsc(tt("ui.lyricsTimingHint")) + '</div>' +
      rows
        .map(
          (row, index) =>
            '<div class="music-lyric-row" data-index="' + index + '">' +
            '<input type="number" min="0" step="0.1" data-lyric-field="start" value="' + htmlEsc(row.start) + '" aria-label="' + htmlEsc(tt("ui.lyricStartAria")) + '" />' +
            '<input type="number" min="0" step="0.1" data-lyric-field="end" value="' + htmlEsc(row.end) + '" aria-label="' + htmlEsc(tt("ui.lyricEndAria")) + '" />' +
            '<textarea data-lyric-field="text" rows="1" aria-label="' + htmlEsc(tt("ui.lyricTextAria")) + '">' + htmlEsc(row.text) + '</textarea>' +
            "</div>"
        )
        .join("");
  }

  function updateMusicMetaUi() {
    const el = $("music-meta");
    const analyze = $("btn-music-analyze");
    const remove = $("btn-music-remove");
    if (!el) return;
    if (!state.musicMeta) {
      el.textContent = tt("dir.songNone");
      if (analyze) analyze.disabled = true;
      if (remove) remove.classList.add("hidden");
      updateMusicMuxUi();
      renderMusicLyricTimeline();
      return;
    }
    const m = state.musicMeta;
    if (m.concept && !state.musicConcept) state.musicConcept = String(m.concept);
    if (m.lyrics && !state.musicLyrics) state.musicLyrics = String(m.lyrics);
    if ($("music-concept") && document.activeElement !== $("music-concept")) {
      $("music-concept").value = state.musicConcept;
    }
    if ($("music-lyrics") && document.activeElement !== $("music-lyrics")) {
      $("music-lyrics").value = state.musicLyrics;
    }
    if (Array.isArray(m.lyricTimeline) && m.lyricTimeline.length && !state.musicLyricTimeline.length) {
      state.musicLyricTimeline = m.lyricTimeline;
    }
    const shots = m.suggestedShots5 || Math.ceil((m.durationSec || 0) / 5);
    const prog =
      m.linked_jobs != null
        ? tf("dir.musicClipProg", {
            done: String(m.linked_done || 0),
            total: String(m.linked_jobs),
            pending: m.linked_pending ? tf("dir.musicClipPending", { n: String(m.linked_pending) }) : "",
          })
        : "";
    el.textContent = tf("dir.musicTrackMeta", {
      file: m.filename || "track",
      dur: (m.durationSec || 0).toFixed(1),
      sec: tt("sec"),
      shots: String(shots),
      prog,
    });
    el.title = el.textContent;
    if (analyze) analyze.disabled = !!state.directorBusy;
    if (remove) remove.classList.remove("hidden");
    updateMusicMuxUi();
    renderMusicLyricTimeline();
  }

  function updateMusicMuxUi() {
    const mux = $("btn-music-mux");
    const link = $("music-final-link");
    if (!mux) return;
    const has = !!state.musicId;
    mux.classList.toggle("hidden", !has);
    mux.disabled = !has || !!state.directorBusy;
    if (link) {
      const ready = !!(state.musicMeta && state.musicMeta.final_ready && state.musicMeta.final_url);
      link.classList.toggle("hidden", !ready);
      if (ready) link.href = state.musicMeta.final_url;
    }
  }

  async function refreshMusicStatus() {
    if (!state.musicId) return;
    try {
      const s = await fetch(`/api/music/status?music_id=${encodeURIComponent(state.musicId)}`).then(
        (r) => r.json()
      );
      if (s.music) {
        state.musicMeta = { ...(state.musicMeta || {}), ...s.music };
        updateMusicMetaUi();
      }
    } catch {
      /* ignore */
    }
  }

  async function uploadMusicFile(file) {
    if (!file) return;
    setDirectorOpen(true);
    tToast("toast.songUploading");
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await fetch("/api/music/upload", { method: "POST", body: fd });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      state.musicId = data.music.id;
      state.musicMeta = data.music;
      state.projectPurpose = "music_video";
      state.projectSilent = true;
      syncProjectChips();
      updateMusicMetaUi();
      appendDirectorMsg(
        "assistant",
        tf("dir.songReceived", { file: data.music.filename, dur: String(data.music.durationSec), sec: tt("sec"), shots: String(data.music.suggestedShots5) })
      );
      tToast("toast.songReadyBrief");
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  async function analyzeMusic() {
    if (!state.musicId || state.directorBusy) return;
    setDirectorOpen(true);
    if (!state.directorOnline) {
      await refreshDirectorStatus();
      if (!state.directorOnline) {
      tToast("dir.llmOfflineFull");
        return;
      }
    }
    state.directorBusy = true;
    setDirectorUi(true, tt("toast.songAnalyzing"));
    $("btn-music-analyze").disabled = true;
    try {
      tToast("toast.songMeasuring");
      const r = await fetch("/api/music/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          music_id: state.musicId,
          session_id: state.directorSessionId,
          lyrics: state.musicLyrics || "",
          concept: state.musicConcept || "",
          lyric_timeline: state.musicLyricTimeline || [],
          clip_duration: state.duration || 5,
          visual_style: state.projectStyle || "realistic",
          model: $("director-model").value || null,
          ui_lang: uiLang(),
          expand: true,
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      state.directorSessionId = data.session_id;
      state.directorReady = !!data.ready;
      state.projectPurpose = "music_video";
      state.projectSilent = true;
      syncProjectChips();
      appendDirectorMsg("assistant", data.reply || tt("dir.briefReady"));
      syncDirectorBriefFromResponse(data);
      setDirectorTab("plan");
      setDirectorReadyUi(true, data.shot_count);
      setDirectorUi(true, tf("dir.briefReadyStatus", { n: data.shot_count || "?" }));
      tToast("toast.songBriefReady", { n: String(data.shot_count || "?") });
    } catch (e) {
      appendDirectorMsg("assistant", String(e.message || e));
      toast(String(e.message || e));
    } finally {
      state.directorBusy = false;
      updateMusicMetaUi();
      await refreshDirectorStatus();
      if (state.directorReady) {
        setDirectorReadyUi(true);
        setDirectorUi(true, tt("dir.briefQueueStatus"));
      }
    }
  }

  async function muxMusicFinal() {
    if (!state.musicId) {
      tToast("toast.uploadSongFirst");
      return;
    }
    try {
      await refreshMusicStatus();
      const m = state.musicMeta || {};
      const done = Number(m.linked_done || 0);
      const pending = Number(m.linked_pending || 0);
      if (!done && pending) {
        tToast("toast.songClipsPending", { n: String(pending) });
        appendDirectorMsg(
          "assistant",
          tf("toast.songMuxOldWarn", { n: String(pending) })
        );
        return;
      }
      if (!done) {
        tToast("toast.songQueueFirst");
        appendDirectorMsg(
          "assistant",
          tt("toast.songMuxHelp")
        );
        return;
      }
      toast(tf("toast.songMuxWorking", { n: String(done) }));
      $("btn-music-mux").disabled = true;
      const r = await fetch("/api/music/mux", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ music_id: state.musicId }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (state.musicMeta) {
        state.musicMeta.final_ready = true;
        state.musicMeta.final_url = data.final_url;
      }
      updateMusicMuxUi();
      appendDirectorMsg(
        "assistant",
        tf("toast.songFinalReady", { n: String(data.clip_count) })
      );
      tToast("toast.finalReady");
      if (data.final_url) window.open(data.final_url, "_blank");
    } catch (e) {
      toast(String(e.message || e));
      appendDirectorMsg("assistant", String(e.message || e));
    } finally {
      updateMusicMuxUi();
    }
  }

  function renderQueue() {
    const ol = $("batch-list");
    if (!ol) return;
    ol.innerHTML = "";
    state.queueItems.forEach((item, i) => {
      const li = document.createElement("li");
      li.className = "batch-item";
      li.dataset.id = item.id;
      const num = document.createElement("span");
      num.className = "batch-num";
      num.textContent = String(i + 1);
      const ta = document.createElement("textarea");
      ta.value = item.text;
      ta.rows = 2;
      ta.oninput = () => {
        item.text = ta.value;
      };
      const rm = document.createElement("button");
      rm.type = "button";
      rm.className = "btn-ghost job-action-delete";
      rm.textContent = tt("job.del");
      rm.onclick = () => {
        state.queueItems = state.queueItems.filter((x) => x.id !== item.id);
        renderQueue();
      };
      li.appendChild(num);
      li.appendChild(ta);
      li.appendChild(rm);
      ol.appendChild(li);
    });
    $("batch-empty")?.classList.toggle("hidden", state.queueItems.length > 0);
  }

  const PRODUCTION_LS_KEY = "h3_production_v1";

  function collectProductionState() {
    return {
      version: 1,
      duration: state.duration,
      quality: state.quality,
      aspect: state.aspect || "16:9",
      seed: numOr("seed", -1),
      steps: numOr("steps", 20) || 20,
      sampler: $("sampler")?.value || "res_multistep",
      scheduler: $("scheduler")?.value || "simple",
      loraId: $("lora-select") ? $("lora-select").value : (state.loraId || ""),
      promptRewriterEnabled: !!$("prompt-rewriter-enabled")?.checked,
      produceMode: state.produceMode || "t2v",
      batchContinue: true,
      projectPurpose: state.projectPurpose,
      projectStyle: state.projectStyle,
      projectSilent: !!state.projectSilent,
      musicId: state.musicId || null,
      musicConcept: state.musicConcept || "",
      musicLyrics: state.musicLyrics || "",
      musicLyricTimeline: state.musicLyricTimeline || [],
      prompt: ($("prompt")?.value || "").trim(),
      queueItems: state.queueItems.map((x) => ({
        id: x.id,
        text: (x.text || "").trim(),
      })),
      refImageSize: state.refImageSize || "match",
    };
  }

  function applyProductionState(snap, opts) {
    if (!snap || typeof snap !== "object") return false;
    const quiet = !!(opts && opts.quiet);
    if (snap.duration != null) setDuration(snap.duration);
    if (snap.quality != null) setQuality(snap.quality);
    if (snap.aspect) setAspect(snap.aspect);
    if ($("seed") && snap.seed != null) $("seed").value = String(snap.seed);
    if ($("steps") && snap.steps != null) $("steps").value = String(snap.steps);
    if ($("sampler") && snap.sampler) $("sampler").value = snap.sampler;
    if ($("scheduler") && snap.scheduler) $("scheduler").value = snap.scheduler;
    if ($("prompt-rewriter-enabled") && snap.promptRewriterEnabled !== undefined) {
      $("prompt-rewriter-enabled").checked = !!snap.promptRewriterEnabled;
    }
    if (snap.loraId !== undefined && $("lora-select")) {
      $("lora-select").value = snap.loraId || "";
      state.loraId = snap.loraId || "";
      state.loraApplied = !!(snap.loraId && snap.loraApplied !== false);
      keepLoraApplied();
    }
    if (snap.projectPurpose !== undefined) state.projectPurpose = snap.projectPurpose;
    if (snap.projectStyle !== undefined) state.projectStyle = snap.projectStyle;
    if (snap.projectSilent !== undefined) {
      state.projectSilent = !!snap.projectSilent;
    } else {
      state.projectSilent = state.projectPurpose === "music_video";
    }
    if (snap.musicId !== undefined) state.musicId = snap.musicId;
    if (snap.musicConcept !== undefined) state.musicConcept = String(snap.musicConcept || "");
    if (snap.musicLyrics !== undefined) state.musicLyrics = String(snap.musicLyrics || "");
    if (Array.isArray(snap.musicLyricTimeline)) state.musicLyricTimeline = snap.musicLyricTimeline;
    if ($("music-concept")) $("music-concept").value = state.musicConcept;
    if ($("music-lyrics")) $("music-lyrics").value = state.musicLyrics;
    if (typeof snap.prompt === "string" && $("prompt")) $("prompt").value = snap.prompt;
    if (Array.isArray(snap.queueItems)) {
      state.queueItems = snap.queueItems
        .map((x, i) => ({
          id: (x && x.id) || `restored-${i}`,
          text: ((x && x.text) || "").trim(),
        }))
        .filter((x) => x.text);
      renderQueue();
    }
    state.continueFrom = null;
    state.continueSourceManual = false;
    if (snap.produceMode) setProduceMode(snap.produceMode);
    if (snap.refImageSize) state.refImageSize = snap.refImageSize;
    syncProjectChips();
    setQuality(state.quality);
    if (!quiet) {
      const n = state.queueItems.length;
      tToast(n ? "toast.prodLoaded" : "toast.prodSettingsLoaded", n ? { n: String(n) } : {});
    }
    return true;
  }

  function persistProductionLocal(snap) {
    try {
      const copy = { ...(snap || {}), saved_at: (snap && snap.saved_at) || Date.now() / 1000 };
      localStorage.setItem(PRODUCTION_LS_KEY, JSON.stringify(copy));
    } catch {
      /* ignore quota */
    }
  }

  async function saveProduction(opts) {
    const quiet = !!(opts && opts.quiet);
    const snap = collectProductionState();
    snap.saved_at = Date.now() / 1000;
    persistProductionLocal(snap);
    try {
      const r = await fetch("/api/production", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(snap),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (data.production) applyProductionState({ ...snap, ...data.production }, { quiet: true });
      if (!quiet) {
        tToast("toast.prodSaved", { n: String(snap.queueItems.length) });
      }
      return true;
    } catch (e) {
      if (!quiet) toast(`Yerel kaydedildi; sunucu: ${e.message || e}`);
      return false;
    }
  }

  async function loadProduction(opts) {
    const quiet = !!(opts && opts.quiet);
    const force = !!(opts && opts.force);
    let localSnap = null;
    try {
      const raw = localStorage.getItem(PRODUCTION_LS_KEY);
      if (raw) localSnap = JSON.parse(raw);
    } catch {
      localSnap = null;
    }
    try {
      const r = await fetch("/api/production");
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      let snap = data.saved && data.production ? data.production : null;
      // Prefer whichever snapshot is newer (local draft vs server)
      const localAt = Number(localSnap && localSnap.saved_at) || 0;
      const serverAt = Number(snap && snap.saved_at) || 0;
      if (localSnap && (!snap || localAt > serverAt)) snap = localSnap;
      if (!snap) {
        if (!quiet) tToast("toast.noSavedProd");
        return false;
      }
      if (
        force ||
        !state.queueItems.length ||
        tConfirm("confirm.loadSavedProd")
      ) {
        applyProductionState(snap, { quiet });
        return true;
      }
      return false;
    } catch (e) {
      if (localSnap && (force || !state.queueItems.length)) {
        applyProductionState(localSnap, { quiet });
        return true;
      }
      if (!quiet) toast(String(e.message || e));
      return false;
    }
  }

  function addQueuePrompt(text) {
    const t = (text || "").trim();
    if (!t) {
      tToast("toast.emptyPromptNoAdd");
      return false;
    }
    state.queueItems.push({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      text: t,
    });
    renderQueue();
    toast(tf("toast.promptAdded", { n: String(state.queueItems.length) }));
    return true;
  }

  async function addPromptFromScene() {
    const ok = await submitGenerate();
    if (!ok) return false;
    const ta = $("prompt");
    if (ta) {
      ta.value = "";
      ta.focus();
    }
    return true;
  }

  function setQueueFromTexts(texts) {
    state.queueItems = (texts || [])
      .map((t) => (t || "").trim())
      .filter(Boolean)
      .map((text, i) => ({
        id: `q-${Date.now()}-${i}`,
        text,
      }));
    renderQueue();
  }

  /** Show shot package in Prompt / Sahne so director → produce is visible there too. */
  function fillPromptFromShots(texts) {
    const list = (texts || [])
      .map((t) => (t || "").trim())
      .filter(Boolean);
    const el = $("prompt");
    if (!el || !list.length) return;
    el.value = list.join("\n\n---\n\n");
    el.rows = Math.min(14, Math.max(3, 2 + list.length * 2));
    try {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch {
      /* ignore */
    }
  }

  function promptsFromBrief(brief) {
    const shots = (brief && Array.isArray(brief.shots) ? brief.shots : []) || [];
    return shots.map(_shotPromptText).filter(Boolean);
  }

  async function applyBrief(queue) {
    const target = directorTarget();
    if (!["scene", "director"].includes(target)) {
      const texts = promptsFromBrief(state.directorBrief);
      if (!texts.length) { tToast("toast.directorTalkFirst"); return; }
      const buttons = [$("btn-queue-brief"), $("btn-plan-queue")].filter(Boolean);
      if (state.directorApplying) return;
      state.directorApplying = true;
      const activity = beginDirectorActivity(queue ? "queueing" : "applying");
      buttons.forEach(button => { button.disabled = true; });
      try {
        let applied = false;
        if (target === "music") {
          applied = await window.H3MusicProduction?.applyDirector?.(texts, { queue });
        } else if (target === "game") {
          applied = await window.H3GameDirector?.apply?.(texts, { queue });
        } else if (target === "motion") {
          setQueueFromTexts(texts);
          $("prompt").value = texts[0];
          applied = true;
          if (queue) {
            for (const text of texts) {
              $("prompt").value = text;
              if (!await submitGenerate()) { applied = false; break; }
            }
          }
        } else {
          toast(document.documentElement.lang === "tr" ? "Bu bölüm geliştirme aşamasında." : "This workspace is in development.");
        }
        if (applied) {
          if (queue) setDirectorOpen(false);
          else tToast("toast.shotListTransfer");
        }
      } catch (error) {
        toast(String(error.message || error));
      } finally {
        endDirectorActivity(activity);
        state.directorApplying = false;
        buttons.forEach(button => { button.disabled = false; });
      }
      return;
    }
    if (handmadeSceneWorkflow()) {
      if (!fillHandmadeSections(state.directorBrief)) {
        toast(tt("dir.handmadeSectionsMissing"));
        return;
      }
      if (queue) {
        setDirectorOpen(false);
        await submitGenerate();
      } else {
        tToast("toast.shotListTransfer");
      }
      return;
    }
    if (!state.directorSessionId) {
      tToast("toast.directorTalkFirst");
      return;
    }
    const queueBtns = [$("btn-queue-brief"), $("btn-plan-queue")].filter(Boolean);
    const activity = beginDirectorActivity(queue ? "queueing" : "applying");
    queueBtns.forEach((b) => {
      b.disabled = true;
    });
    const inCinema = target === "director";
    // Immediate UX: mirror local plan shots into Prompt / Sahne before commit returns
    const localPrompts = promptsFromBrief(state.directorBrief);
    if (localPrompts.length) {
      fillPromptFromShots(localPrompts);
      setQueueFromTexts(localPrompts);
    }
    if (queue) {
      // Show the right production tab immediately (don't wait for slow commit)
      setProdLane(inCinema ? "director" : "scene");
      toast(
        inCinema
          ? tt("toast.queueDirectorLane")
          : tt("toast.queueSceneLane")
      );
    } else {
      tToast("toast.shotListTransfer");
    }
    try {
      const knobs = collectGenerateKnobs();
      // Don't block commit on per-shot LLM polish — that can take minutes
      delete knobs.prompt_rewriter_enabled;
      const r = await fetch("/api/director/commit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: state.directorSessionId,
          queue: !!queue,
          // Continue-chain / append inferred server-side from Director chat intent
          quality: state.quality,
          aspect: state.aspect || "16:9",
          purpose: state.projectPurpose,
          silent_audio: state.projectSilent || state.projectPurpose === "music_video",
          clip_duration: state.duration || 5,
          prompt_rewriter_enabled: false,
          ...knobs,
        }),
      });
      const data = await r.json();
      if (!r.ok) throw new Error(errDetail(data));
      const a = data.applied || {};
      if (data.brief) state.directorBrief = data.brief;
      if (Array.isArray(data.missing_stills) && data.missing_stills.length) {
        syncFilmStillsWarn(data.missing_stills);
        toast(tf("filmMode.missingStillsToast", { names: data.missing_stills.join(", ") }));
      }
      if (data.cinema_studio && queue && data.queued) {
        await loadCinema();
        renderCinemaShots();
      }
      let prompts = Array.isArray(a.prompts)
        ? a.prompts.map((s) => String(s || "").trim()).filter(Boolean)
        : String(a.batch_prompts || "")
            .split(/\n\s*---\s*\n/)
            .map((s) => s.trim())
            .filter(Boolean);
      if (!prompts.length) {
        prompts = promptsFromBrief(data.brief || state.directorBrief);
      }
      if (prompts.length) {
        fillPromptFromShots(prompts);
        setQueueFromTexts(prompts);
      } else if (a.prompt) {
        fillPromptFromShots([a.prompt]);
      }
      const n = a.shot_count || prompts.length || (data.queued && data.queued.count) || 0;
      const total = a.total_duration_sec ? ` · ${a.total_duration_sec}sn` : "";
      const lane = a.lane || (inCinema ? "director" : "scene");
      if (queue) setProdLane(lane === "director" ? "director" : "scene");
      toast(
        queue
          ? tf("toast.prodQueued", { n: String(n), lane: lane === "director" ? tt("prod.laneDirector") : tt("prod.laneScene"), total: a.total_duration_sec ? tf("toast.prodQueuedTotal", { sec: String(a.total_duration_sec), unit: tt("sec") }) : "" })
          : tf("toast.shotListed", { n: String(n), total: a.total_duration_sec ? ` · ${a.total_duration_sec}${tt("sec")}` : "" })
      );
      if (queue) {
        setDirectorOpen(false);
        state.playerCleared = false;
        await refreshJobs();
      }
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      endDirectorActivity(activity);
      queueBtns.forEach((b) => {
        b.disabled = false;
      });
    }
  }

  async function refreshHealth() {
    try {
      const h = await fetch("/api/health").then((r) => r.json());
      const pill = $("comfy-pill");
      pill.textContent = h.comfy ? tt("comfy.online") : tt("comfy.offline");
      pill.classList.toggle("on", !!h.comfy);
      pill.classList.toggle("off", !h.comfy);
    } catch {
      $("comfy-pill").textContent = tt("comfy.unknown");
    }
  }

  async function pollSystem() {
    try {
      const s = await fetch("/api/system").then((r) => r.json());
      for (const [id, percent] of [
        ["cpu", s.cpu_percent], ["ram", s.ram_percent],
        ["gpu", s.gpu_util], ["vram", s.vram_percent],
      ]) {
        const meter = $(`sys-${id}-meter`);
        if (!meter) continue;
        meter.hidden = !Number.isFinite(percent);
        if (!meter.hidden) meter.value = Math.min(100, Math.max(0, percent));
      }
      $("sys-cpu").textContent = `${s.cpu_percent ?? "—"}%`;
      $("sys-ram").textContent =
        s.ram_used_gb != null
          ? `${s.ram_used_gb}/${s.ram_total_gb}G`
          : "—";
      if ($("sys-ram")) {
        $("sys-ram").title =
          s.ram_percent != null
            ? `${s.ram_used_gb} / ${s.ram_total_gb} GB (${s.ram_percent}%)`
            : "";
      }
      {
        const raw = String(s.gpu_name || "GPU");
        const short = raw.replace(/^NVIDIA GeForce\s+/i, "").replace(/^NVIDIA\s+/i, "");
        const util = s.gpu_util != null ? ` ${Math.round(s.gpu_util)}%` : "";
        $("sys-gpu").textContent = `${short}${util}`;
        $("sys-gpu").title = raw + (s.gpu_util != null ? ` · ${Math.round(s.gpu_util)}%` : "");
      }
      window.h3VramTotalGb = s.vram_total_gb;
      $("sys-vram").textContent =
        s.vram_total_gb != null
          ? `${s.vram_used_gb}/${s.vram_total_gb}G`
          : "—";
      if ($("sys-vram") && s.vram_percent != null) {
        $("sys-vram").title = `${s.vram_used_gb} / ${s.vram_total_gb} GB (${s.vram_percent}%) · nvidia-smi`;
      }
      $("sys-disk").textContent =
        s.disk_free_gb != null ? `${s.disk_free_gb}G` : "—";
      if ($("sys-disk") && s.disk_free_gb != null) {
        $("sys-disk").title = tf("sys.diskFree", { gb: String(s.disk_free_gb) });
      }
      $("sys-comfy").textContent = s.comfy_online ? "on" : "off";
      $("sys-comfy-item")?.classList.toggle("comfy-on", !!s.comfy_online);
      $("sys-comfy-item")?.classList.toggle("comfy-off", !s.comfy_online);
      state.multishot = !!s.multishot;
      state.vfiModel = s.vfi_model || "";
      syncVfiChips();
      syncCinemaStudioMode();
    } catch {
      /* ignore */
    }
  }

  function selectJob(job, { play = true, quiet = false, autoplay = false } = {}) {
    state.selectedJobId = job.id;
    state.playerCleared = false;
    const meta = jobProductionMeta(job);
    setClipPrompt(job.prompt || "", meta, job.seed);
    if (play && job.output?.url) {
      showPlayerVideo(job.output.url, job.id, job.prompt || "", undefined, { autoplay });
    }
    if (state.produceMode === "continue") {
      const sel = $("continue-source");
      if (sel) sel.value = job.id;
      void setContinueMode(job.id, { silent: true });
    }
    if (!quiet) {
      toast(
        job.status === "done"
          ? tf("job.metaReady", { dur: String(jobVideoSeconds(job)), sec: tt("sec"), seed: String(job.seed) })
          : tf("job.metaProgress", { status: job.status, pct: String(job.progress || 0) })
      );
    }
  }

  /** When a job flips to done, put that clip in the player (latest finish wins). */
  function autoPlayNewestFinished(prevStatus) {
    const filmId = String(ensureCinema().film_id || "");
    const newly = [];
    for (const j of state.jobs || []) {
      const was = prevStatus[j.id];
      // A joined Motion Transfer appears already done, so it never "flips".
      const joined = !was && j.mode === "motion_long" && j.motion_long_id === state.pendingMotionLongId;
      if (!(j.status === "done" && j.output?.url && ((was && was !== "done") || joined))) continue;
      if (joined) state.pendingMotionLongId = null;
      if (jobLane(j) === "director" && filmId && String(j.film_id || "") !== filmId) continue;
      newly.push(j);
    }
    if (!newly.length) return;
    if (document.body.classList.contains("ws-director")) return;
    newly.sort((a, b) => {
      const ta = Number(a.done_at || a.created_at || 0);
      const tb = Number(b.done_at || b.created_at || 0);
      if (tb !== ta) return tb - ta;
      return (Number(b.batch_index) || 0) - (Number(a.batch_index) || 0);
    });
    selectJob(newly[0], { play: true, quiet: true });
  }

  const PROD_LANES = ["scene", "director", "motion", "game"];
  const MOTION_MODES = ["v2v", "motion_long"];

  function normLane(lane) {
    return PROD_LANES.includes(lane) ? lane : "scene";
  }

  function laneLabel(lane) {
    return lane === "director" ? tt("prod.laneDirector") : lane === "motion" ? tt("prod.laneMotion")
      : lane === "game" ? tt("prod.laneGame") : tt("prod.laneScene");
  }

  function jobLane(j) {
    const lane = String(j?.lane || "").trim().toLowerCase();
    if (lane === "director" || lane === "game") return lane;
    // Older Motion Transfer records were saved with lane "scene".
    if (lane === "motion" || MOTION_MODES.includes(j?.mode)) return "motion";
    if (lane === "scene") return lane;
    if (j?.cinema_batch || j?.batch_id) return "director";
    return "scene";
  }

  function setProdLane(lane) {
    const next = normLane(lane);
    state.prodLane = next;
    document.querySelectorAll("#prod-lane-tabs .chip").forEach((btn) => {
      btn.classList.toggle("on", btn.dataset.lane === next);
    });
    renderJobs();
  }

  function refreshStudioWorkspaceChrome() {
    const ws = normLane(state.studioWorkspace);
    const key = ws === "director" || ws === "motion" || ws === "game" ? ws : "scene";
    const titleEl = $("scene-zone-title");
    const subEl = $("scene-zone-sub");
    if (titleEl) titleEl.textContent = tt(`ws.${key}Title`);
    if (subEl) subEl.innerHTML = tt(`ws.${key}Sub`);
  }

  function setStudioWorkspace(ws) {
    const next = ws === "music" || ws === "influencer" || ws === "audio" ? ws : normLane(ws);
    const previous = state.studioWorkspace;
    const changed = previous !== next;
    state.studioWorkspace = next;
    document.body.classList.toggle("ws-director", next === "director");
    document.body.classList.toggle("ws-scene", next === "scene");
    document.body.classList.toggle("ws-motion", next === "motion");
    document.body.classList.toggle("ws-game", next === "game");
    document.body.classList.toggle("ws-music", next === "music");
    document.body.classList.toggle("ws-audio", next === "audio");
    $("view-studio")?.classList.toggle("hidden", next === "music" || next === "influencer" || next === "audio");
    $("view-music-video")?.classList.toggle("hidden", next !== "music");
    $("view-influencer")?.classList.toggle("hidden", next !== "influencer");
    $("view-audio-sync")?.classList.toggle("hidden", next !== "audio");
    document.dispatchEvent(new CustomEvent("h3-workspace", { detail: { workspace: next } }));
    document.querySelectorAll("#workspace-switch .chip[data-ws]").forEach((btn) => {
      const on = btn.dataset.ws === next;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    // Landing unused — Direktör opens cinema dock directly
    $("panel-workspace-director")?.classList.add("hidden");
    $("panel-workspace-scene")?.classList.toggle("hidden", next === "director" || next === "game");
    $("panel-workspace-game")?.classList.toggle("hidden", next !== "game");
    refreshStudioWorkspaceChrome();
    if (next === "motion" && state.produceMode !== "v2v") setProduceMode("v2v");
    if (next === "motion") prefetchMotionLoras();
    if (next === "scene" && (state.produceMode === "v2v" || state.produceMode === "cinema")) setProduceMode("t2v");
    if (changed && (previous === "motion" || next === "motion") &&
        document.querySelector?.("#speed-chips [data-speed].on")?.dataset.speed === "draft") {
      prepareDraftLora("draft");
    }
    if (changed) {
      if (next !== "influencer" && next !== "audio") setProdLane(next === "music" ? "scene" : next);
      if (next === "director") {
        void openCinemaStudio();
      } else if (!$("view-cinema")?.classList.contains("hidden")) {
        closeCinemaStudio();
      }
      if (previous === "director" && next !== "director" && !state.playerCleared && state.selectedJobId) {
        const selected = (state.jobs || []).find((job) => job.id === state.selectedJobId);
        if (selected?.status === "done" && selected.output?.url) selectJob(selected, { quiet: true });
      }
    }
  }

  (() => {
    const ul = $("job-list");
    if (!ul) return;
    const FLIP_MS = 200;
    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    let dragEl = null;
    let startNext = null;
    let startOrder = "";
    let dropped = false;
    const draggables = () => [...ul.querySelectorAll("li.job-draggable")];
    const orderKey = () => draggables().map((li) => li.dataset.jobId).join(",");
    const renumber = () => {
      let n = 0;
      ul.querySelectorAll("li .job-sira").forEach((el) => { el.textContent = `#${++n}`; });
    };
    // FLIP: measure, mutate the DOM, then slide every row from its old spot to the new one.
    const flip = (mutate) => {
      if (reduceMotion?.matches) { mutate(); renumber(); return; }
      const rows = [...ul.children];
      const first = new Map(rows.map((li) => [li, li.getBoundingClientRect().top]));
      mutate();
      renumber();
      for (const li of rows) {
        li.style.transition = "none";
        li.style.transform = "";
      }
      for (const li of rows) {
        const dy = first.get(li) - li.getBoundingClientRect().top;
        if (!dy) continue;
        li.style.transform = `translateY(${dy}px)`;
        li._flipUntil = performance.now() + FLIP_MS;
      }
      void ul.offsetHeight;
      for (const li of rows) {
        if (!li.style.transform) { li.style.transition = ""; continue; }
        li.style.transition = `transform ${FLIP_MS}ms cubic-bezier(.2,.8,.2,1)`;
        li.style.transform = "";
      }
    };
    ul.addEventListener("dragstart", (e) => {
      const li = e.target.closest?.("li.job-draggable");
      if (!li) return;
      dragEl = li;
      startNext = li.nextSibling;
      startOrder = orderKey();
      dropped = false;
      state.queueDragging = true;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", li.dataset.jobId);
      requestAnimationFrame(() => li.classList.add("job-dragging"));
    });
    ul.addEventListener("dragover", (e) => {
      if (!dragEl) return;
      e.preventDefault();
      const li = e.target.closest?.("li.job-draggable");
      // A row that is still sliding sits under the cursor mid-way; reacting to it would bounce.
      if (!li || li === dragEl || (li._flipUntil || 0) > performance.now()) return;
      const dragBeforeTarget = dragEl.compareDocumentPosition(li) & Node.DOCUMENT_POSITION_FOLLOWING;
      flip(() => ul.insertBefore(dragEl, dragBeforeTarget ? li.nextSibling : li));
    });
    ul.addEventListener("drop", async (e) => {
      if (!dragEl) return;
      e.preventDefault();
      dropped = true;
      const moving = dragEl.dataset.jobId;
      const rows = draggables();
      const i = rows.indexOf(dragEl);
      const next = rows[i + 1];
      const prev = rows[i - 1];
      if (orderKey() === startOrder || (!next && !prev)) {
        state.queueDragging = false;
        return;
      }
      state.queueJustMoved = moving;
      try {
        const r = await fetch(`/api/jobs/${encodeURIComponent(moving)}/move`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(next
            ? { target_id: next.dataset.jobId, place: "before" }
            : { target_id: prev.dataset.jobId, place: "after" }),
        });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(errDetail(data));
        tToast("toast.queueMoved");
      } catch (err) {
        state.queueJustMoved = null;
        toast(String(err.message || err));
      } finally {
        state.queueDragging = false;
        await refreshJobs();
      }
    });
    ul.addEventListener("dragend", () => {
      const li = dragEl;
      dragEl = null;
      if (!li) return;
      li.classList.remove("job-dragging");
      if (dropped) return;
      if (orderKey() !== startOrder) flip(() => ul.insertBefore(li, startNext));
      state.queueDragging = false;
    });
  })();

  // Long Motion card.
  function motionLongGroups(jobs) {
    const groups = new Map();
    for (const j of jobs) {
      const id = j.motion_long_id;
      if (!id) continue;
      const group = groups.get(id) || { id, parts: [], final: null };
      if (j.mode === "motion_long") group.final = j;
      else group.parts.push(j);
      groups.set(id, group);
    }
    for (const group of groups.values()) {
      group.parts.sort((a, b) => (Number(a.motion_long_index) || 0) - (Number(b.motion_long_index) || 0));
    }
    return groups;
  }

  // One state per long job: a failed part blocks the chain, finished parts are never redone.
  function motionLongSummary(group) {
    const parts = group.parts;
    const total = Math.max(parts.length, Number(parts[0]?.motion_long_total) || 0, group.final?.motion_long_parts?.length || 0);
    const done = parts.filter((p) => p.status === "done").length;
    const running = parts.find((p) => p.status === "running");
    const failed = parts.find((p) => p.status === "error" || p.status === "cancelled");
    const queued = parts.some((p) => p.status === "queued");
    const merge = parts.find((p) => p.motion_long_merge)?.motion_long_merge || "";
    const mergeError = parts.find((p) => p.motion_long_error)?.motion_long_error || "";
    const busy = !!running || queued;
    const out = {
      state: "queued", total, done, index: 0, partPct: 0, error: "",
      pct: total ? Math.round((100 * done) / total) : 0,
      canResume: false, canMerge: false, canStop: busy, canDelete: !busy && merge !== "running",
    };
    if (group.final) return { ...out, state: "done", done: total, pct: 100, canStop: false };
    if (running) {
      const partPct = Math.max(0, Math.min(100, Number(running.progress) || 0));
      return { ...out, state: "running", index: Number(running.motion_long_index) || done + 1, partPct,
        pct: total ? Math.round((100 * (done + partPct / 100)) / total) : 0 };
    }
    if (failed) {
      return { ...out, state: "failed", index: Number(failed.motion_long_index) || 0, error: String(failed.error || ""),
        canResume: !queued };
    }
    if (queued) return out;
    if (done < total) return { ...out, state: "incomplete" };
    if (merge === "running") return { ...out, state: "merging" };
    if (merge === "error") return { ...out, state: "mergeError", error: mergeError, canMerge: done === total };
    return { ...out, state: "waitingMerge", canMerge: done === total };
  }
  // End long Motion card.

  async function motionLongAction(button, url, okText) {
    button.disabled = true;
    try {
      const r = await fetch(url, { method: "POST" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      toast(typeof okText === "function" ? okText(data) : okText);
      await refreshJobs();
    } catch (err) {
      toast(String(err.message || err));
      button.disabled = false;
    }
  }

  function renderMotionLongCard(group) {
    const sum = motionLongSummary(group);
    const first = group.parts[0] || group.final || {};
    const li = document.createElement("li");
    li.className = "job-long";
    if (sum.state === "running") li.classList.add("job-running");
    const rowState = { done: "done", running: "running", merging: "running", queued: "queued", waitingMerge: "queued",
      failed: "error", mergeError: "error", incomplete: "error" }[sum.state];
    if (rowState) li.classList.add("job-state-" + rowState);
    const left = document.createElement("div");
    const title = htmlEsc(String(first.scene_title || first.motion_long_prompt || first.prompt || "").slice(0, 60));
    const stClass = { done: "st-done", running: "st-run", merging: "st-run", failed: "st-err", mergeError: "st-err", incomplete: "st-err" }[sum.state] || "";
    const stText = {
      done: tf("mlong.done", { n: sum.total }),
      running: tf("mlong.running", { i: sum.index, n: sum.total, pct: Math.round(sum.partPct) }),
      queued: tf("mlong.queued", { done: sum.done, n: sum.total }),
      failed: tf("mlong.failed", { i: sum.index, error: sum.error.slice(0, 90) }),
      merging: tt("mlong.merging"),
      mergeError: tf("mlong.mergeError", { error: sum.error.slice(0, 90) }),
      waitingMerge: tt("mlong.waitingMerge"),
      incomplete: tf("mlong.incomplete", { done: sum.done, n: sum.total }),
    }[sum.state];
    left.innerHTML = `<strong class="job-long-title">${htmlEsc(tf("mlong.title", { n: sum.total }))}</strong>`
      + `${title ? ` · ${title}` : ""}<br><span class="${stClass}">${htmlEsc(stText)}</span>`;
    left.title = sum.error || first.motion_long_prompt || first.prompt || "";
    const track = document.createElement("div");
    track.className = "job-long-parts";
    track.setAttribute("role", "progressbar");
    track.setAttribute("aria-valuemin", "0");
    track.setAttribute("aria-valuemax", "100");
    track.setAttribute("aria-valuenow", String(sum.pct));
    for (let i = 0; i < sum.total; i += 1) {
      const part = group.parts.find((p) => Number(p.motion_long_index) === i + 1);
      const status = group.final ? "done" : part?.status || "missing";
      const seg = document.createElement("span");
      seg.className = `job-long-seg seg-${status}`;
      if (status === "running") seg.style.setProperty("--seg-pct", `${sum.partPct}%`);
      const name = status === "missing" ? tt("mlong.partMissing") : tt("job." + status);
      seg.title = tf("mlong.partStatus", { i: i + 1, status: name.startsWith("job.") ? status : name });
      track.appendChild(seg);
    }
    left.appendChild(track);
    const right = document.createElement("div");
    right.className = "job-actions";
    const prompt = first.motion_long_prompt || first.prompt;
    if (prompt) {
      const cp = document.createElement("button");
      cp.textContent = tt("job.prompt");
      cp.className = "btn-ghost";
      cp.title = tt("job.promptTitle");
      cp.onclick = (e) => {
        e.stopPropagation();
        openPromptView(prompt, jobProductionMeta(group.final || first), first.seed, (group.final || first).id);
      };
      right.appendChild(cp);
    }
    if (group.final) {
      const play = document.createElement("button");
      play.textContent = tt("job.play");
      play.className = "btn-secondary job-action-main";
      play.onclick = () => {
        selectJob(group.final, { autoplay: true });
        showMotionResult();
      };
      right.appendChild(play);
    }
    if (sum.canResume) {
      const resume = document.createElement("button");
      resume.textContent = tt("mlong.resume");
      resume.title = tt("mlong.resumeTitle");
      resume.className = "btn-secondary job-action-main";
      resume.onclick = (e) => {
        e.stopPropagation();
        void motionLongAction(resume, `/api/motion-transfer/long/${group.id}/resume`,
          (data) => tf("mlong.resumed", { n: data.count || 0 }));
      };
      right.appendChild(resume);
    }
    if (sum.canMerge) {
      const merge = document.createElement("button");
      merge.textContent = tt("mlong.retryMerge");
      merge.className = "btn-secondary job-action-main";
      merge.onclick = (e) => {
        e.stopPropagation();
        void motionLongAction(merge, `/api/motion-transfer/long/${group.id}/assemble`, tt("mlong.merged"));
      };
      right.appendChild(merge);
    }
    if (sum.canStop) {
      const stop = document.createElement("button");
      stop.textContent = tt("job.stop");
      stop.className = "btn-ghost btn-job-stop";
      stop.onclick = async (e) => {
        e.stopPropagation();
        if (!tConfirm("mlong.stopConfirm")) return;
        stop.disabled = true;
        // Later parts first, so the worker never starts the next part of a chain being stopped.
        const live = group.parts.filter((p) => p.status === "queued" || p.status === "running").reverse();
        for (const part of live) {
          await fetch(`/api/jobs/${part.id}/cancel`, { method: "POST" }).catch(() => {});
        }
        tToast("toast.stopped");
        await refreshJobs();
      };
      right.appendChild(stop);
    }
    if (sum.canDelete) {
      const rm = document.createElement("button");
      rm.textContent = tt("job.del");
      rm.className = "btn-ghost job-action-delete";
      rm.onclick = async (e) => {
        e.stopPropagation();
        if (!tConfirm("mlong.deleteConfirm")) return;
        rm.disabled = true;
        const ids = [group.final, ...group.parts].filter(Boolean).map((j) => j.id);
        let failure = "";
        for (const id of ids) {
          const r = await fetch(`/api/jobs/${id}?delete_files=true`, { method: "DELETE" }).catch(() => null);
          if (!r?.ok) failure = failure || errDetail(await r?.json().catch(() => ({})) || {});
          else if (state.selectedJobId === id) clearPlayer();
        }
        if (failure) toast(failure);
        else tToast("toast.recordDeleted");
        await refreshJobs();
      };
      right.appendChild(rm);
    }
    li.appendChild(left);
    li.appendChild(right);
    return li;
  }

  // Sketch frame review.
  function sketchReviewState(job) {
    if (!job) return "empty";
    if (job.video_job_id) return "approved";
    if (job.status === "error" || job.status === "cancelled") return "error";
    if (job.status === "done") return job.frame_url ? "awaiting" : "error";
    return job.status === "running" ? "framing" : "queued";
  }

  // The card the user last created wins; otherwise the newest frame still in progress or waiting on them.
  function pickSketchReview(jobs, storedId) {
    const frames = jobs.filter((j) => j.mode === "sketch_frame");
    const stored = storedId && frames.find((j) => j.id === storedId);
    if (stored) return stored;
    return frames
      .filter((j) => ["queued", "framing", "awaiting"].includes(sketchReviewState(j)))
      .sort((a, b) => (Number(b.created_at) || 0) - (Number(a.created_at) || 0))[0] || null;
  }
  // End sketch frame review.

  const SKETCH_REVIEW_KEY = "h3.sketchReviewId";
  const sketchReview = { id: "", textFor: "", busy: false, seen: {} };

  function storedSketchReviewId() {
    try { return localStorage.getItem(SKETCH_REVIEW_KEY) || ""; } catch { return ""; }
  }

  function setSketchReviewId(id) {
    try { localStorage.setItem(SKETCH_REVIEW_KEY, id || ""); } catch {}
  }

  function renderSketchReview() {
    const box = $("sk-review");
    if (!box) return;
    const job = pickSketchReview(state.jobs || [], storedSketchReviewId());
    const st = sketchReviewState(job);
    const prev = job ? sketchReview.seen[job.id] : "";
    if (job) {
      if (prev && prev !== st && st === "awaiting") toast(tt("sketch.frameReady"));
      sketchReview.seen[job.id] = st;
    }
    sketchReview.id = job?.id || "";
    box.dataset.state = st;
    const label = {
      queued: tt("sketch.stateQueued"),
      framing: tt("sketch.stateFraming"),
      awaiting: tt("sketch.stateAwaiting"),
      approved: tt("sketch.stateApproved"),
      error: tt("sketch.stateError"),
    }[st] || "";
    $("sk-review-state").textContent = label;
    const img = $("sk-review-img");
    const url = job?.frame_url || "";
    if (url && img.getAttribute("src") !== url) img.src = url;
    img.hidden = !url;
    $("sk-review-frame").disabled = !url;
    const empty = $("sk-review-empty");
    empty.hidden = !!url && st !== "error";
    empty.textContent = st === "error"
      ? `${tt("sketch.stateError")}: ${String(job?.error || "").slice(0, 240)}`
      : !url && (st === "queued" || st === "framing")
        ? (localizeSystemLabel(job?.progress_label) || label)
        : tt("sketch.reviewEmpty");
    const bar = $("sk-review-bar");
    bar.hidden = st !== "framing";
    bar.firstElementChild.style.width = `${Math.max(0, Math.min(100, Number(job?.progress) || 0))}%`;
    const text = $("sk-review-text");
    if (job && sketchReview.textFor !== job.id) {
      text.value = job.sketch_args?.text || "";
      sketchReview.textFor = job.id;
    }
    text.disabled = !job;
    $("sk-review-regen").disabled = sketchReview.busy || !job || st === "queued" || st === "framing";
    $("sk-review-animate").disabled = sketchReview.busy || st !== "awaiting";
  }

  async function sketchReviewPost(path, body, onOk) {
    if (!sketchReview.id || sketchReview.busy) return;
    sketchReview.busy = true;
    renderSketchReview();
    try {
      const r = await fetch(`/api/sketch/${sketchReview.id}/${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      onOk(data);
      await refreshJobs();
    } catch (err) {
      noteGenerate(String(err.message || err));
    } finally {
      sketchReview.busy = false;
      renderSketchReview();
    }
  }

  function bindSketchReview() {
    $("sk-review-frame")?.addEventListener("click", () => {
      const job = (state.jobs || []).find((j) => j.id === sketchReview.id);
      if (job?.frame_url) openCinemaStill(job.frame_url, job.scene_title || "");
    });
    $("sk-review-regen")?.addEventListener("click", () => {
      void sketchReviewPost("regenerate", {
        sketch_text: $("sk-review-text").value.trim(),
        sketch_method: window.h3SketchMethod?.() || "edit",
        sketch_fidelity: window.h3SketchFidelity?.() || "balanced",
      }, (job) => {
        setSketchReviewId(job.id);
        sketchReview.textFor = job.id;
        noteGenerate(tt("sketch.regenQueued"));
      });
    });
    $("sk-review-animate")?.addEventListener("click", () => {
      const typed = String(window.getContinuumMainPrompt?.() || $("prompt")?.value || "").trim();
      void sketchReviewPost("animate", typed ? { prompt: withStyleLock(typed) } : {}, (data) => {
        setProdLane("motion");
        noteGenerate(tt(data.duplicate ? "sketch.animateDuplicate" : "sketch.animateQueued"));
      });
    });
  }

  function openSketchReview(id) {
    setSketchReviewId(id);
    sketchReview.textFor = "";
    if (!document.body.classList.contains("ws-motion")) document.querySelector('#workspace-switch .chip[data-ws="motion"]')?.click();
    if (window.h3MotionSource?.() !== "sketch") document.querySelector('#motion-source [data-motion-source="sketch"]')?.click();
    setMotionView("workspace");
    renderSketchReview();
    $("sk-review")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function syncGenerateLabel() {
    const btn = $("btn-generate");
    if (!btn) return;
    const sketchSource = document.body.classList.contains("ws-motion") && window.h3MotionSource?.() === "sketch";
    btn.textContent = tt(sketchSource ? "sketch.makeFrame" : "prompt.generate");
  }

  function renderJobs() {
    if (state.queueDragging) return;
    renderSketchReview();
    const ul = $("job-list");
    // Active = eski üretim sırası (FIFO). Finished = yeniler üstte (40 cap), durumdan bağımsız.
    const byRecent = (a, b) => (Number(b.created_at) || 0) - (Number(a.created_at) || 0);
    const filmId = String(ensureCinema().film_id || "");
    const laneJobs = state.jobs.filter((j) => {
      if (jobLane(j) !== state.prodLane) return false;
      if (state.prodLane !== "director") return true;
      if (filmId && String(j.film_id || "") === filmId) return true;
      return !!(j.film_id && String(j.film_id) !== filmId);
    });
    const active = laneJobs
      .filter((j) => j.status === "running" || j.status === "queued")
      .sort(queueOrderCmp);
    const finished = laneJobs
      .filter((j) => j.status !== "running" && j.status !== "queued")
      .sort(byRecent)
      .slice(0, 40);
    const jobs = state.prodLane === 'director'
      ? globalThis.H3DirectorChains.orderJobs(active.concat(finished), laneJobs)
      : active.concat(finished);
    const jobListKeys = jobs.map((j) => [
      j.id, j.status, j.mode, j.queue_position || "", j.batch_index || "", j.batch_total || "",
      j.scene_title || "", j.low_step_warning ? 1 : 0, String(j.error || "").slice(0, 60),
      j.output?.url || "", j.motion_long_id || "", j.director_parent_id || "", j.sheet_attached ? 1 : 0,
    ].join("\u001f")).join("\n") + "\n" + state.prodLane + "\n" + (document.documentElement.lang || "");
    const patchJobs = state.prodLane !== "motion" && jobListKeys === state.jobListKeys && ul.querySelector("li[data-job-id]");
    const keepJobScroll = ul.scrollTop;
    if (patchJobs) {
      for (const j of jobs) {
        if (j.status !== "running") continue;
        const row = ul.querySelector(`li[data-job-id="${CSS.escape(j.id)}"]`);
        const prog = row?.querySelector(".job-prog");
        if (prog) prog.textContent = `${j.progress || 0}%`;
        const fill = row?.querySelector(".job-inline-progress > span");
        if (fill) fill.style.width = `${Math.max(0, Math.min(100, Number(j.progress) || 0))}%`;
      }
    } else {
      state.jobListKeys = jobListKeys;
      ul.innerHTML = "";
    }
    const head = document.querySelector(".job-queue-head");
    if (head) {
      const qn = active.filter((j) => j.status === "queued").length;
      const rn = active.some((j) => j.status === "running");
      const label = laneLabel(state.prodLane);
      head.textContent = rn
        ? `${label} · ${tf("prod.queueRun", { n: qn })}`
        : qn
          ? `${label} · ${tf("prod.queueN", { n: qn })}`
          : `${label} · ${tt("prod.queue")}`;
    }
    const activeOrder = new Map(active.map((j, i) => [j.id, i + 1]));
    const longGroups = state.prodLane === "motion" ? motionLongGroups(laneJobs) : new Map();
    const shownLong = new Set();
    if (!patchJobs) for (const j of jobs) {
      const longGroup = longGroups.get(j.motion_long_id);
      if (longGroup) {
        if (!shownLong.has(longGroup.id)) {
          shownLong.add(longGroup.id);
          ul.appendChild(renderMotionLongCard(longGroup));
        }
        continue;
      }
      const li = document.createElement("li");
      if (j.director_parent_id) li.classList.add('job-director-child');
      if (j.status === "running") li.classList.add("job-running");
      if (j.status) li.classList.add("job-state-" + j.status);
      const left = document.createElement("div");
      const st =
        j.status === "done" ? "st-done" : j.status === "running" ? "st-run" : j.status === "error" ? "st-err" : "";
      const pct =
        j.status === "running"
          ? ` <span class="job-prog">${j.progress || 0}%</span>`
          : j.status === "queued"
            ? ""
            : "";
      const err = j.status === "error" && j.error ? ` — ${String(j.error).slice(0, 60)}` : "";
      const lowSteps = j.low_step_warning
        ? ` <small class="muted" title="${htmlEsc(tf("job.lowStepsTitle", { n: j.steps }))}">⚠ ${htmlEsc(tf("job.lowSteps", { n: j.steps }))}</small>`
        : "";
      const sira = activeOrder.has(j.id)
        ? `<span class="job-sira">#${activeOrder.get(j.id)}</span> `
        : "";
      const stName = tt("job." + j.status);
      let stText = stName.indexOf("job.") === 0 ? j.status : stName;
      if (j.mode === "sketch_frame" && j.status === "done") {
        stText = tt(sketchReviewState(j) === "approved" ? "sketch.stateApproved" : "sketch.stateAwaiting");
      }
      left.innerHTML = `${sira}<span class="${st}">${stText}</span>${pct} · ${htmlEsc((j.scene_title || j.prompt || "").slice(0, 60))}${err}${lowSteps}`;
      if (j.director_chain_role) {
        const badge = document.createElement('small');
        badge.className = 'director-chain-badge';
        badge.textContent = j.director_parent_id ? '↳ Continuum' : tt('mode.t2v');
        left.prepend(badge);
      }
      if (j.status === "queued" && state.prodLane !== "director") {
        li.draggable = true;
        li.dataset.jobId = j.id;
        li.classList.add("job-draggable");
        if (state.queueJustMoved === j.id) {
          state.queueJustMoved = null;
          li.classList.add("job-settle");
          li.addEventListener("animationend", () => li.classList.remove("job-settle"), { once: true });
        }
        const grip = document.createElement("span");
        grip.className = "job-drag-handle";
        grip.textContent = "⋮⋮";
        grip.title = tt("queue.dragTitle");
        grip.setAttribute("aria-hidden", "true");
        left.prepend(grip);
      }
      const stillJob = j.mode === "qwen_sheet" || j.mode === "qwen_frame" || j.mode === "sketch_frame";
      if (j.mode === "sketch_frame" && j.frame_url) {
        const still = document.createElement("img");
        still.className = "job-still";
        still.src = j.frame_url;
        still.alt = "";
        still.onclick = (e) => {
          e.stopPropagation();
          openCinemaStill(j.frame_url, j.scene_title || "");
        };
        left.prepend(still);
      }
      if (stillJob && j.status === "running") {
        const track = document.createElement("div");
        track.className = "job-inline-progress";
        track.setAttribute("role", "progressbar");
        track.setAttribute("aria-valuemin", "0");
        track.setAttribute("aria-valuemax", "100");
        track.setAttribute("aria-valuenow", String(Math.max(0, Math.min(100, Number(j.progress) || 0))));
        const fill = document.createElement("span");
        fill.style.width = `${Math.max(0, Math.min(100, Number(j.progress) || 0))}%`;
        track.appendChild(fill);
        left.appendChild(track);
        const label = document.createElement("small");
        label.className = "job-inline-label";
        label.textContent = localizeSystemLabel(j.progress_label) || tt("ui.qwenGenerating");
        left.appendChild(label);
      }
      left.title = j.error || j.prompt || "";
      left.style.cursor = j.prompt ? "pointer" : "";
      if (j.prompt) {
        left.onclick = (e) => {
          e.stopPropagation();
          openPromptView(
            j.prompt,
            jobProductionMeta(j),
            j.seed, j.id
          );
        };
      }
      const right = document.createElement("div");
      right.className = "job-actions";
      if (j.prompt) {
        const cp = document.createElement("button");
        cp.textContent = tt("job.prompt");
        cp.className = "btn-ghost";
        cp.title = tt("job.promptTitle");
        cp.onclick = (e) => {
          e.stopPropagation();
          openPromptView(
            j.prompt,
            jobProductionMeta(j),
            j.seed, j.id
          );
        };
        right.appendChild(cp);
      }
      if (j.mode === "sketch_frame" && (j.status === "done" || j.status === "error")) {
        const review = document.createElement("button");
        review.textContent = tt("sketch.reviewTitle");
        review.className = `${sketchReviewState(j) === "awaiting" ? "btn-secondary" : "btn-ghost"} job-action-main`;
        review.onclick = (e) => {
          e.stopPropagation();
          openSketchReview(j.id);
        };
        right.appendChild(review);
      }
      if (j.film_id && String(j.film_id) !== String(ensureCinema().film_id || "")) {
        const openFilm = document.createElement("button");
        openFilm.textContent = tt("job.openOwningFilm") || "Ait olduğu filmi aç";
        openFilm.className = "btn-secondary job-open-film";
        openFilm.dataset.filmId = String(j.film_id || "");
        openFilm.dataset.shotId = String(j.shot_id || "");
        openFilm.onclick = (e) => {
          e.stopPropagation();
          void openOwningFilm(j.film_id, "", j.shot_id || "");
        };
        right.appendChild(openFilm);
      }
      if (j.status === "done") {
        if (!stillJob) {
          const b = document.createElement("button");
          b.textContent = tt("job.play");
          b.className = "btn-secondary job-action-main";
          b.onclick = () => {
            selectJob(j, { autoplay: true });
            showMotionResult();
          };
          right.appendChild(b);
        }
        const rm = document.createElement("button");
        rm.textContent = tt("job.del");
        rm.className = "btn-ghost job-action-delete";
        rm.onclick = (e) => {
          e.stopPropagation();
          void deleteJob(j.id);
        };
        right.appendChild(rm);
      } else if (j.status === "error" || j.status === "cancelled") {
        const b = document.createElement("button");
        b.textContent = tt("job.retry");
        b.className = "btn-secondary job-action-main";
        b.onclick = async (e) => {
          e.stopPropagation();
          b.disabled = true;
          try {
            const r = await fetch(`/api/jobs/${j.id}/retry`, { method: "POST" });
            const data = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(errDetail(data));
            toast(tt("toast.retryQueued"));
            await refreshJobs();
          } catch (err) {
            toast(String(err.message || err));
            b.disabled = false;
          }
        };
        right.appendChild(b);
        const rm = document.createElement("button");
        rm.textContent = tt("job.del");
        rm.className = "btn-ghost job-action-delete";
        rm.onclick = (e) => {
          e.stopPropagation();
          void deleteJob(j.id);
        };
        right.appendChild(rm);
      } else {
        // Each live queue row can be stopped independently. This deliberately
        // differs from the toolbar action, which cancels the whole queue.
        const stop = document.createElement("button");
        stop.textContent = tt("job.stop");
        stop.className = "btn-ghost btn-job-stop";
        stop.title = tt("job.stopTitle");
        stop.onclick = async (e) => {
          e.stopPropagation();
          // The list re-renders and shifts while rendering; a stray click must not discard work.
          const confirmKey = j.status === "running" ? "job.stopConfirmRunning" : "job.stopConfirmQueued";
          if (!tConfirm(confirmKey, { title: (j.scene_title || j.prompt || "").slice(0, 80) })) return;
          stop.disabled = true;
          try {
            const r = await fetch(`/api/jobs/${j.id}/cancel`, { method: "POST" });
            const data = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(errDetail(data));
            tToast("toast.stopped");
            await refreshJobs();
          } catch (err) {
            toast(String(err.message || err));
            stop.disabled = false;
          }
        };
        right.appendChild(stop);
        const order = document.createElement("span");
        order.className = "job-order";
        if (j.batch_index) {
          order.textContent = `${j.batch_index}/${j.batch_total}`;
        } else if (activeOrder.has(j.id)) {
          order.textContent = tf("job.order", { i: String(activeOrder.get(j.id)), total: String(active.length) });
        }
        if (order.textContent) right.appendChild(order);
      }
      li.dataset.jobId = j.id;
      li.appendChild(left);
      li.appendChild(right);
      ul.appendChild(li);
    }
    if (!patchJobs) ul.scrollTop = keepJobScroll;
    const running = active.find((j) => j.status === "running")
      || state.jobs.find((j) => j.status === "running");
    const queuedJobs = active.filter((j) => j.status === "queued");
    const queued = queuedJobs.length;

    /** Progress bar = THIS clip's Comfy % (same idea as ComfyUI). Batch is text-only. */
    function productionBar(job) {
      if (!job) return { pct: 0, label: "" };
      const bi = Number(job.batch_index) || 0;
      const bt = Number(job.batch_total) || 0;
      const step = job.comfy_step;
      const stepMax = job.comfy_step_max;
      const progressSource = job.progress_source;
      let clipPct = Math.max(0, Math.min(100, Number(job.progress) || 0));
      // Prefer live Comfy sampler fraction when present
      if (progressSource !== "queue" && step != null && stepMax > 0) {
        clipPct = Math.max(0, Math.min(100, Math.round((100 * Number(step)) / Number(stepMax))));
      }
      let clipLabel = localizeSystemLabel(job.progress_label) || tt("prod.comfyProgress");
      if (progressSource !== "queue" && step != null && stepMax > 0 && !/(?:örnekleme|sampling)\s+\d+\/\d+/i.test(clipLabel)) {
        clipLabel = tf("job.sampling", { step: String(step), max: String(stepMax) });
      }
      const chunk = Number(job.continuum_chunk) || 0;
      const chunkTotal = Number(job.continuum_chunk_total) || 0;
      if (progressSource !== "queue" && chunk > 0 && chunkTotal > 1) {
        const parts = clipLabel.split(" · ");
        parts.splice(1, 0, tf("job.continuumChunk", { n: String(chunk), total: String(chunkTotal) }));
        clipLabel = parts.join(" · ");
      }
      const bits = [];
      if (bi > 0 && bt > 0) bits.push(`${bi}/${bt}`);
      bits.push(clipLabel);
      if (bi > 0 && bt > 1) {
        const sameBatch = state.jobs.filter(
          (j) => Number(j.batch_total) === bt && Number(j.batch_index) > 0
        );
        const doneCount = sameBatch.filter((j) => j.status === "done").length;
        const completed = Math.max(doneCount, bi - 1);
        const overall = ((completed + clipPct / 100) / bt) * 100;
        bits.push(tf("job.batchSeries", { pct: String(Math.round(overall)) }));
      }
      return {
        pct: Math.max(1, clipPct || 1),
        label: bits.join(" · "),
      };
    }
    window.H3ProductionBar = productionBar;

    if (running) {
      // Active work — cancel any pending hide and show live %
      if (state.progressHideTimer) {
        clearTimeout(state.progressHideTimer);
        state.progressHideTimer = null;
      }
      state.lastRunningId = running.id;
      const batch = running.batch_index ? ` ${running.batch_index}/${running.batch_total}` : "";
      const res =
        running.width && running.height ? ` · ${running.width}×${running.height}` : "";
      toast(tf("toast.rendering", { batch, res }));
      const bar = productionBar(running);
      setProgress(bar.pct, bar.label, true);
    } else if (queued) {
      if (state.progressHideTimer) {
        clearTimeout(state.progressHideTimer);
        state.progressHideTimer = null;
      }
      const next = queuedJobs[0];
      const siraN = next && activeOrder.get(next.id);
      const idx = next?.batch_index
        ? ` ${next.batch_index}/${next.batch_total}`
        : siraN
          ? ` #${siraN}`
          : "";
      toast(tf("toast.queuedN", { idx, n: String(queued) }));
      const bar = productionBar(next);
      setProgress(Math.max(0.5, bar.pct), bar.label || tt("prod.wait"), true);
    } else {
      // Idle: no running / queued — resolve last transition, then clear sticky bar
      const finishedId = state.lastRunningId;
      if (finishedId) {
        const j = state.jobs.find((x) => x.id === finishedId);
        state.lastRunningId = null;
        if (
          state.pendingContinueChild &&
          state.jobs.find((x) => x.id === state.pendingContinueChild && x.status === "done")
        ) {
          const childId = state.pendingContinueChild;
          state.pendingContinueChild = null;
          state.continueFrom = childId;
          setProduceMode("continue");
          void setContinueMode(childId, { silent: true });
        }
        if (j?.status === "done") {
          toast(
            tf("job.metaReady", { dur: String(jobVideoSeconds(j)), sec: tt("sec"), seed: String(j.seed) }) + (j.width ? ` · ${j.width}×${j.height}` : "")
          );
          setProgress(100, tt("prod.done"), true);
          scheduleHideProgress(2200);
          if (j.output?.url) {
            selectJob(j, { play: true, quiet: true });
          }
          fillContinueSource();
        } else if (j?.status === "cancelled") {
          tToast("toast.stopped");
          setProgress(0, tt("job.cancelled"), true);
          scheduleHideProgress(1400);
        } else if (j?.status === "error") {
          toast(tf("toast.errorShort", { msg: String(j.error || "").slice(0, 80) }));
          setProgress(0, "hata", true);
          scheduleHideProgress(2200);
        } else {
          // Job removed from list (geçmiş temiz / reset)
          hideProgressNow();
          tToast("prod.ready");
        }
      } else if (!state.progressHideTimer) {
        // Nothing active and not in brief post-finish display — kill sticky bar
        const wrap = $("progress-wrap");
        if (wrap && !wrap.classList.contains("hidden")) {
          setProgress(0, "", false);
        }
        const pt = $("prod-text");
        if (pt && /^(İptal|Üret|Sirada|Sırada|Stopped|Rendering|Queued|Cancel)/i.test(pt.textContent || "")) {
          toast(tt("prod.ready"));
        }
      }
    }
  }

  function setGalleryKind(kind) {
    const next = kind === "photo" ? "photo" : "video";
    const changed = state.galleryKind !== next;
    state.galleryKind = next;
    document.querySelectorAll("#gallery-kind-switch [data-gallery-kind]").forEach((button) => {
      button.classList.toggle("on", button.dataset.galleryKind === state.galleryKind);
    });
    $("btn-gallery-concat")?.classList.toggle("hidden", state.galleryKind !== "video");
    $("btn-gallery-video-select")?.classList.toggle("hidden", state.galleryKind !== "video");
    $("btn-gallery-download-zip")?.classList.toggle("hidden", state.galleryKind !== "video");
    $("btn-gallery-video-delete")?.classList.toggle("hidden", state.galleryKind !== "video" || !state.galleryVideoSelectMode);
    $("btn-gallery-photo-select")?.classList.toggle("hidden", state.galleryKind !== "photo");
    $("btn-gallery-photo-delete")?.classList.toggle("hidden", state.galleryKind !== "photo" || !state.galleryPhotoSelectMode);
    $("btn-gallery-merge-cancel")?.classList.toggle("hidden", state.galleryKind !== "video" || !state.galleryMergeMode);
    if (state.galleryKind !== "video" && state.galleryMergeMode) exitGalleryMergeMode();
    if (state.galleryKind !== "video" && state.galleryVideoSelectMode) {
      state.galleryVideoSelectMode = false;
      state.galleryVideoPickIds = [];
    }
    if (state.galleryKind !== "photo" && state.galleryPhotoSelectMode) {
      state.galleryPhotoSelectMode = false;
      state.galleryPhotoPickNames = [];
    }
    // Drop stale cards/signature when switching tabs so video/photo never reuse each other.
    if (changed) {
      const grid = $("gallery-grid");
      if (grid) {
        delete grid.dataset.gallerySignature;
        grid.innerHTML = `<p class="muted">${tt("gallery.loading")}</p>`;
      }
      galleryRenderToken += 1;
    }
    void renderGallery();
  }

  async function renderGalleryPhotos() {
    const grid = $("gallery-grid");
    if (!grid) return;
    delete grid.dataset.gallerySignature;
    grid.innerHTML = `<p class="muted">${tt("gallery.loading")}</p>`;
    try {
      const data = await fetch("/api/refs").then((r) => r.json());
      const photos = data.items || [];
      if (!photos.length) {
        grid.innerHTML = `<p class="muted">${tt("gallery.photosEmpty")}</p>`;
        syncGalleryPhotoToolbar();
        return;
      }
      grid.innerHTML = "";
      photos.forEach((photo, i) => {
        const card = document.createElement("div");
        card.className = "gallery-card gallery-photo-card";
        card.dataset.photoName = photo.name || "";
        const when = photo.created_at
          ? new Date(Number(photo.created_at) * 1000).toLocaleString(uiLocale("en-US"), {
              day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
            })
          : "";
        const bytes = Number(photo.bytes || 0);
        const size = bytes >= 1024 * 1024
          ? `${(bytes / (1024 * 1024)).toFixed(1)} MB`
          : bytes ? `${Math.max(1, Math.round(bytes / 1024))} KB` : "";
        const format = String(photo.name || "").split(".").pop()?.toUpperCase() || "IMAGE";
        const picked = state.galleryPhotoPickNames.includes(photo.name);
        card.classList.toggle("is-merge-picked", state.galleryPhotoSelectMode && picked);
        card.innerHTML = `<div class="gallery-ord">#${photos.length - i}</div><div class="gallery-thumb"><img class="gallery-photo" src="${photo.url}" alt="${photo.name || tt("gallery.photo")}" />${state.galleryPhotoSelectMode ? `<button type="button" class="gallery-merge-pick"><span class="gallery-merge-ring${picked ? " is-on" : ""}"></span><span class="gallery-merge-badge${picked ? " is-on" : ""}">${picked ? "✓" : ""}</span></button>` : ""}${photo.prompt ? `<button type="button" class="gallery-prompt" title="${tt("gallery.promptTitle")}">P</button>` : ""}<button type="button" class="gallery-del" title="${tt("gallery.deleteTitle")}" aria-label="${tt("gallery.deleteAria")}">×</button></div><div class="meta"><span class="gallery-photo-meta">${format}${size ? " · " + size : ""}${when ? " · " + when : ""}</span></div>`;
        const image = card.querySelector(".gallery-photo");
        image.onload = () => {
          const meta = card.querySelector(".gallery-photo-meta");
          if (meta) meta.textContent = `${format} · ${image.naturalWidth}×${image.naturalHeight}${size ? " · " + size : ""}${when ? " · " + when : ""}`;
        };
        const promptButton = card.querySelector(".gallery-prompt");
        if (promptButton) promptButton.onclick = (event) => {
          event.stopPropagation();
          openPromptView(photo.prompt, `${format}${size ? " · " + size : ""}`, "");
        };
        const deleteButton = card.querySelector(".gallery-del");
        if (deleteButton) deleteButton.onclick = async (event) => {
          event.stopPropagation();
          if (!tConfirm("confirm.deleteCard")) return;
          try {
            const response = await fetch(`/api/refs/${encodeURIComponent(photo.name)}`, { method: "DELETE" });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(errDetail(data));
            await renderGalleryPhotos();
          } catch (error) {
            toast(String(error.message || error));
          }
        };
        const pickButton = card.querySelector(".gallery-merge-pick");
        if (pickButton) pickButton.onclick = (event) => { event.stopPropagation(); toggleGalleryPhotoPick(photo.name); };
        card.onclick = () => state.galleryPhotoSelectMode ? toggleGalleryPhotoPick(photo.name) : openCinemaStill(photo.url, photo.name || tt("gallery.photo"));
        grid.appendChild(card);
      });
      syncGalleryPhotoToolbar();
    } catch {
      grid.innerHTML = `<p class="muted">${tt("gallery.fail")}</p>`;
    }
  }

  function toggleGalleryPhotoPick(name) {
    const index = state.galleryPhotoPickNames.indexOf(name);
    if (index >= 0) state.galleryPhotoPickNames.splice(index, 1);
    else state.galleryPhotoPickNames.push(name);
    patchGalleryPhotoSelection();
  }

  function patchGalleryPhotoSelection() {
    const picks = state.galleryPhotoPickNames || [];
    document.querySelectorAll("#gallery-grid .gallery-photo-card").forEach((card) => {
      const selected = state.galleryPhotoSelectMode && picks.includes(card.dataset.photoName || "");
      card.classList.toggle("is-merge-picked", selected);
      card.querySelector(".gallery-merge-ring")?.classList.toggle("is-on", selected);
      const badge = card.querySelector(".gallery-merge-badge");
      if (badge) {
        badge.classList.toggle("is-on", selected);
        badge.textContent = selected ? "✓" : "";
      }
    });
    syncGalleryPhotoToolbar();
  }

  function syncGalleryPhotoToolbar() {
    const select = $("btn-gallery-photo-select");
    const remove = $("btn-gallery-photo-delete");
    if (select) select.textContent = state.galleryPhotoSelectMode ? tt("ui.finishSelection") : tt("ui.selectPhotos");
    if (remove) {
      remove.classList.toggle("hidden", state.galleryKind !== "photo" || !state.galleryPhotoSelectMode);
      remove.textContent = tf("ui.deleteSelected", { n: state.galleryPhotoPickNames.length });
      remove.disabled = !state.galleryPhotoPickNames.length;
    }
    syncGallerySelectAll();
  }

  async function deletePickedGalleryPhotos() {
    const names = [...state.galleryPhotoPickNames];
    if (!names.length || !confirm(tf("ui.deletePhotosConfirm", { n: names.length }))) return;
    try {
      await Promise.all(names.map(async (name) => {
        const response = await fetch(`/api/refs/${encodeURIComponent(name)}`, { method: "DELETE" });
        if (!response.ok) throw new Error(name);
      }));
      state.galleryPhotoPickNames = [];
      state.galleryPhotoSelectMode = false;
      syncGalleryPhotoToolbar();
      await renderGalleryPhotos();
    } catch (error) { toast(String(error.message || error)); }
  }

  const galleryPosters = new Map();
  let galleryRenderToken = 0;
  function rememberGalleryPoster(id, video) {
    if (!id || galleryPosters.has(id) || !(video.videoWidth > 0)) return;
    const canvas = document.createElement("canvas");
    canvas.width = Math.min(320, video.videoWidth);
    canvas.height = Math.max(1, Math.round(canvas.width * video.videoHeight / video.videoWidth));
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    try { galleryPosters.set(id, canvas.toDataURL("image/jpeg", 0.7)); video.poster = galleryPosters.get(id); }
    catch { /* keep the decoded frame when the canvas cannot be read */ }
  }
  function pumpGalleryThumbs() {
    const grid = $("gallery-grid");
    if (!grid || grid.closest("#view-gallery")?.classList.contains("hidden")) return;
    const scroller = grid.closest(".gallery-panel") || grid;
    const box = scroller.getBoundingClientRect();
    const top = Math.max(box.top, 0);
    const bottom = Math.min(box.bottom, window.innerHeight || box.bottom);
    let active = grid.querySelectorAll("video[data-loading='1']").length;
    for (const video of grid.querySelectorAll("video[data-src]")) {
      if (active >= 2) break;
      const item = video.getBoundingClientRect();
      if (item.bottom < top - 80 || item.top > bottom + 240) continue;
      video.dataset.loading = "1";
      video.preload = "metadata";
      video.src = video.dataset.src;
      delete video.dataset.src;
      active += 1;
    }
  }
  async function renderGallery() {
    const grid = $("gallery-grid");
    if (!grid) return;
    if (state.galleryKind === "photo") return renderGalleryPhotos();
    const token = ++galleryRenderToken;
    // Photo cards also use .gallery-card; never treat them as a warm video cache.
    if (grid.querySelector(".gallery-photo-card")) {
      delete grid.dataset.gallerySignature;
      grid.innerHTML = `<p class="muted">${tt("gallery.loading")}</p>`;
    }
    const hadVideoCards = !!grid.querySelector(".gallery-card:not(.gallery-photo-card)");
    if (!hadVideoCards) grid.innerHTML = `<p class="muted">${tt("gallery.loading")}</p>`;
    let done = [];
    try {
      const data = await fetch("/api/gallery").then((r) => r.json());
      if (token !== galleryRenderToken || state.galleryKind !== "video") return;
      done = (data.items || []).slice();
      state.galleryItems = done;
      state.galleryLoaded = true;
    } catch {
      if (token !== galleryRenderToken || state.galleryKind !== "video") return;
      if (!hadVideoCards) grid.innerHTML = `<p class="muted">${tt("gallery.fail")}</p>`;
      return;
    }
    // Newest finished first (left) → oldest right
    done.sort((a, b) => {
      const ta = Number(a.done_at || a.created_at || 0);
      const tb = Number(b.done_at || b.created_at || 0);
      if (tb !== ta) return tb - ta;
      return (Number(b.batch_index) || 0) - (Number(a.batch_index) || 0);
    });
    if (!done.length) {
      grid.innerHTML = `<p class="muted">${tt("gallery.empty")}</p>`;
      delete grid.dataset.gallerySignature;
      syncMergeToolbar();
      syncGallerySelectAll();
      return;
    }
    const signature = ["video", state.galleryMergeMode ? 1 : 0, state.galleryVideoSelectMode ? 1 : 0, document.documentElement.lang || "", ...done.map((item) => item.id)].join("|");
    const scroller = grid.closest(".gallery-panel") || grid;
    if (!scroller.dataset.thumbScroll) {
      scroller.dataset.thumbScroll = "1";
      scroller.addEventListener("scroll", () => pumpGalleryThumbs(), { passive: true });
    }
    if (signature === grid.dataset.gallerySignature && grid.querySelector(".gallery-card:not(.gallery-photo-card)")) {
      syncMergeToolbar();
      syncGalleryMergeHeader();
      syncGalleryVideoToolbar();
      pumpGalleryThumbs();
      return;
    }
    grid.dataset.gallerySignature = signature;
    const fragment = document.createDocumentFragment();
    const mergeOn = !!state.galleryMergeMode;
    const picked = state.mergePickIds || [];
    const videoSelectOn = !!state.galleryVideoSelectMode;
    const videoPicked = state.galleryVideoPickIds || [];
    done.forEach((j, i) => {
      const card = document.createElement("div");
      card.className = "gallery-card";
      card.dataset.id = j.id;
      const pickOrder = picked.indexOf(j.id);
      const videoPick = videoPicked.includes(j.id);
      if (pickOrder >= 0 || (videoSelectOn && videoPick)) card.classList.add("is-merge-picked");
      const url = j.url || `/api/gallery/${j.id}/video`;
      const ord =
        j.batch_index && j.batch_total
          ? `${j.batch_index}/${j.batch_total}`
          : `#${done.length - i}`;
      const when = j.done_at || j.created_at;
      const clock = when
        ? new Date(Number(when) * 1000).toLocaleString(uiLocale("en-US"), {
            day: "2-digit",
            month: "2-digit",
            hour: "2-digit",
            minute: "2-digit",
          })
        : "";
      let renderLabel = "";
      let rs = j.render_sec;
      if (rs == null && j.started_at != null && j.done_at != null) {
        rs = Math.max(0, Math.round(Number(j.done_at) - Number(j.started_at)));
      } else if (rs == null && j.created_at != null && j.done_at != null) {
        rs = Math.max(0, Math.round(Number(j.done_at) - Number(j.created_at)));
      }
      if (rs != null && Number.isFinite(Number(rs))) {
        const sec = Math.max(0, Math.round(Number(rs)));
        if (sec < 60) renderLabel = tt("gallery.renderUnderMin");
        else {
          const h = Math.floor(sec / 3600);
          const m = Math.floor((sec % 3600) / 60);
          renderLabel = h > 0 ? tf("gallery.renderHM", { h: String(h), m: String(m) }) : tf("gallery.renderM", { m: String(m) });
        }
      }
      card.innerHTML = `
        <div class="gallery-ord">${i === 0 ? tt("gallery.newPrefix") : ""}${ord}</div>
        <button type="button" class="gallery-del" title="${tt("gallery.deleteTitle")}" aria-label="${tt("gallery.deleteAria")}">×</button>
        <a class="gallery-download" href="/api/gallery/${encodeURIComponent(j.id)}/video?dl=1" download title="${tt('gallery.download')}" aria-label="${tt('gallery.download')}">↓</a>
        <div class="gallery-thumb">
          <video muted playsinline preload="none"></video>
          <button type="button" class="gallery-merge-pick${mergeOn || videoSelectOn ? "" : " hidden"}" aria-label="${tt("merge.pick")}">
            <span class="gallery-merge-ring${pickOrder >= 0 || videoPick ? " is-on" : ""}"></span>
            <span class="gallery-merge-badge${pickOrder >= 0 || videoPick ? " is-on" : ""}">${pickOrder >= 0 ? pickOrder + 1 : videoPick ? "✓" : ""}</span>
          </button>
          ${j.prompt ? `<button type="button" class="gallery-prompt" title="${tt("gallery.promptTitle")}">P</button>` : ""}
          <button type="button" class="gallery-cont" title="${tt("gallery.contTitle")}">${tt("gallery.contBtn")}</button>
          <button type="button" class="gallery-still btn-ghost" title="${tt("gallery.stillTitle")}">${tt("gallery.stillBtn")}</button>
        </div>
        <div class="meta">${j.duration != null ? jobVideoSeconds(j) + tt("sec") + " · " : ""}${j.width || "?"}×${j.height || "?"} · ${j.mode || "t2v"}${renderLabel ? " · " + renderLabel : ""}${clock ? " · " + clock : ""}</div>`;
      const repeat = document.createElement("button");
      repeat.type = "button";
      repeat.className = "btn-secondary gallery-reproduce";
      repeat.textContent = tt("clip.reproduce");
      repeat.title = tt("clip.reproduceHelp");
      repeat.onclick = (event) => {
        event.stopPropagation();
        void reproduceClip(j.id, repeat);
      };
      card.appendChild(repeat);
      const thumb = card.querySelector("video");
      if (thumb) {
        if (galleryPosters.has(j.id)) thumb.poster = galleryPosters.get(j.id);
        thumb.dataset.src = `${url}#t=0.1`;
        const release = () => { delete thumb.dataset.loading; pumpGalleryThumbs(); };
        thumb.addEventListener("loadeddata", () => { rememberGalleryPoster(j.id, thumb); release(); });
        thumb.addEventListener("error", release);
      }
      const pickBtn = card.querySelector(".gallery-merge-pick");
      card.querySelector('.gallery-download').onclick = e => e.stopPropagation();
      if (pickBtn) {
        pickBtn.classList.toggle("hidden", !mergeOn && !videoSelectOn);
        pickBtn.onclick = (e) => {
          e.preventDefault();
          e.stopPropagation();
          if (videoSelectOn) toggleGalleryVideoPick(j.id);
          else toggleGalleryMergePick(j.id);
        };
      }
      const delBtn = card.querySelector(".gallery-del");
      if (delBtn) {
        delBtn.onclick = (e) => {
          e.preventDefault();
          e.stopPropagation();
          void deleteGalleryItem(j.id);
        };
      }
      const pBtn = card.querySelector(".gallery-prompt");
      if (pBtn) {
        pBtn.onclick = (e) => {
          e.preventDefault();
          e.stopPropagation();
          openPromptView(
            j.prompt,
            jobProductionMeta(j),
            j.seed, j.id, url
          );
        };
      }
      const contBtn = card.querySelector(".gallery-cont");
      if (contBtn) {
        contBtn.onclick = (e) => {
          e.preventDefault();
          e.stopPropagation();
          void useClipAsContinue(j);
        };
      }
      const stillBtn = card.querySelector(".gallery-still");
      if (stillBtn) {
        stillBtn.onclick = (e) => {
          e.preventDefault();
          e.stopPropagation();
          void stillFromGalleryClip(j);
        };
      }
      card.onclick = () => {
        if (state.galleryVideoSelectMode) {
          toggleGalleryVideoPick(j.id);
          return;
        }
        if (state.galleryMergeMode) {
          toggleGalleryMergePick(j.id);
          return;
        }
        const live = state.jobs.find((x) => x.id === j.id && x.status === "done");
        const meta = `${j.duration != null ? jobVideoSeconds(j) + tt("sec") + " · " : ""}${j.width || "?"}×${j.height || "?"}`;
        if (live) {
          selectJob(live, { autoplay: true });
        } else {
          showPlayerVideo(url, j.id, j.prompt || "", j.download_name || "", { autoplay: true });
          setClipPrompt(j.prompt || "", meta, j.seed);
          toast(tf("gallery.archiveMeta", { meta }));
        }
        showMotionResult();
        $("view-gallery").classList.add("hidden");
        closePromptView();
      };
      fragment.appendChild(card);
    });
    grid.replaceChildren(fragment);
    pumpGalleryThumbs();
    requestAnimationFrame(pumpGalleryThumbs);
    syncMergeToolbar();
    syncGalleryMergeHeader();
    syncGalleryVideoToolbar();
  }

  function toggleGalleryVideoPick(id) {
    const picks = state.galleryVideoPickIds;
    const index = picks.indexOf(id);
    if (index >= 0) picks.splice(index, 1);
    else picks.push(id);
    patchGalleryVideoSelection();
  }

  function patchGalleryVideoSelection() {
    const picks = state.galleryVideoPickIds || [];
    document.querySelectorAll("#gallery-grid .gallery-card:not(.gallery-photo-card)").forEach((card) => {
      const selected = state.galleryVideoSelectMode && picks.includes(card.dataset.id || "");
      card.classList.toggle("is-merge-picked", selected);
      card.querySelector(".gallery-merge-ring")?.classList.toggle("is-on", selected);
      const badge = card.querySelector(".gallery-merge-badge");
      if (badge) {
        badge.classList.toggle("is-on", selected);
        badge.textContent = selected ? "✓" : "";
      }
    });
    syncGalleryVideoToolbar();
  }

  function syncGalleryVideoToolbar() {
    const select = $("btn-gallery-video-select");
    const remove = $("btn-gallery-video-delete");
    if (select) select.textContent = state.galleryVideoSelectMode ? tt("ui.finishSelection") : tt("ui.selectVideos");
    if (remove) {
      remove.classList.toggle("hidden", state.galleryKind !== "video" || !state.galleryVideoSelectMode);
      remove.textContent = tf("ui.deleteSelected", { n: state.galleryVideoPickIds.length });
      remove.disabled = !state.galleryVideoPickIds.length;
    }
    syncGallerySelectAll();
  }

  // Gallery select all.
  // Picks of items deleted elsewhere do not count, so "all" means every item currently listed.
  function gallerySelectAllNext(allIds, picked) {
    const full = allIds.length > 0 && allIds.every((id) => picked.includes(id));
    return { full, next: full ? [] : [...allIds] };
  }
  // End gallery select all.

  function galleryListedIds() {
    if (state.galleryKind === "photo") {
      return [...document.querySelectorAll("#gallery-grid .gallery-photo-card")].map((card) => card.dataset.photoName || "").filter(Boolean);
    }
    return (state.galleryItems || []).map((item) => item.id).filter(Boolean);
  }

  function gallerySelecting() {
    return state.galleryKind === "photo" ? !!state.galleryPhotoSelectMode : !!state.galleryVideoSelectMode;
  }

  function syncGallerySelectAll() {
    const button = $("btn-gallery-select-all");
    if (!button) return;
    const picked = state.galleryKind === "photo" ? state.galleryPhotoPickNames : state.galleryVideoPickIds;
    const ids = galleryListedIds();
    const { full } = gallerySelectAllNext(ids, picked || []);
    button.classList.toggle("hidden", !gallerySelecting());
    button.disabled = !ids.length;
    button.textContent = full ? tt("gallery.selectNone") : tf("gallery.selectAll", { n: ids.length });
    button.title = tt("gallery.selectAllTitle");
    button.setAttribute("aria-pressed", full ? "true" : "false");
  }

  function toggleGallerySelectAll() {
    if (!gallerySelecting()) return;
    const photo = state.galleryKind === "photo";
    const { next } = gallerySelectAllNext(galleryListedIds(), (photo ? state.galleryPhotoPickNames : state.galleryVideoPickIds) || []);
    if (photo) {
      state.galleryPhotoPickNames = next;
      patchGalleryPhotoSelection();
    } else {
      state.galleryVideoPickIds = next;
      patchGalleryVideoSelection();
    }
  }

  async function deletePickedGalleryVideos() {
    const ids = [...state.galleryVideoPickIds];
    if (!ids.length || !confirm(tf("ui.deleteVideosConfirm", { n: ids.length }))) return;
    try {
      const before = await refreshPlayerNavigation(state.selectedJobId);
      const selectedId = state.selectedJobId;
      const replacement = ids.includes(selectedId)
        ? adjacentVideoAfterDeletion(before, selectedId, ids)
        : null;
      await Promise.all(ids.map(async (id) => {
        const response = await fetch(`/api/gallery/${encodeURIComponent(id)}`, { method: "DELETE" });
        if (!response.ok) throw new Error(id);
      }));
      await refreshPlayerNavigation(selectedId);
      if (ids.includes(selectedId)) {
        const target = replacement && playerVideoItems().find((item) => item.id === replacement.id);
        if (target) showPlayerVideo(target.url, target.id, target.prompt || "", target.download_name || "");
        else clearPlayer({ quiet: true });
      }
      state.galleryVideoPickIds = [];
      state.galleryVideoSelectMode = false;
      syncGalleryVideoToolbar();
      await renderGallery();
      tToast("toast.galleryDeleted");
    } catch (error) { toast(String(error.message || error)); }
  }

  async function deleteGalleryItem(itemId) {
    if (!itemId) return;
    if (!tConfirm("confirm.deleteGalleryVideo")) return;
    const before = await refreshPlayerNavigation(state.selectedJobId);
    const selectedId = state.selectedJobId;
    const replacement = selectedId === itemId
      ? adjacentVideoAfterDeletion(before, selectedId, [itemId])
      : null;
    document.querySelectorAll("#gallery-grid video").forEach((v) => {
      const src = v.getAttribute("src") || v.src || "";
      if (!src.includes(itemId)) return;
      try {
        v.pause();
      } catch {
        /* ignore */
      }
      v.removeAttribute("src");
      v.load();
    });
    try {
      const r = await fetch(`/api/gallery/${encodeURIComponent(itemId)}`, {
        method: "DELETE",
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      tToast("toast.galleryDeleted");
      await refreshPlayerNavigation(selectedId);
      if (selectedId === itemId) {
        const target = replacement && playerVideoItems().find((item) => item.id === replacement.id);
        if (target) showPlayerVideo(target.url, target.id, target.prompt || "", target.download_name || "");
        else clearPlayer({ quiet: true });
      }
      await renderGallery();
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  let jobsRefreshBusy = false;
  let jobsRefreshWait = Promise.resolve();
  async function refreshJobs(force) {
    if (jobsRefreshBusy) {
      await jobsRefreshWait;
      if (!force || jobsRefreshBusy) return;
    }
    jobsRefreshBusy = true;
    let release = () => {};
    jobsRefreshWait = new Promise((resolve) => { release = resolve; });
    try {
      const data = await fetch("/api/jobs").then((r) => r.json());
      const prevStatus = state.jobStatusSnapshot || {};
      state.jobs = data.jobs || [];
      const produceError = data.pending_produce_error;
      if (produceError && produceError.id !== state.pendingProduceErrorSeen
          && Date.now() / 1000 - Number(produceError.at || 0) < 1800) {
        state.pendingProduceErrorSeen = produceError.id;
        toast(tf("cinema.pendingProduceFailed", { err: errDetail({ detail: produceError.detail }) }));
      }
      state.queuePaused=!!data.queue_paused;
      const pauseButton=$('btn-queue-pause');
      if(pauseButton?.dataset){pauseButton.dataset.i18n=state.queuePaused?'queue.resume':'queue.pauseAfter';pauseButton.textContent=tt(pauseButton.dataset.i18n);}
      const running=state.jobs.some(job=>job.status==='running');
      const pauseRender=$('btn-render-pause');
      const activeRender=state.jobs.find(job=>job.status==='running' && job.render_control_ready && job.render_control_token);
      if(pauseRender?.dataset){
        pauseRender.classList.toggle?.('hidden',!activeRender);
        pauseRender.dataset.jobId=activeRender?.id || '';
        pauseRender.dataset.i18n=activeRender?.render_pause_requested?'render.resume':'render.pause';
        pauseRender.textContent=tt(pauseRender.dataset.i18n);
        pauseRender.title=tt('render.pauseHelp');
        pauseRender.setAttribute?.('aria-pressed',String(!!activeRender?.render_pause_requested));
      }
      const pending=state.jobs.some(job=>job.status==='queued');
      $('btn-stop')?.classList.toggle?.('hidden',!running);
      pauseButton?.classList.toggle?.('hidden',!running && !pending && !state.queuePaused);
      state.jobStatusSnapshot = Object.fromEntries(
        (state.jobs || []).map((j) => [j.id, j.status])
      );
      const sheetJustDone = (state.jobs || []).some(
        (j) =>
          j.sheet_attached &&
          j.status === "done" &&
          prevStatus[j.id] &&
          prevStatus[j.id] !== "done"
      );
      // Completed job history is not the asset library: it can contain images
      // the user has since deleted. Reload only after a newly completed sheet.
      if (sheetJustDone) state.cinemaSheetReloadPending = true;
      if (state.cinemaSheetReloadPending) {
        const typing =
          cinemaAssetCardsTyping("character") ||
          cinemaAssetCardsTyping("creature") ||
          cinemaAssetCardsTyping("vehicle") ||
          cinemaAssetCardsTyping("location");
        if (!typing) {
          await loadCinema();
          state.cinemaSheetReloadPending = false;
        }
      }
      renderJobs();
      paintOtherFilmNotice();
      document.dispatchEvent(new CustomEvent("h3-jobs", { detail: { jobs: state.jobs } }));
      noteMotionResults(prevStatus);
      autoPlayNewestFinished(prevStatus);
      syncMotionResultBadge();
      fillContinueSource();
      if (!$("view-cinema")?.classList.contains("hidden")) {
        syncCinemaShotJobs();
        if (!cinemaTypingShots()) renderCinemaAudio();
      }
      if (!document.body.classList.contains("ws-director") && !state.playerCleared && state.selectedJobId) {
        const j = state.jobs.find((x) => x.id === state.selectedJobId);
        if (j?.status === "done" && j.output?.url) {
          const player = $("player");
          if (player && !player.src.includes(j.id)) selectJob(j, { quiet: true });
        }
      }
      syncMergeToolbar();
      void pollFilmPlan();
    } catch {
      /* ignore */
    } finally {
      jobsRefreshBusy = false;
      release();
    }
  }

  function numOr(id, fallback) {
    const n = Number($(id)?.value);
    return Number.isFinite(n) ? n : fallback;
  }

  function clearContinueMode() {
    state.continueFrom = null;
    state.continueSourceManual = false;
    $("continue-box")?.classList.add("hidden");
  }

  async function ensureLastFrame(jobId) {
    const thumb = $("continue-thumb");
    const url = `/api/clips/${jobId}/last-frame?t=${Date.now()}`;
    try {
      const r = await fetch(`/api/jobs/${jobId}/prepare-last-frame`, { method: "POST" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data) || "last frame yok");
    } catch (e) {
      $("continue-box")?.classList.add("hidden");
      toast(String(e.message || e));
      return "";
    }
    if (thumb) {
      thumb.onload = () => $("continue-box")?.classList.remove("hidden");
      thumb.onerror = () => {
        $("continue-box")?.classList.add("hidden");
        tToast("toast.lastFrameFail");
      };
      thumb.src = url;
      thumb.alt = "last frame";
    }
    return url;
  }

  function findContinueJob(jobId) {
    return (
      state.jobs.find((j) => j.id === jobId) ||
      (state.galleryItems || []).find((j) => j.id === jobId) ||
      null
    );
  }

  function chainTipJob() {
    const active = state.jobs
      .filter((j) => j.status === "queued" || j.status === "running")
      .sort((a, b) => (Number(a.created_at) || 0) - (Number(b.created_at) || 0));
    if (active.length) return active[active.length - 1];
    const done = state.jobs
      .filter((j) => j.status === "done")
      .sort((a, b) => (Number(a.created_at) || 0) - (Number(b.created_at) || 0));
    if (done.length) return done[done.length - 1];
    const gal = state.galleryItems || [];
    return gal.length ? gal[0] : null;
  }

  async function useClipAsContinue(clip) {
    const jobId = typeof clip === "string" ? clip : clip && clip.id;
    if (!jobId) {
      tToast("toast.pickVideoFirst");
      return false;
    }
    if (!(state.galleryItems || []).length) {
      try {
        const data = await fetch("/api/gallery").then((r) => r.json());
        state.galleryItems = data.items || [];
      } catch {
        /* ignore */
      }
    }
    const job =
      (typeof clip === "object" && clip) ||
      findContinueJob(jobId) ||
      { id: jobId, status: "done", url: `/api/gallery/${jobId}/video` };
    state.selectedJobId = jobId;
    state.continueFrom = jobId;
    state.continueSourceManual = true;
    $("view-gallery")?.classList.add("hidden");
    $("view-support")?.classList.add("hidden");
    const url =
      job.url ||
      job.output?.url ||
      `/api/gallery/${jobId}/video`;
    showPlayerVideo(url, jobId, job.prompt || "");
    if (job.prompt) setClipPrompt(job.prompt, undefined, job.seed);
    setProduceMode("continue");
    await fillContinueSource();
    const sel = $("continue-source");
    if (sel) {
      if (![...sel.options].some((o) => o.value === jobId)) {
        const opt = document.createElement("option");
        opt.value = jobId;
        opt.textContent = tf("cont.galleryOption", { label: (job.prompt || jobId).slice(0, 42) });
        sel.appendChild(opt);
      }
      sel.value = jobId;
    }
    const ok = await setContinueMode(jobId);
    if (ok) $("prompt")?.focus();
    return ok;
  }

  async function setContinueMode(jobId, { silent = false } = {}) {
    let job = findContinueJob(jobId);
    if (!job && jobId) {
      job = { id: jobId, status: "done", url: `/api/gallery/${jobId}/video` };
      if (!(state.galleryItems || []).some((x) => x.id === jobId)) {
        state.galleryItems = [job, ...(state.galleryItems || [])];
      }
    }
    const status = job?.status || (job ? "done" : "");
    if (!job || !["done", "running", "queued", "archive"].includes(status)) {
      if (!silent) tToast("toast.continuePickJob");
      return false;
    }
    state.continueFrom = jobId;
    state.selectedJobId = jobId;
    // A continuation begins from this clip's last frame, so preserve its canvas.
    // Older gallery entries may lack `aspect`; derive it from their saved dimensions.
    syncContinueAspect(job);
    const sel = $("continue-source");
    if (sel) sel.value = jobId;
    const lab = $("continue-label");
    if (lab) {
      lab.textContent =
        status === "done" || status === "archive"
          ? `Son kare · ${(job.prompt || "").slice(0, 40)}`
          : tf("toast.continueAfterJob", { status, preview: (job.prompt || "").slice(0, 32) });
    }
    if (status === "done" || status === "archive") {
      $("continue-box")?.classList.remove("hidden");
      if (!silent) tToast("toast.continueFramePrep");
      await ensureLastFrame(jobId);
      if (!silent) tToast("toast.continueSourceReady");
    } else {
      $("continue-box")?.classList.add("hidden");
      if (!silent) tToast("toast.continueWillQueue");
    }
    return true;
  }

  function noteGenerate(msg) {
    toast(msg);
    const hint = $("gen-hint");
    if (hint && msg) hint.textContent = msg;
  }

  const SKETCH_DEFAULT_PROMPT = "The drawn scene comes to life with natural, gentle motion.";

  async function submitSketch(prompt) {
    const blob = await window.h3SketchBlob?.();
    if (!blob) {
      noteGenerate(tt("sketch.needDrawing"));
      return false;
    }
    const btn = $("btn-generate");
    if (btn) btn.disabled = true;
    try {
      const speedSettingsApplied = await pendingSpeedSpectrumApply;
      await waitForDraftLora();
      if (!speedSettingsApplied) throw Error(window.h3Lang?.() !== "tr"
        ? "Acceleration settings could not be saved; retry before generating."
        : "Hızlandırma ayarı kaydedilemedi; üretmeden önce tekrar deneyin.");
      await h3AccelerationLatestSave;
      noteGenerate(tt("sketch.uploading"));
      const form = new FormData();
      form.append("file", blob, "sketch.png");
      const upload = await fetch("/api/refs/upload", { method: "POST", body: form });
      const ref = await upload.json().catch(() => ({}));
      if (!upload.ok) throw new Error(errDetail(ref));
      const body = {
        prompt: withStyleLock(prompt || SKETCH_DEFAULT_PROMPT),
        duration: state.duration,
        aspect: state.aspect || "16:9",
        quality: state.quality,
        seed: numOr("seed", -1),
        ...collectGenerateKnobs(),
        sketch_name: ref.name,
        sketch_text: prompt,
        sketch_style: state.projectStyle || null,
        sketch_fidelity: window.h3SketchFidelity?.() || "balanced",
        sketch_method: window.h3SketchMethod?.() || "edit",
      };
      const r = await fetch("/api/sketch/frame", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      setSketchReviewId(data.id);
      setProdLane("motion");
      noteGenerate(tt("sketch.queued"));
      await refreshJobs();
      return true;
    } catch (e) {
      noteGenerate(String(e.message || e));
      return false;
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function submitGenerate() {
    const typed = $("prompt")?.value.trim() || "";
    const sectionPrompt = state.produceMode === "v2v" ? "" : String(window.getContinuumMainPrompt?.() || "").trim();
    let prompt = sectionPrompt || typed;
    if (handmadeSceneWorkflow()) {
      const sections = window.getVideoWorkflowPayload?.().continuum_segment_prompts;
      if (sections?.some(section => !section)) {
        noteGenerate(tt("dir.handmadeSectionsMissing"));
        return;
      }
    }
    if (!prompt && state.produceMode !== "v2v") {
      noteGenerate(tf("toast.writePrompt"));
      return false;
    }
    let mode = state.produceMode;
    if ((mode === "cinema" || mode === "storyboard") && state.studioWorkspace !== "director") {
      mode = "t2v";
      state.produceMode = "t2v";
    }
    if (mode === "cinema" || mode === "storyboard") {
      openCinemaStudio();
      noteGenerate(tf("toast.cinemaQueueFromStudio"));
      return false;
    }
    const isContinue = mode === "continue";
    const isRef = mode === "ref";
    const isFace = mode === "face";
    const isV2v = mode === "v2v";
    const isI2v = mode === "t2v" && state.newVideoInput === "i2v";
    if (isContinue) {
      await fillContinueSource();
      const pick = $("continue-source")?.value || "";
      if (pick) await setContinueMode(pick, { silent: true });
      if (!state.continueFrom) {
        noteGenerate(tf("toast.continueNoSource"));
        fillContinueSource();
        return false;
      }
    }
    if (isRef && !state.refImages.length && !sceneAssetReferences?.payload().asset_bindings?.length && !window.hasPreparedSceneAudioReference?.()) {
      noteGenerate(tf("toast.refNeedImage"));
      return false;
    }
    if (isFace && !state.faceImages.length && !sceneAssetReferences?.payload().asset_bindings?.length) {
      noteGenerate(tf("toast.faceNeedPortrait"));
      return false;
    }
    if (isV2v && window.h3MotionSource?.() === "sketch") return submitSketch(prompt);
    if (isV2v && !state.v2vVideos.length) {
      noteGenerate(tf("toast.v2vNeedMedia"));
      return false;
    }
    const isSwap = isV2v && state.v2vKind === "swap";
    const assignedBindings = isV2v ? assignedSwapBindings() : [];
    const multiBindings = assignedBindings.length ? assignedBindings : (isV2v ? currentSwapBindings() : []);
    const multiSwap = multiBindings.length >= 2;
    const singleAssigned = assignedBindings.length === 1 ? assignedBindings[0] : null;
    if (isSwap && !prompt && (state.v2vImages.length || multiSwap)) {
      prompt = multiSwap
        ? multiCharacterSwapPrompt(multiBindings)
        : `<Video 1> is the source video to edit. Replace the main person in <Video 1> with the character in <Picture 1>. <Picture 1> supplies that character's face, hair, clothing and body only. Follow the source pose, gaze, expression and movement. Do not copy <Picture 1>'s background, room or camera. ${state.v2vBackground.length ? "Keep the source camera and other people, and replace the background with the uploaded background image." : "Preserve the source scene, camera and other people."} No added dialogue, captions or cuts.`;
    }
    const faceSwapEnabled = isV2v && !isSwap && !!$("v2v-face-swap")?.checked;
    const isFaceSwap = faceSwapEnabled && (state.v2vImages.length > 0 || multiSwap);
    if (isV2v && !prompt && !isFaceSwap) {
      if (state.v2vBackground.length) {
        const picture = (multiSwap ? multiBindings.length : singleAssigned ? 1 : state.v2vImages.length) + 1;
        prompt = `Keep <Video 1>'s motion, camera path, framing and timing. Replace the background with the environment in <Picture ${picture}>.`;
      } else {
        noteGenerate(tf(faceSwapEnabled ? "toast.v2vFaceNeedImage" : "toast.writePrompt"));
        return false;
      }
    }
    let swapLora = null;
    if (isSwap) {
      if (!state.v2vImages.length && !multiSwap) {
        noteGenerate(tf("toast.v2vSwapNeedImage"));
        return false;
      }
      const swapId = $("v2v-swap-model")?.value === "character-swap-v15" ? "character-swap-v15" : "character-swap";
      swapLora = readyLora(swapId) || (swapId === "character-swap-v15" ? readyLora("file:h3_character_swap_v1.5.safetensors") : null);
      if (!swapLora) {
        try {
          swapLora = await ensureCatalogLora(swapId);
        } catch (e) {
          noteGenerate(String(e.message || e) || tf("toast.v2vSwapLora"));
          return false;
        }
      }
      if (!swapLora?.ready) {
        noteGenerate(tf("toast.v2vSwapLora"));
        return false;
      }
    }
    if (isI2v && !state.firstFrameName) {
      noteGenerate(tt("scene.firstFrame"));
      return false;
    }

    const btn = $("btn-generate");
    if (btn) btn.disabled = true;
    try {
      const speedSettingsApplied = await pendingSpeedSpectrumApply;
      await waitForDraftLora();
      if (!speedSettingsApplied) throw Error(window.h3Lang?.() !== "tr"
        ? "Acceleration settings could not be saved; retry before generating."
        : "Hızlandırma ayarı kaydedilemedi; üretmeden önce tekrar deneyin.");
      await h3AccelerationLatestSave;
      let faceLora = isFaceSwap ? readyLora("face-swap") : null;
      if (isFaceSwap && !faceLora) {
        try {
          faceLora = await ensureCatalogLora("face-swap");
        } catch (e) {
          noteGenerate(String(e.message || e) || tf("toast.v2vFaceLora"));
          return false;
        }
      }
      if (isFaceSwap && !faceLora?.ready) {
        noteGenerate(tf("toast.v2vFaceLora"));
        return false;
      }
      const selectedFaces = assignedBindings.length
        ? assignedBindings.map((item) => ({ id: item.target_id, label: item.target_label }))
        : (state.faceLocks || []);
      const selectedCharacters = assignedBindings.length
        ? assignedBindings.map((item) => ({ id: item.target_id, label: item.target_label }))
        : (state.characterLocks || []);
      const characterLockOn = isSwap && !!$("v2v-character-lock")?.checked;
      if (isFaceSwap && $("v2v-face-lock")?.checked && !selectedFaces.length) {
        noteGenerate(tt(state.v2vImages.length ? "v2v.assignNeed" : "v2v.faceLockPick"));
        return false;
      }
      if (characterLockOn && !selectedCharacters.length) {
        noteGenerate(tt(state.v2vImages.length ? "v2v.assignNeed" : "v2v.characterLockPick"));
        return false;
      }
      if ((isFaceSwap && $("v2v-face-lock")?.checked || characterLockOn) && state.v2vImages.length >= 2 && !assignedBindings.length && !multiSwap) {
        noteGenerate(tt("v2v.assignNeed"));
        return false;
      }
      if (multiSwap && multiBindings.some((item) => !item.ref_name)) {
        noteGenerate(tt(isSwap ? "v2v.characterSlotNeed" : "v2v.faceSlotNeed"));
        return false;
      }
      const faceLockOn = !!$("face-lock-chain")?.checked && state.faceImages.length > 0;
      const faceLockLabel = singleAssigned?.target_label || (selectedFaces.length === 1 ? selectedFaces[0].label : "");
      const characterLockLabel = singleAssigned?.target_label || (selectedCharacters.length === 1 ? selectedCharacters[0].label : "");
      const body = {
        prompt: isFaceSwap
          ? [motionFaceSwapPrompt(multiSwap, multiBindings), !multiSwap && faceLockLabel ? `Face lock: change only the ${faceLockLabel}. Leave every other face unchanged.` : "", prompt].filter(Boolean).join("\n\n")
          : [withStyleLock(prompt), characterLockOn && !multiSwap && characterLockLabel ? `Character lock: change only the ${characterLockLabel}. Leave every other person and object unchanged.` : "", characterLockOn && multiSwap ? multiCharacterLockPrompt(multiBindings) : ""].filter(Boolean).join("\n\n"),
        ...window.getSceneAudioPayload?.(),
        ...sceneAssetReferences?.payload(),
        duration: state.duration,
        aspect: state.aspect || "16:9",
        quality: state.quality,
        seed: numOr("seed", -1),
        ...collectGenerateKnobs(),
        // The switch lives only on the New video and Continue panels.
        backdrop: mode === "t2v" || isContinue ? state.backdrop || null : null,
        mode: isContinue
          ? "continue"
          : isFace
            ? "face"
            : isV2v
              ? "v2v"
              : isRef
                ? "ref"
                : isI2v
                  ? "i2v"
                  : "t2v",
        continue_from_job_id: isContinue ? state.continueFrom : null,
        audio_continuity: isContinue && !!$("continue-audio-continuity")?.checked,
        ...(isV2v ? {} : window.getVideoWorkflowPayload?.()),
        purpose: state.projectPurpose || null,
        silent_audio: state.projectSilent || state.projectPurpose === "music_video",
      };
      if (isRef) {
        body.ref_images = state.refImages.map((x) => x.name);
        body.ref_image_size = state.refImageSize || "match";
      }
      if (isFace) {
        body.ref_images = state.faceImages.map((x) => x.name);
        body.ref_image_size = "max";
      }
      if (isV2v) {
        body.ref_videos = state.v2vVideos.map((x) => x.name);
        body.ref_images = multiSwap
          ? multiBindings.map((item) => item.ref_name)
          : singleAssigned
            ? [singleAssigned.ref_name]
            : state.v2vImages.map((x) => x.name);
        if (multiSwap) body.swap_bindings = multiBindings;
        else if (singleAssigned) body.swap_bindings = [singleAssigned];
        if (state.v2vBackground[0]?.name) {
          if ((body.ref_images || []).length >= 9) {
            noteGenerate(tt("toast.v2vBackgroundLimit"));
            return false;
          }
          body.background_image = state.v2vBackground[0].name;
          const picture = (body.ref_images || []).length + 1;
          const lock = `Background lock: replace only the background with the environment shown in <Picture ${picture}>. Keep <Video 1>'s camera path, framing, shot cuts and timing. Match the new background to that camera movement. Do not copy people, faces or clothing from <Picture ${picture}>. Keep the people in front of the new background.`;
          if (!String(body.prompt || "").includes("Background lock:")) body.prompt = `${lock}\n\n${body.prompt || ""}`.trim();
        }
        body.ref_image_size = state.refImageSize || "match";
        body.include_video_audio = !!$("v2v-include-audio")?.checked;
        body.continuation_method = "standard";
        body.join_method = "continuum";
        body.segment_seconds = 5;
        // The Motion tab hides the project type picker.
        body.purpose = null;
        body.silent_audio = false;
      }
      if (isFaceSwap) {
        body.v2v_role = "face_swap";
        body.prompt_rewriter_enabled = false;
        if ($("v2v-face-lock")?.checked && faceLockLabel && !multiSwap) body.face_lock = faceLockLabel;
        addLoraToBody(body, faceLora);
        await attachMotionSwapSourceLock(body);
      }
      if (isV2v) {
        const draftFiles = [DRAFT_LORA_FILE, DRAFT_LORA_COMPANION_FILE];
        const names = String(body.lora_name || "").split("|").filter(Boolean);
        if (names.some((name) => draftFiles.includes(name)) || draftFiles.includes(body.lora_id) ||
            body.lora_id === DRAFT_LORA_ID || body.lora_id === DRAFT_LORA_COMPANION_ID) {
          const kept = names.filter((name) => !draftFiles.includes(name));
          body.lora_name = [DRAFT_LORA_COMPANION_FILE, ...kept].join("|");
          body.lora_strengths = { ...(body.lora_strengths || {}) };
          delete body.lora_strengths[DRAFT_LORA_FILE];
          body.lora_strengths[DRAFT_LORA_COMPANION_FILE] = 1.0;
          if (!body.lora_id || body.lora_id === DRAFT_LORA_ID || body.lora_id === DRAFT_LORA_COMPANION_ID) {
            body.lora_id = DRAFT_LORA_COMPANION_ID;
            body.lora_strength = 1.0;
          }
        }
      }
      if (isSwap) {
        body.v2v_role = "swap";
        // A/B adapters are alternatives, never a stack of V1 + V1.5.
        const versions = ["h3_character_swap_pro4500_1000.safetensors", "h3_character_swap_v1.5.safetensors"];
        body.lora_name = String(body.lora_name || "").split("|").filter(name => !versions.includes(name)).join("|");
        for (const name of versions) delete body.lora_strengths?.[name];
        if (versions.includes((state.loraCatalog || []).find(spec => spec.id === body.lora_id)?.file)) body.lora_id = "";
        addLoraToBody(body, swapLora);
        body.lora_strengths = {...body.lora_strengths, [swapLora.file]: 1.0};
        if (body.lora_id === swapLora.id) body.lora_strength = 1.0;
        if (characterLockOn && characterLockLabel && !multiSwap) {
          body.face_lock = characterLockLabel;
          body.prompt_rewriter_enabled = false;
        }
        if (characterLockOn && multiSwap) body.prompt_rewriter_enabled = false;
        await attachMotionSwapSourceLock(body);
      }
      if (isI2v) {
        if (state.firstFrameName) body.first_frame_name = state.firstFrameName;
      }
      // Continue + yüz kilidi → portreleri de gönder (sunucu last frame ile birleştirir)
      if (isContinue && faceLockOn) {
        body.ref_images = state.faceImages.map((x) => x.name);
        body.ref_image_size = "max";
        body.ref_role = "face";
      }
      if (isContinue && state.continueImages.length && window.canSetContinueReferences?.() !== false) {
        body.ref_images = state.continueImages.map((x) => x.name);
        body.ref_image_size = "max";
        body.ref_role = "face";
      }
      const vramPatch = await window.h3VramGuard?.confirm({
        quality: normalizeQuality(body.quality),
        duration: Number(body.duration) || 5,
        motion: isV2v,
        continuum: isV2v ? body.join_method === "continuum" : body.continuation_method === "continuum",
        refImages: (body.ref_images || []).length,
        canSplit: mode === "t2v" && !isI2v && !body.scene_audio_file && window.isDirectorContinuumReady?.() === true,
      }, (q) => resolveSize(body.aspect, q), window.h3VramTotalGb);
      if (vramPatch === "cancel") {
        noteGenerate(tt("vram.cancelled"));
        return false;
      }
      if (vramPatch) Object.assign(body, vramPatch);
      // Motion Transfer always renders the whole reference video, part by part.
      const r = await fetch(isV2v ? "/api/motion-transfer/long" : "/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        const detail = errDetail(data);
        throw new Error(detail === tt("err.requestFailed") ? `${detail} (${r.status})` : detail);
      }
      state.pendingMotionLongId = data.motion_long_id || null;
      if (!isFaceSwap && data.prompt && (data.prompt_rewritten || !!$("prompt-rewriter-enabled")?.checked)) {
        $("prompt").value = data.prompt;
      }
      state.selectedJobId = data.id;
      state.playerCleared = false;
      state.pendingContinueChild = isContinue ? data.id : null;
      setProdLane(isV2v ? "motion" : "scene");
      const queuedLabel = data.motion_long_id || data.join_method === "continuum"
        ? tf("toast.v2vLongQueued", {
          sec: Number(data.seconds || 0).toFixed(1),
          n: String(data.join_method === "continuum" ? (data.continuum_prompts || []).length || 1 : data.count || 1),
        })
        : isContinue
        ? faceLockOn
          ? tt("toast.continueFaceQueued")
          : tt("toast.continueQueued")
        : isFace
          ? tt("toast.faceRefQueued")
          : isRef
            ? tt("toast.refQueued")
            : data.prompt_rewritten
              ? tt("toast.newVideoQueuedRewrite")
              : tt("toast.newVideoQueued");
      noteGenerate(queuedLabel);
      setDirectorOpen(false);
      await refreshJobs(true);
      return true;
    } catch (e) {
      noteGenerate(String(e.message || e));
      return false;
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function applySpeedProfile(kind) {
    prepareDraftLora(kind);
    document.querySelectorAll("#speed-chips [data-speed]").forEach(button => {
      const selected = button.dataset.speed === kind;
      button.classList.toggle("on", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
    const profile = {draft: {duration: 5, quality: "480", steps: 6, sampler: "lcm", scheduler: "simple"},
      quick: {duration: 5, quality: "736", steps: 12, sampler: "res_multistep", scheduler: "simple"},
      quality: {quality: "1088", steps: 18, sampler: "res_multistep", scheduler: "simple"}}[kind];
    if (!profile) return;
    if (profile.duration) setDuration(profile.duration);
    setQuality(profile.quality);
    const steps = $("steps");
    if (steps) steps.value = String(profile.steps);
    for (const key of ["sampler", "scheduler"]) {
      const select = $(key);
      const value = profile[key];
      if (!select || !value) continue;
      if (![...select.options].some(opt => opt.value === value)) {
        const option = document.createElement("option");
        option.value = value; option.textContent = value; select.appendChild(option);
      }
      select.value = value;
    }
    // Every preset runs with all accelerators; only the missing ones are switched on.
    pendingSpeedSpectrumApply = fetch("/api/h3-acceleration")
      .then(async response => {
        const current = await response.json();
        if (!response.ok) throw Error(errDetail(current));
        const changes = {};
        if (!current.spectrum_enabled) changes.spectrum_enabled = true;
        if (!current.sparse_enabled) changes.sparse_enabled = true;
        if (Object.keys(changes).length) await saveH3AccelerationSettings(changes);
        return true;
      })
      .catch(error => { toast(String(error.message || error)); return false; });
    if (kind === "quick") tToast("toast.quickPreset");
    syncMotionSwapSourceLockUi();
  }

  function motionSourceLockActive() {
    try {
      if (state.studioWorkspace !== "motion" && state.produceMode !== "v2v") return false;
      if (state.v2vKind === "swap") return true;
      return !!$("v2v-face-swap")?.checked;
    } catch {
      return false;
    }
  }

  function setSamplingRecipe(steps, sampler, scheduler) {
    if ($("steps") && steps) $("steps").value = String(steps);
    for (const [key, value] of [["sampler", sampler], ["scheduler", scheduler]]) {
      const select = $(key);
      if (!select || !value) continue;
      if (![...select.options].some(opt => opt.value === value)) {
        const option = document.createElement("option");
        option.value = value; option.textContent = value; select.appendChild(option);
      }
      select.value = value;
    }
  }

  function syncMotionSwapSourceLockUi() {
    if (motionSourceLockActive()) {
      setSamplingRecipe(DRAFT_LORA_STEPS, "lcm", "simple");
      return;
    }
    const kind = document.querySelector?.("#speed-chips [data-speed].on")?.dataset.speed;
    const profile = {draft: {steps: 6, sampler: "lcm", scheduler: "simple"},
      quick: {steps: 12, sampler: "res_multistep", scheduler: "simple"},
      quality: {steps: 18, sampler: "res_multistep", scheduler: "simple"}}[kind];
    if (profile) setSamplingRecipe(profile.steps, profile.sampler, profile.scheduler);
  }

  $("btn-generate").onclick = () => submitGenerate();
  bindSketchReview();
  document.addEventListener("h3-motion-source", syncGenerateLabel);
  document.addEventListener("h3-workspace", () => { syncGenerateLabel(); syncMotionSwapSourceLockUi(); });
  document.addEventListener("h3-lang", () => { syncGenerateLabel(); renderSketchReview(); });
  syncGenerateLabel();
  $("btn-fast-preset")?.addEventListener("click", () => applySpeedProfile("draft"));
  $("btn-speed-quick")?.addEventListener("click", () => applySpeedProfile("quick"));
  $("btn-speed-quality")?.addEventListener("click", () => applySpeedProfile("quality"));

  function currentLoraSpec() {
    const cine = $("cinema-lora-select");
    const cinemaOpen = cine && !$("view-cinema")?.classList.contains("hidden");
    const sel = $("lora-select");
    const id = cinemaOpen && cine.value
      ? cine.value
      : sel
        ? sel.value
        : state.loraId || "";
    return (state.loraCatalog || []).find((x) => x.id === id) || null;
  }

  function appliedLoraSpec() {
    if (!state.loraApplied || !state.loraId) return null;
    return (state.loraCatalog || []).find((x) => x.id === state.loraId) || null;
  }

  function keepLoraApplied() {
    const spec = appliedLoraSpec();
    if (!spec || !spec.file) return;
    updateLoraHint();
  }

  window.createLoraGuidanceEditor?.(() => state.loraCatalog || [], toast);
  function loraWeight(spec) {
    let weights = {};
    try { weights = JSON.parse(localStorage.getItem("h3-lora-weights") || "{}"); } catch {}
    const value = Number(state.cinema?.lora_weights?.[spec.file] ?? weights[spec.file] ?? spec.strength ?? 0.8);
    return Number.isFinite(value) ? value : 0.8;
  }

  function selectedLoraIds(selectId = "lora-select") {
    return [...($(selectId)?.selectedOptions || [])].map((opt) => opt.value).filter(Boolean).slice(0, 5);
  }

  function syncLoraSelection(ids, applyPreset = true) {
    const selected = new Set(ids.filter(Boolean).slice(0, 5));
    ["lora-select", "cinema-lora-select"].forEach((id) => {
      [...($(id)?.options || [])].forEach((opt) => { opt.selected = selected.has(opt.value); });
    });
    ["lora-check-list", "cinema-lora-check-list"].forEach((id) => {
      $(id)?.querySelectorAll('input[type="checkbox"]').forEach((box) => {
        box.checked = selected.has(box.value);
        box.disabled = !box.checked && selected.size >= 5;
      });
    });
    const presets = [...selected].map(id => (state.loraCatalog || []).find(item => item.id === id)).filter(item => item?.preset && item.file);
    if (applyPreset && presets.length === 1) {
      const recipe = presets[0];
      if (recipe.steps && !recipe.preserve_manual_steps) {
        if ($("steps")) $("steps").value = String(recipe.steps);
        if ($("cinema-steps")) $("cinema-steps").value = String(recipe.steps);
        ensureCinema().steps = recipe.steps;
      }
      for (const key of ["sampler", "scheduler"]) {
        const select = $(key);
        if (select && recipe[key]) {
          if (![...select.options].some(opt => opt.value === recipe[key])) {
            const option = document.createElement("option"); option.value = recipe[key]; option.textContent = recipe[key]; select.appendChild(option);
          }
          select.value = recipe[key];
        }
      }
    }
    state.loraId = [...selected][0] || "";
    state.loraApplied = selected.size > 0;
    if (state.cinemaLoaded && state.cinema) state.cinema.lora_selection = [...selected];
    updateLoraHint();
  }

  function motionCharacterName(index) {
    return tf("v2v.characterName", { n: String(index + 1) });
  }

  function motionCharacterByRef(refName) {
    const index = (state.v2vImages || []).findIndex((item) => item.name === refName);
    return index >= 0 ? motionCharacterName(index) : "";
  }

  function motionLockOn() {
    if (state.v2vKind === "swap") return !!$("v2v-character-lock")?.checked;
    return !!$("v2v-face-swap")?.checked && !!$("v2v-face-lock")?.checked;
  }

  function motionLockScan() {
    return state.v2vKind === "swap" ? (state.characterScan || []) : (state.faceScan || []);
  }

  function pruneSwapAssign() {
    const names = new Set((state.v2vImages || []).map((item) => item.name));
    const next = {};
    Object.entries(state.swapAssign || {}).forEach(([faceId, refName]) => {
      if (names.has(refName)) next[faceId] = refName;
    });
    state.swapAssign = next;
  }

  function assignedSwapBindings() {
    if (!motionLockOn()) return [];
    pruneSwapAssign();
    const out = [];
    motionLockScan().forEach((face) => {
      const refName = state.swapAssign?.[face.id];
      if (!refName || !face?.id || !face?.label) return;
      out.push({ target_id: face.id, target_label: face.label, ref_name: refName });
    });
    return out;
  }

  function syncLocksFromAssign() {
    const assignedIds = new Set(Object.keys(state.swapAssign || {}));
    if (!assignedIds.size) return;
    if (state.v2vKind === "swap") {
      state.characterLocks = (state.characterScan || []).filter((face) => assignedIds.has(face.id));
      state.characterLock = state.characterLocks.length === 1 ? state.characterLocks[0] : null;
    } else {
      state.faceLocks = (state.faceScan || []).filter((face) => assignedIds.has(face.id));
      state.faceLock = state.faceLocks.length === 1 ? state.faceLocks[0] : null;
    }
  }

  function assignFaceCharacter(face, refName) {
    state.swapAssign = state.swapAssign || {};
    if (refName) {
      Object.keys(state.swapAssign).forEach((faceId) => {
        if (state.swapAssign[faceId] === refName) delete state.swapAssign[faceId];
      });
      state.swapAssign[face.id] = refName;
    } else {
      delete state.swapAssign[face.id];
    }
    syncLocksFromAssign();
    refreshMotionCharacterMap();
  }

  function lockMapNote(kind) {
    const assigned = assignedSwapBindings();
    if (!assigned.length) return "";
    return assigned.map((item) => {
      const face = motionLockScan().find((row) => row.id === item.target_id);
      return `${motionCharacterByRef(item.ref_name)} → ${faceLockCaption(face || { label: item.target_label })}`;
    }).join(" · ");
  }

  function paintLockFaces(row, faces, note, kind) {
    if (!row) return;
    row.replaceChildren();
    pruneSwapAssign();
    const selected = new Set(((kind === "swap" ? state.characterLocks : state.faceLocks) || []).map((face) => face.id));
    faces.forEach((face) => {
      const card = document.createElement("div");
      card.className = "face-lock-card";
      const boundName = motionCharacterByRef(state.swapAssign?.[face.id] || "");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "face-lock-pick" + (boundName || selected.has(face.id) ? " on" : "");
      const image = document.createElement("img");
      image.alt = faceLockCaption(face);
      image.src = face.url || "";
      const caption = document.createElement("span");
      caption.textContent = faceLockCaption(face);
      button.append(image, caption);
      button.addEventListener("click", () => {
        if ((state.v2vImages || []).length === 1) {
          assignFaceCharacter(face, state.swapAssign?.[face.id] === state.v2vImages[0].name ? "" : state.v2vImages[0].name);
          return;
        }
        if ((state.v2vImages || []).length > 1) {
          card.querySelector(".face-lock-assign")?.focus();
          return;
        }
        const list = kind === "swap" ? (state.characterLocks || []) : (state.faceLocks || []);
        const next = toggleLockedFace(list, face, note);
        if (kind === "swap") {
          state.characterLocks = next;
          state.characterLock = next.length === 1 ? next[0] : null;
        } else {
          state.faceLocks = next;
          state.faceLock = next.length === 1 ? next[0] : null;
        }
        paintLockFaces(row, faces, note, kind);
        if (!next.length && note) note.textContent = tt(kind === "swap" ? "v2v.characterLockPick" : "v2v.faceLockPick");
        syncSwapImageUi();
      });
      const select = document.createElement("select");
      select.className = "face-lock-assign";
      select.dataset.faceId = face.id;
      select.setAttribute("aria-label", tf("v2v.assignFace", { face: faceLockCaption(face) }));
      const empty = document.createElement("option");
      empty.value = "";
      empty.textContent = tt("v2v.assignNone");
      select.appendChild(empty);
      (state.v2vImages || []).forEach((item, index) => {
        const option = document.createElement("option");
        option.value = item.name;
        option.textContent = motionCharacterName(index);
        if (state.swapAssign?.[face.id] === item.name) option.selected = true;
        select.appendChild(option);
      });
      select.disabled = !(state.v2vImages || []).length;
      select.addEventListener("change", () => assignFaceCharacter(face, select.value));
      const bound = document.createElement("strong");
      bound.className = "face-lock-bound";
      bound.textContent = boundName;
      card.append(button, select, bound);
      row.appendChild(card);
    });
    if (note) {
      const mapped = lockMapNote(kind);
      if (mapped) note.textContent = mapped;
    }
  }

  function refreshMotionCharacterMap() {
    pruneSwapAssign();
    syncLocksFromAssign();
    const faceRow = $("v2v-face-lock-faces");
    const characterRow = $("v2v-character-lock-faces");
    if (state.v2vKind !== "swap" && $("v2v-face-lock")?.checked && (state.faceScan || []).length) {
      paintLockFaces(faceRow, state.faceScan, $("v2v-face-lock-note"), "face");
    }
    if (state.v2vKind === "swap" && $("v2v-character-lock")?.checked && (state.characterScan || []).length) {
      paintLockFaces(characterRow, state.characterScan, $("v2v-character-lock-note"), "swap");
    }
    syncSwapImageUi();
  }

  function currentSwapBindings() {
    const swap = state.v2vKind === "swap";
    const lockOn = swap
      ? !!$("v2v-character-lock")?.checked
      : !!$("v2v-face-swap")?.checked && !!$("v2v-face-lock")?.checked;
    const faces = swap ? (state.characterLocks || []) : (state.faceLocks || []);
    if (!lockOn || faces.length < 2) return [];
    return faces.map((face) => ({
      target_id: face.id,
      target_label: face.label,
      ref_name: state.swapSlots?.[face.id]?.name || "",
    }));
  }

  function multiFaceSwapPrompt(bindings) {
    const lines = bindings.map((item, index) =>
      `<Picture ${index + 1}> supplies facial identity only for the ${item.target_label}.`
    );
    return "Edit <Video 1> on its original timeline. "
      + lines.join(" ")
      + " Change only the listed faces. Use each Picture for that person's facial identity only. "
      + "All composition, appearance outside the listed faces and motion come from <Video 1>. "
      + "Preserve every unlisted person's original face and hair. "
      + "Preserve each listed person's source hairstyle, hairline, clothing and body. "
      + "Preserve the complete source video from its first frame to its last, including source audio and synchronization. "
      + "Leave every other face unchanged.";
  }

  function multiCharacterSwapPrompt(bindings) {
    const lines = bindings.map((item, index) =>
      `Replace the ${item.target_label} in <Video 1> with the character in <Picture ${index + 1}>.`
    );
    return `<Video 1> is the source video to edit. ${lines.join(" ")} `
      + "Each Picture supplies that character's face, hair, clothing and body only. Follow the source pose, gaze, expression and movement. "
      + "Do not copy any Picture's background, room or camera. Preserve the source scene, camera and every unlisted person. No added dialogue, captions or cuts.";
  }

  function multiCharacterLockPrompt(bindings) {
    const lines = bindings.map((item, index) =>
      `Change only the ${item.target_label} using <Picture ${index + 1}>.`
    );
    return `Character lock: ${lines.join(" ")} Leave every other person and object unchanged.`;
  }

  function syncSwapImageUi() {
    const multi = currentSwapBindings().length >= 2 && !(state.v2vImages || []).length;
    $("v2v-shared-images")?.classList.toggle("hidden", multi);
    $("v2v-image-thumbs")?.classList.toggle("hidden", multi);
    const box = $("v2v-swap-slots");
    if (!box) return;
    box.classList.toggle("hidden", !multi);
    if (!multi) {
      box.replaceChildren();
      return;
    }
    const swap = state.v2vKind === "swap";
    const faces = swap ? (state.characterLocks || []) : (state.faceLocks || []);
    box.replaceChildren();
    faces.forEach((face, index) => {
      const slot = document.createElement("label");
      slot.className = "swap-slot";
      const image = document.createElement("img");
      image.alt = faceLockCaption(face);
      image.src = face.url || "";
      const copy = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = `${faceLockCaption(face)} · Picture ${index + 1}`;
      const hint = document.createElement("small");
      hint.className = "muted";
      hint.textContent = tt(swap ? "v2v.characterSlotHint" : "v2v.faceSlotHint");
      const input = document.createElement("input");
      input.type = "file";
      input.accept = "image/*";
      input.addEventListener("change", () => {
        void uploadSwapSlot(face.id, input.files);
        input.value = "";
      });
      const chosen = document.createElement("small");
      chosen.textContent = state.swapSlots?.[face.id]?.filename || tt("pick.none");
      copy.append(title, hint, input, chosen);
      slot.append(image, copy);
      box.appendChild(slot);
    });
  }

  async function uploadSwapSlot(faceId, fileList) {
    const file = Array.from(fileList || [])[0];
    if (!file) return;
    const filled = Object.values(state.swapSlots || {}).filter((item) => item?.name).length;
    if (state.v2vBackground.length && !state.swapSlots?.[faceId]?.name && filled >= 8) {
      tToast("toast.v2vBackgroundLimit");
      return;
    }
    const fd = new FormData();
    fd.append("file", file);
    toast(tf("toast.uploading", { name: file.name }));
    try {
      const r = await fetch("/api/refs/upload", { method: "POST", body: fd });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      state.swapSlots[faceId] = { name: data.name, filename: data.filename, url: data.url || "#" };
      syncSwapImageUi();
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  function toggleLockedFace(list, face, note) {
    const index = list.findIndex((item) => item.id === face.id);
    if (index >= 0) list.splice(index, 1);
    else if (list.length >= (state.v2vBackground.length ? 8 : 9)) {
      tToast(state.v2vBackground.length ? "toast.v2vBackgroundLimit" : "toast.imageMax", { n: "9" });
      return list;
    } else list.push(face);
    if (note && list.length) note.textContent = list.map((item) => faceLockCaption(item)).join(", ");
    return list;
  }

  function motionFaceSwapPrompt(multiSwap, bindings) {
    const base = multiSwap ? multiFaceSwapPrompt(bindings) : V2V_FACE_SWAP_PROMPT;
    if (!state.v2vBackground.length) return base;
    return base
      .replace(
        "Keep the framing, camera motion, lighting, people, animals, objects and scenery as they appear in each source frame. ",
        "Keep the framing, camera motion, lighting, people, animals and objects. Replace the scenery with the uploaded background image. "
      )
      .replace(
        "with the selected face as the sole edited region.",
        "with the selected face and the background as the edited regions."
      )
      .replace(
        "All composition, appearance outside the listed faces and motion come from <Video 1>. ",
        "All composition, appearance outside the listed faces and the background, and motion come from <Video 1>. "
      );
  }

  const V2V_FACE_SWAP_PROMPT = "Edit <Video 1> on its original timeline. Change only the selected person's facial identity to the face in <Picture 1>. "
    + "Use <Picture 1> for facial identity only. All composition, appearance outside the face and motion come from <Video 1>. "
    + "Use the person specified in the prompt, or select the main person once when no target is specified. Track that same source identity through cuts, changes in camera angle and reflections. "
    + "Preserve every other person's original face and hair, even in close-ups. When the target is absent or cannot be identified confidently, preserve the source shot. "
    + "Match the target's original head pose, expressions, mouth shapes and lip timing to the source dialogue. Preserve the original gestures and keep hands and objects in front of the face where they cover it in the source. "
    + "Match the original shots and cut times. Keep the framing, camera motion, lighting, people, animals, objects and scenery as they appear in each source frame. "
    + "Preserve the target's source hairstyle, hairline, clothing and body. Match the replacement face to the source frame's light and shadows. "
    + "Preserve the complete source video from its first frame to its last, including source audio and synchronization, with the selected face as the sole edited region.";

  function readyLora(id) {
    return (state.loraCatalog || []).find((spec) => spec.id === id && spec.file && spec.ready) || null;
  }

  async function attachMotionSwapSourceLock(body) {
    // Orta/Kalite drop the draft speed adapter, but Character Swap / Face Swap
    // still need Pika Ref2VA so the source shot stays put and only the person changes.
    let names = String(body.lora_name || "").split("|").filter(Boolean);
    if (names.includes(DRAFT_LORA_FILE)) {
      names = [...new Set(names.map((name) => name === DRAFT_LORA_FILE ? DRAFT_LORA_COMPANION_FILE : name))];
      body.lora_name = names.join("|");
      body.lora_strengths = { ...(body.lora_strengths || {}) };
      delete body.lora_strengths[DRAFT_LORA_FILE];
      body.lora_strengths[DRAFT_LORA_COMPANION_FILE] = 1.0;
      if (!body.lora_id || body.lora_id === DRAFT_LORA_ID) {
        body.lora_id = DRAFT_LORA_COMPANION_ID;
        body.lora_strength = 1.0;
      }
    }
    const hasSpeed = names.some((file) => {
      const spec = (state.loraCatalog || []).find((item) => item.file === file);
      return spec && (spec.category === "speed" || (spec.preset && spec.steps));
    });
    if (hasSpeed) return;
    let lock = readyLora(DRAFT_LORA_COMPANION_ID);
    if (!lock) {
      try {
        lock = await ensureCatalogLora(DRAFT_LORA_COMPANION_ID);
      } catch (error) {
        throw Error(String(error.message || error) || (window.h3Lang?.() !== "tr"
          ? "Pika H3 Flex Ref2VA is required to keep the source video during Character Swap."
          : "Karakter değişiminde kaynak videoyu korumak için Pika H3 Flex Ref2VA gerekli."));
      }
    }
    if (!lock?.ready) {
      throw Error(window.h3Lang?.() !== "tr"
        ? "Pika H3 Flex Ref2VA is required to keep the source video during Character Swap."
        : "Karakter değişiminde kaynak videoyu korumak için Pika H3 Flex Ref2VA gerekli.");
    }
    addLoraToBody(body, lock);
    body.lora_strengths = { ...(body.lora_strengths || {}), [lock.file]: 1.0 };
    body.steps = DRAFT_LORA_STEPS;
    body.sampler = lock.sampler || "lcm";
    body.scheduler = lock.scheduler || "simple";
  }

  function addLoraToBody(body, spec) {
    const names = String(body.lora_name || "").split("|").filter(Boolean);
    if (names.includes(spec.file)) return;
    const weight = loraWeight(spec);
    body.lora_name = [...names, spec.file].join("|");
    body.lora_strengths = { ...(body.lora_strengths || {}), [spec.file]: weight };
    if (!body.lora_id) {
      body.lora_id = spec.id;
      body.lora_strength = weight;
    }
  }

  function collectLoraPayload() {
    const selectId = !$("view-cinema")?.classList.contains("hidden") ? "cinema-lora-select" : "lora-select";
    const picked = selectedLoraIds(selectId)
      .map((id) => (state.loraCatalog || []).find((spec) => spec.id === id))
      .filter((spec) => spec && spec.file && spec.ready)
      .slice(0, 5);
    const spec = picked[0] || appliedLoraSpec();
    if (!spec || !spec.file) return { lora_id: "", lora_name: "", lora_strength: null };
    return {
      lora_id: spec.id,
      lora_name: picked.length ? picked.map((item) => item.file).join("|") : spec.file,
      lora_strength: loraWeight(spec),
      lora_strengths: Object.fromEntries((picked.length ? picked : [spec]).map(item => [item.file, loraWeight(item)])),
    };
  }

  window.H3MusicProduction = {
    styleHint: (style) => STYLE_HINT[style] || STYLE_HINT.realistic,
    async speedLora() {
      if (!state.loraCatalog.length) await loadLoras();
      let spec = readyLora(DRAFT_LORA_ID);
      if (!spec) spec = await ensureCatalogLora(DRAFT_LORA_ID);
      const companion = (state.loraCatalog || []).find((item) => item.id === DRAFT_LORA_COMPANION_ID);
      if (companion && !companion.ready) await downloadCatalogLora(companion, false);
      if (!spec?.ready) throw Error(document.documentElement.lang === "tr"
        ? "Taslak LoRA indirilemedi. Bağlantıyı kontrol edip tekrar deneyin."
        : "The Draft LoRA could not be downloaded. Check the connection and try again.");
      return { lora_id: spec.id, lora_name: spec.file, lora_strength: 1,
        lora_strengths: { [spec.file]: 1 }, steps: DRAFT_LORA_STEPS,
        sampler: spec.sampler || "lcm", scheduler: spec.scheduler || "simple" };
    },
  };

  function collectGenerateKnobs() {
    return {
      steps: numOr("steps", 20) || 20,
      sampler: $("sampler")?.value || "res_multistep",
      scheduler: $("scheduler")?.value || "simple",
      sage_attention: "disabled",
      prompt_rewriter_enabled: !!$("prompt-rewriter-enabled")?.checked,
      post_pass: state.postPass || "",
      fast_preview: !!$("fast-tae-preview")?.checked,
      ...collectLoraPayload(),
    };
  }

  function fillLoraSelect() {
    const sel = $("lora-select");
    if (!sel) return;
    const catalog = videoLoraCatalog();
    // Preserve selections when a formerly local file gains a catalog/download ID.
    const canonicalId = id => id?.startsWith("file:")
      ? catalog.find(spec => spec.file === id.slice(5))?.id || id : id;
    const prev = canonicalId(state.loraApplied && state.loraId ? state.loraId : sel.value || state.loraId || "");
    const previousIds = (state.cinemaLoaded && Array.isArray(state.cinema?.lora_selection) ? state.cinema.lora_selection : selectedLoraIds()).map(canonicalId);
    sel.innerHTML = "";
    if (!catalog.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = tt("ayar.loraNoneOpt");
      sel.appendChild(opt);
    } else {
      catalog.forEach((spec) => {
        const opt = document.createElement("option");
        opt.value = spec.id;
        const graphs = spec.graphs || [];
        const still = graphs.includes("still");
        const refOnly = graphs.includes("ref2va") && !graphs.includes("fl2va") && !still;
        const flOnly = graphs.length && !graphs.includes("ref2va") && !still;
        const miss = spec.file && !spec.ready ? tt("ayar.loraNeed") : "";
        const tag = still ? " · still" : refOnly ? " · Ref" : flOnly ? " · T2V" : "";
        opt.textContent = `${spec.label}${tag}${miss}`;
        sel.appendChild(opt);
      });
    }
    if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
    const cine = $("cinema-lora-select");
    if (cine) cine.innerHTML = sel.innerHTML;
    ["lora-check-list", "cinema-lora-check-list"].forEach((hostId) => {
      const checks = $(hostId);
      if (!checks) return;
      const selected = new Set(state.cinemaLoaded ? previousIds : previousIds.length ? previousIds : prev ? [prev] : []);
      const expanded = new Set([...checks.querySelectorAll("details[open][data-category]")].map(el => el.dataset.category));
      checks.innerHTML = LORA_CATEGORIES.map(category => {
        const items = catalog.filter(spec => spec.id && spec.file && spec.ready && loraCategory(spec) === category);
        if (!items.length) return "";
        return `<details class="lora-category" data-category="${htmlEsc(category)}" ${expanded.has(category) && !checks.querySelector(`details[data-category="${CSS.escape(category)}"][data-search-opened]`) ? "open" : ""}><summary>${htmlEsc(loraCategoryLabel(category))}</summary><div class="lora-category-items">` +
          items.map(spec => `<div class="lora-pick-row"><label><input type="checkbox" aria-label="${htmlEsc(spec.label)}" value="${htmlEsc(spec.id)}" ${selected.has(spec.id) ? "checked" : ""} /> ${htmlEsc(spec.label)}</label><input type="number" data-lora-weight="${htmlEsc(spec.file)}" aria-label="${htmlEsc(spec.label)} ${window.h3Lang?.() !== "tr" ? "weight" : "ağırlık"}" min="-6" max="6" step="0.05" value="${loraWeight(spec)}" style="width:75px" /></div>`).join("") + "</div></details>";
      }).join("");
      applyLoraSearch(hostId);
      const syncLoraChecks = () => {
        const boxes = [...checks.querySelectorAll('input[type="checkbox"]')];
        const speedBoxes = boxes.filter(box => box.checked && (state.loraCatalog || []).some(spec => spec.id === box.value && spec.preset));
        if (speedBoxes.length > 1) {
          const newest = speedBoxes.find(box => box === document.activeElement) || speedBoxes[speedBoxes.length - 1];
          speedBoxes.forEach(box => { if (box !== newest) box.checked = false; });
        }
        const ids = boxes.filter((box) => box.checked).map((box) => box.value);
        syncLoraSelection(ids);
      };
      checks.onchange = (event) => {
        const box = event.target;
        if (box.dataset.loraWeight) {
          const value = Number(box.value);
          if (!Number.isFinite(value) || value < -6 || value > 6) return;
          let weights = {};
          try { weights = JSON.parse(localStorage.getItem("h3-lora-weights") || "{}"); } catch {}
          weights[box.dataset.loraWeight] = value;
          localStorage.setItem("h3-lora-weights", JSON.stringify(weights));
          if(state.cinemaLoaded) { const c=ensureCinema(); c.lora_weights={...(c.lora_weights || {}),[box.dataset.loraWeight]:value}; }
          document.querySelectorAll('[data-lora-weight]').forEach(input => {
            if (input.dataset.loraWeight === box.dataset.loraWeight) input.value = value;
          });
          if (state.cinemaLoaded) void saveCinema(true);
          return;
        }
        if (box.matches('input[type="checkbox"]') && box.checked && checks.querySelectorAll('input:checked').length > 5) {
          box.checked = false;
        }
        syncLoraChecks();
        if (state.cinemaLoaded) void saveCinema(true);
      };
    });
    // Rendering a picker must not clear the film selection through the other,
    // still-empty picker. Synchronize once after both lists exist.
    syncLoraSelection(previousIds);
    keepLoraApplied();
    updateLoraHint();
    fillLoraShop();
  }

  function applyLoraSearch(hostId) {
    const checks = $(hostId);
    if (!checks) return;
    const query = (document.querySelector(`[data-lora-search="${hostId}"]`)?.value || "").trim().toLocaleLowerCase();
    let matches = 0;
    checks.querySelectorAll("details.lora-category").forEach((group) => {
      let visible = 0;
      group.querySelectorAll(".lora-pick-row").forEach((row) => {
        const file = row.querySelector("[data-lora-weight]")?.dataset.loraWeight || "";
        const hit = !query || `${row.textContent} ${file}`.toLocaleLowerCase().includes(query);
        row.hidden = !hit;
        if (hit) visible += 1;
      });
      group.hidden = !visible;
      matches += visible;
      if (query && visible && !group.open) {
        group.open = true;
        group.dataset.searchOpened = "1";
      } else if (!query && group.dataset.searchOpened) {
        group.open = false;
        delete group.dataset.searchOpened;
      }
    });
    let empty = checks.querySelector(".lora-search-empty");
    if (query && !matches && checks.querySelector("details.lora-category")) {
      if (!empty) {
        empty = document.createElement("p");
        empty.className = "muted lora-search-empty";
        checks.append(empty);
      }
      empty.textContent = tt("lora.searchEmpty");
    } else {
      empty?.remove();
    }
  }
  document.addEventListener("input", (e) => {
    const hostId = e.target.dataset?.loraSearch;
    if (hostId) applyLoraSearch(hostId);
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest?.("[data-lora-clear]")) return;
    syncLoraSelection([], false);
    if (state.cinemaLoaded) void saveCinema(true);
  });

  function loraSizeLabel(spec) {
    const n = Number(spec?.bytes || 0);
    if (n > 1024 * 1024 * 1024) return `${(n / (1024 * 1024 * 1024)).toFixed(1)} GB`;
    if (n > 1024 * 1024) return `${Math.round(n / (1024 * 1024))} MB`;
    return spec?.size_hint || "";
  }

  function fillLoraShop() {
    const box = $("lora-shop");
    if (!box) return;
    const catalog = visibleLoraCatalog().filter((spec) => spec && spec.file);
    const busyId = state.loraDownload?.busy ? state.loraDownload.id : "";
    const openCategories = new Set([...box.querySelectorAll("details[open][data-category]")].map(el => el.dataset.category));
    box.innerHTML = "";
    let categoryItems = null;
    let lastCategory = "";
    catalog.sort((a,b) => LORA_CATEGORIES.indexOf(loraCategory(a)) - LORA_CATEGORIES.indexOf(loraCategory(b)));
    catalog.forEach((spec) => {
      const category = loraCategory(spec);
      if (category !== lastCategory) {
        const group = document.createElement("details");
        group.className = "lora-category"; group.dataset.category = category; group.open = openCategories.has(category);
        const heading = document.createElement("summary");
        heading.textContent = loraCategoryLabel(category);
        categoryItems = document.createElement("div"); categoryItems.className = "lora-category-items";
        group.append(heading, categoryItems); box.appendChild(group);
        lastCategory = category;
      }
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "lora-shop-item";
      btn.dataset.id = spec.id;
      if (spec.ready) btn.classList.add("is-ready");
      if (busyId && busyId === spec.id) btn.classList.add("is-busy");
      const graphs = spec.graphs || [];
      const still = graphs.includes("still");
      const refOnly = graphs.includes("ref2va") && !graphs.includes("fl2va") && !still;
      const flOnly = graphs.length && !graphs.includes("ref2va") && !still;
      const size = loraSizeLabel(spec);
      const bits = [size, still ? "still" : refOnly ? "Ref" : flOnly ? "T2V" : ""].filter(Boolean);
      let status = spec.ready ? tt("ayar.loraReady") : (spec.downloadable ? tt("ayar.loraGet") : "");
      if (busyId && busyId === spec.id) status = tt("ayar.loraGetting");
      else if (!spec.ready && state.loraDownload?.error && state.loraDownload.id === spec.id) status = state.loraDownload.error;
      const name = document.createElement("span");
      name.className = "lora-shop-name";
      name.textContent = spec.label || spec.file;
      const meta = document.createElement("span");
      meta.className = "lora-shop-meta";
      meta.textContent = bits.join(" · ");
      const st = document.createElement("span");
      st.className = "lora-shop-status";
      st.textContent = status;
      btn.appendChild(name);
      btn.appendChild(st);
      btn.appendChild(meta);
      const card = document.createElement("div");
      card.className = "lora-library-card";
      card.appendChild(btn);
      const categorySelect = document.createElement("select");
      categorySelect.className = "lora-category-select";
      categorySelect.setAttribute("aria-label", tt("lora.category.change") + ": " + (spec.label || spec.file));
      LORA_CATEGORIES.forEach(key => {
        const option = document.createElement("option");
        option.value = key; option.textContent = loraCategoryLabel(key);
        categorySelect.appendChild(option);
      });
      categorySelect.value = category;
      categorySelect.onchange = () => {
        let saved = {};
        try { saved = JSON.parse(localStorage.getItem("h3-lora-categories") || "{}"); } catch {}
        saved[spec.file] = categorySelect.value;
        localStorage.setItem("h3-lora-categories", JSON.stringify(saved));
        fillLoraSelect();
      };
      card.appendChild(categorySelect);
      categoryItems.appendChild(card);
    });
  }

  function updateLoraHint() {
    const spec = appliedLoraSpec() || currentLoraSpec();
    const el = $("lora-hint");
    if (!el) return;
    if (!spec || !spec.file) {
      el.textContent = tt("ayar.loraHintEmpty");
      return;
    }
    const dur = state.duration || 5;
    const uiSteps = $("steps") ? $("steps").value : "";
    const rec = spec.steps ? tf("ayar.loraRec", { n: spec.steps }) : tt("ayar.loraRecYou");
    if (!state.loraApplied || spec.id !== state.loraId) {
      el.textContent = tf("ayar.loraHintPick", { label: spec.label, rec, dur, sec: tt("sec") });
      return;
    }
    const graphs = spec.graphs || [];
    const still = graphs.includes("still");
    const refOnly = graphs.includes("ref2va") && !graphs.includes("fl2va") && !still;
    const flOnly = graphs.length && !graphs.includes("ref2va") && !still;
    const extra = still
      ? tt("ayar.loraStillOnly")
      : refOnly
        ? tt("ayar.loraSkipT2v")
        : flOnly
          ? tt("ayar.loraSkipRef")
          : "";
    el.textContent = tf("ayar.loraHintOn", {
      label: spec.label,
      steps: uiSteps || "?",
      rec,
      extra,
      dur,
      sec: tt("sec"),
    });
  }

  function renderH3Engine(engine) {
    const host = $("h3-engine-control");
    if (!host) return;
    const active = engine.active === "singularity" ? "H3 Singularity"
      : engine.active === "minimax" ? "MiniMax H3" : tt("settings.engineCustom");
    host.innerHTML = `<h3>${tt("settings.engineTitle")}</h3><div class="h3-engine-switch" role="group" aria-label="${tt("settings.engineTitle")}">${[["minimax", "MiniMax H3"], ["singularity", "H3 Singularity"]].map(([id, label]) => `<button type="button" data-engine="${id}" aria-pressed="${engine.active === id}" ${id === "singularity" && !engine.singularity_ready ? "disabled" : ""}>${label}</button>`).join("")}</div><p class="muted">${tt("settings.engineActive")}: <strong>${active}</strong> · ${tt("settings.engineScope")}</p><p class="muted">${engine.singularity_ready ? tt("settings.engineReady") : tt("settings.engineMissing")}</p>`;
    host.onclick = async event => {
      const button = event.target.closest("button[data-engine]");
      if (!button || button.disabled) return;
      host.querySelectorAll("button").forEach(b => b.disabled = true);
      try {
        const response = await fetch("/api/h3-models/engine", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({engine:button.dataset.engine})});
        const data = await response.json();
        if (!response.ok) throw Error(errDetail(data));
        await loadH3Models();
      } catch(error) { toast(error.message); await loadH3Models(); }
    };
    void renderH3Acceleration(host);
  }

  async function renderH3Acceleration(host) {
    try {
      const response = await fetch("/api/h3-acceleration");
      if (!response.ok || !host.isConnected) return;
      const data = await response.json();
      let panel = document.getElementById("h3-acceleration-settings");
      if (!panel) {
        panel = document.createElement("div");
        panel.id = "h3-acceleration-settings";
        host.appendChild(panel);
      }
      panel.className = "h3-spectrum-control";
      let current = data;
      const labels = {light:tt("settings.accel.light"), balanced:tt("settings.accel.balanced"), strong:tt("settings.accel.strong"), custom:tt("settings.accel.custom")};
      const tips = {spectrum:tt("settings.accel.spectrum"), blend:tt("settings.accel.blend"), sparse:tt("settings.accel.sparse"), sage:tt("settings.accel.sage")};
      const paint = () => {
        const weight = Number(current.spectrum_blend_weight ?? 0.5);
        const presets = current.spectrum_presets || [{id:"light",blend_weight:0.25},{id:"balanced",blend_weight:0.5},{id:"strong",blend_weight:0.75}];
        panel.innerHTML = `<label class="h3-spectrum-row"><span class="h3-spectrum-name">Spectrum</span><span class="h3-spectrum-toggle"><input type="checkbox" role="switch" aria-label="Spectrum" id="h3-spectrum-enabled" data-acceleration="spectrum" ${current.spectrum_enabled ? "checked" : ""} ${current.spectrum_installed ? "" : "disabled"}><span class="h3-spectrum-track" aria-hidden="true"><span class="h3-spectrum-knob"></span></span><span class="h3-spectrum-state" aria-hidden="true"></span></span>${infoTipHtml(tips.spectrum)}</label><fieldset class="h3-spectrum-blend" ${current.spectrum_installed ? "" : "disabled"}><legend>${tt("settings.accel.blendTitle")}</legend>${infoTipHtml(tips.blend)}<div class="h3-spectrum-presets">${[...presets,{id:"custom"}].map(p => `<button type="button" data-spectrum-preset="${p.id}" aria-pressed="${(current.spectrum_preset || "balanced") === p.id}">${labels[p.id]}${p.blend_weight == null ? "" : `<span>${Number(p.blend_weight).toFixed(2)}</span>`}</button>`).join("")}</div><div class="h3-spectrum-value"><input type="range" min="0" max="1" step="0.01" value="${weight}" data-spectrum-range aria-label="${tt("settings.accel.blendTitle")}"><input type="number" min="0" max="1" step="0.01" value="${weight}" data-spectrum-weight aria-label="${tt("settings.accel.blendCustom")}"></div></fieldset><label class="h3-spectrum-row"><span class="h3-spectrum-name">Sol Attention</span><span class="h3-spectrum-toggle"><input type="checkbox" role="switch" aria-label="Sol Attention" id="h3-sparse-enabled" data-acceleration="sparse" ${current.sparse_enabled ? "checked" : ""}><span class="h3-spectrum-track" aria-hidden="true"><span class="h3-spectrum-knob"></span></span><span class="h3-spectrum-state" aria-hidden="true"></span></span>${infoTipHtml(tips.sparse)}</label><p class="muted">${tt("settings.accel.sparseHint")}</p><label class="h3-spectrum-row"><span class="h3-spectrum-name">Sage Attention</span><span class="h3-spectrum-toggle"><input type="checkbox" role="switch" aria-label="Sage Attention" id="h3-sage-enabled" data-acceleration="sage" ${current.sage_enabled && current.sage_available ? "checked" : ""} ${current.sage_available ? "" : "disabled"}><span class="h3-spectrum-track" aria-hidden="true"><span class="h3-spectrum-knob"></span></span><span class="h3-spectrum-state" aria-hidden="true"></span></span>${infoTipHtml(tips.sage)}</label><p class="muted">${current.sage_available ? tt("settings.accel.sageOn") : tt("settings.accel.sageOff")}</p>`;
      };
      const save = async changes => {
        panel.querySelectorAll("button, input").forEach(control => control.disabled = true);
        try {
          const result = await saveH3AccelerationSettings(changes);
          current = result;
        } catch (error) { toast(error.message); }
        finally { paint(); }
      };
      panel.onclick = event => {
        const button = event.target.closest("button[data-spectrum-preset]");
        if (button && !button.disabled) void save({spectrum_preset:button.dataset.spectrumPreset});
      };
      panel.oninput = event => {
        const target = event.target;
        if (target.matches("[data-spectrum-range]")) panel.querySelector("[data-spectrum-weight]").value = target.value;
        if (target.matches("[data-spectrum-weight]") && target.validity.valid) panel.querySelector("[data-spectrum-range]").value = target.value;
      };
      panel.onchange = async event => {
        const target = event.target;
        if (target.matches("[data-acceleration]")) return save({[`${target.dataset.acceleration}_enabled`]:target.checked});
        if (!target.matches("[data-spectrum-range], [data-spectrum-weight]")) return;
        const value = Number(target.value);
        if (!target.value.trim() || !target.validity.valid || !Number.isFinite(value) || value < 0 || value > 1) {
          toast(tt("settings.accel.range"));
          paint(); return;
        }
        await save({spectrum_preset:"custom", spectrum_blend_weight:value});
      };
      paint();
    } catch { /* optional acceleration controls must not block model settings */ }
  }

  let optionalModelTimer;
  async function loadOptionalH3Models() {
    const host = $("optional-h3-models");
    if (!host) return;
    clearTimeout(optionalModelTimer);
    try {
      const response = await fetch("/api/h3-models/optional");
      if (!response.ok) return;
      const data = await response.json();
      host.innerHTML = `<h4>${tt("settings.optionalTitle")}</h4>` + data.models.map(model =>
        `<div class="film-asset"><strong>${htmlEsc(model.label)}</strong><p>${model.ready ? tt("settings.optionalReady") : tt("settings.optionalMissing")}</p><a href="${htmlEsc(model.source)}" target="_blank" rel="noopener">${tt("settings.optionalPage")}</a><p>${model.ready ? tt("settings.optionalInstalled") : model.phase === "verifying" ? tt("settings.optionalChecking") : `${model.progress}%`}</p>${model.error ? `<p>${htmlEsc(model.error)}</p>` : ""}<button type="button" class="btn-secondary" data-optional-download="${htmlEsc(model.id)}" ${model.ready || model.busy ? "disabled" : ""}>${model.ready ? tt("settings.optionalInstalled") : model.busy ? tt("settings.optionalDownloading") : tt("settings.optionalDownload")}</button></div>`).join("");
      host.onclick = async event => {
        const download = event.target.dataset.optionalDownload;
        if (download) {
          event.target.disabled = true;
          try {
            const result = await fetch("/api/h3-models/optional/download", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:download})});
            if (!result.ok) throw Error(errDetail(await result.json()));
            await loadOptionalH3Models();
          } catch(error) { toast(error.message); event.target.disabled = false; }
        }
      };
      if (data.models.some(model => model.busy)) optionalModelTimer = setTimeout(async () => {
        await loadH3Models();
      }, 3000);
    } catch(error) { host.textContent = error.message; }
  }

  async function loadH3Models() {
    const status = $("h3-models-status");
    try {
      const data = await fetch("/api/h3-models").then((r) => r.json());
      if (!data || !data.ok) throw new Error(data?.detail || "fail");
      renderH3Engine(data.engine);
      const selected = data.selected || {};
      const defaults = data.defaults || {};
      const options = data.options || {};
      const slots = [
        ["h3-unet", "unet"],
        ["h3-unet-ref2va", "unet_ref2va"],
        ["h3-clip", "clip"],
        ["h3-vae", "vae"],
        ["h3-audio-vae", "audio_vae"],
        ["h3-video-decoder", "video_decoder"],
      ];
      slots.forEach(([elId, key]) => {
        const sel = $(elId);
        if (!sel) return;
        const files = options[key] || [];
        const cur = selected[key] || "";
        const def = defaults[key] || "";
        sel.innerHTML = "";
        const opt0 = document.createElement("option");
        opt0.value = "";
        opt0.textContent = def
          ? `${tt("settings.h3Default")} (${def})`
          : tt("settings.h3Default");
        sel.appendChild(opt0);
        files.forEach((name) => {
          const opt = document.createElement("option");
          opt.value = name;
          opt.textContent = name === "__auto_int8__" ? tt("settings.h3AutoInt8") : name === def ? `${name} ★` : name;
          if (key === "unet" && /w6a8/i.test(name)) opt.textContent += ` · ${tt("settings.h3W6a8")}`;
          sel.appendChild(opt);
        });
        if (cur && [...sel.options].some((o) => o.value === cur)) sel.value = cur;
        else sel.value = "";
      });
      if (status) status.textContent = "";
      await loadOptionalH3Models();
    } catch (e) {
      if (status) status.textContent = String(e.message || e);
    }
  }

  async function saveH3Models(reset) {
    const status = $("h3-models-status");
    try {
      const body = reset
        ? { reset: true }
        : {
            unet: $("h3-unet")?.value || "",
            unet_ref2va: $("h3-unet-ref2va")?.value || "",
            clip: $("h3-clip")?.value || "",
            vae: $("h3-vae")?.value || "",
            audio_vae: $("h3-audio-vae")?.value || "",
            video_decoder: $("h3-video-decoder")?.value || "",
          };
      const r = await fetch("/api/h3-models", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data) || tt("settings.h3Fail"));
      await loadH3Models();
      localStorage.removeItem("h3.hardwarePendingModel");
      window.dispatchEvent(new Event("h3-model-selection-changed"));
      toast(reset ? tt("settings.h3ResetOk") : tt("settings.h3Saved"));
      if (status) status.textContent = reset ? tt("settings.h3ResetOk") : tt("settings.h3Saved");
    } catch (e) {
      toast(String(e.message || e));
      if (status) status.textContent = String(e.message || e);
    }
  }

  window.addEventListener("h3-model-files-changed", async () => {
    await loadLoras(false);
    syncLoraSelection(selectedLoraIds().filter(id => state.loraCatalog.some(s => s.id === id && s.ready)));
    await loadH3Models();
  });

  async function loadLoras(retry = true) {
    const checks = $("lora-check-list");
    try {
      const response = await fetch("/api/loras", { cache: "no-store" });
      if (!response.ok) throw new Error(tf("ui.loraFetchFailed", { status: response.status }));
      const data = await response.json();
      if (!Array.isArray(data.loras)) throw new Error(tt("ui.loraInvalid"));
      state.loraCatalog = data.loras || [];
      state.loraDownload = data.download || {};
      fillLoraSelect();
    } catch (e) {
      if (checks) {
        checks.innerHTML = `<span class="muted">${htmlEsc(String(e.message || e))}</span>`;
      }
      // A Studio restart / cold Comfy start can race the first request. Retry
      // once so the picker does not remain blank without feedback.
      if (retry) setTimeout(() => void loadLoras(false), 1200);
    }
  }

  function loraDownloadMessage(message) {
    const text = String(message || "");
    if (/lora\.civitaiKey|civitai|401|403|unauthorized|access denied/i.test(text)) return tt("lora.civitaiRequired");
    return text;
  }

  async function requestLoraDownload(spec) {
    const r = await fetch("/api/loras/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: spec.id }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(loraDownloadMessage(errDetail(data)));
    return data;
  }

  function loraLabel(id, fallback) {
    return (state.loraCatalog || []).find((item) => item.id === id)?.label || fallback;
  }

  async function downloadCatalogLora(spec, selectAfterDownload = true) {
    if (!spec?.id || !spec.file) return spec;
    if (spec.ready) return spec;
    if (!spec.downloadable) {
      throw new Error(tt("err.loraNoUrl"));
    }
    toast(tf("toast.loraDownloadingLabel", { label: spec.label }));
    state.loraDownload = { busy: true, id: spec.id, error: null };
    fillLoraShop();
    try {
      for (let attempt = 0; attempt < 8; attempt++) {
        const data = await requestLoraDownload(spec);
        if (data.ready) {
          await loadLoras();
          return (state.loraCatalog || []).find((x) => x.id === spec.id) || { ...spec, ready: true };
        }
        // The server downloads one LoRA at a time. A busy reply for another file
        // means this download has not started yet.
        const waitingOnOther = Boolean(data.busy && data.id && data.id !== spec.id);
        for (let i = 0; i < 600; i++) {
          await new Promise((res) => setTimeout(res, 2000));
          const st = await fetch("/api/loras").then((x) => x.json());
          state.loraDownload = st.download || {};
          const now = (st.loras || []).find((x) => x.id === spec.id);
          if (now?.ready) {
            state.loraCatalog = st.loras || state.loraCatalog;
            fillLoraSelect();
            if (selectAfterDownload && $("lora-select")) $("lora-select").value = spec.id;
            if (selectAfterDownload && $("cinema-lora-select")) $("cinema-lora-select").value = spec.id;
            return now;
          }
          const activeId = st.download?.id || "";
          if (st.download?.error && activeId === spec.id) throw new Error(st.download.error);
          if (!st.download?.busy) break;
          fillLoraShop();
          if (i % 5 === 0) {
            const activeLabel = activeId && activeId !== spec.id ? loraLabel(activeId, spec.label) : spec.label;
            toast(tf("toast.loraDownloadingProgress", { label: activeLabel }));
          }
        }
        if (waitingOnOther || attempt < 7) continue;
      }
      throw new Error(tt("err.loraStillDownloadingPinokio"));
    } catch (e) {
      const message = loraDownloadMessage(e.message);
      state.loraDownload = { busy: false, id: spec.id, error: message };
      fillLoraShop();
      throw new Error(message);
    }
  }

  async function ensureCatalogLora(id) {
    if (!state.loraCatalog.length) await loadLoras();
    const spec = (state.loraCatalog || []).find((item) => item.id === id)
      || (state.loraCatalog || []).find((item) => item.file && id === `file:${item.file}`);
    if (!spec) return null;
    if (spec.ready) return spec;
    return downloadCatalogLora(spec, false);
  }

  async function ensureMotionModels() {
    const response = await fetch("/api/models/downloads");
    if (!response.ok) return;
    const downloads = await response.json();
    const missing = ["shared", "ref2va"].filter((id) =>
      (downloads.items || []).some((item) => item.id === id && !item.installed));
    if (!missing.length) return;
    const queued = await fetch("/api/models/downloads/install", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids: missing }),
    });
    if (!queued.ok) throw new Error(tt("settings.h3Fail"));
    window.dispatchEvent(new Event("h3-model-files-changed"));
  }

  function prefetchMotionLoras() {
    if (state.studioWorkspace !== "motion" && state.produceMode !== "v2v") return;
    void ensureMotionModels().catch((error) => toast(String(error.message || error)));
    const jobs = [];
    if (state.v2vKind === "swap") {
      const swapId = $("v2v-swap-model")?.value === "character-swap-v15" ? "character-swap-v15" : "character-swap";
      jobs.push(ensureCatalogLora(swapId));
      jobs.push(ensureCatalogLora(DRAFT_LORA_COMPANION_ID));
    } else if ($("v2v-face-swap")?.checked) {
      jobs.push(ensureCatalogLora("face-swap"));
      jobs.push(ensureCatalogLora(DRAFT_LORA_COMPANION_ID));
    }
    if (!jobs.length) return;
    void Promise.all(jobs).catch((error) => toast(String(error.message || error)));
  }

  async function applyLora() {
    if ($("cinema-lora-select") && $("lora-select") && !$("view-cinema")?.classList.contains("hidden")) {
      syncLoraSelection(selectedLoraIds("cinema-lora-select"));
    }
    const pickedIds = selectedLoraIds();
    const spec = currentLoraSpec();
    state.loraId = spec?.id || "";
    if (spec && isStillLoraSpec(spec)) {
      toast(tt("toast.loraStillOnly"));
      return;
    }
    if (!spec || !spec.file) {
      state.loraApplied = false;
      if ($("steps")) $("steps").value = "20";
      if ($("sampler")) $("sampler").value = "res_multistep";
      if ($("scheduler")) $("scheduler").value = "simple";
      state.loraStrength = 1;
      updateLoraHint();
      tToast("toast.loraOff");
      return;
    }
    if (!spec.ready) {
      toast(tf("toast.loraDownloadingLabel", { label: spec.label }));
      try {
        const got = await downloadCatalogLora(spec);
        if (!got?.ready) return;
      } catch (e) {
        toast(String(e.message || e));
        return;
      }
    }
    const ready = (state.loraCatalog || []).find((x) => x.id === spec.id) || spec;
    const samp = $("sampler");
    if (samp && ready.sampler && ![...samp.options].some((o) => o.value === ready.sampler)) {
      const opt = document.createElement("option");
      opt.value = ready.sampler;
      opt.textContent = ready.sampler;
      samp.appendChild(opt);
    }
    const stepsNow = $("steps") ? $("steps").value : "?";
    const rec = ready.steps ? tf("toast.loraRec", { steps: String(ready.steps) }) : "";
    toast(
      rec
        ? tf("toast.loraAppliedRec", { label: ready.label, steps: String(stepsNow), rec })
        : tf("toast.loraApplied", { label: ready.label, steps: String(stepsNow) })
    );
    state.loraApplied = true;
    state.loraId = ready.id;
    state.loraStrength = ready.strength;
    syncLoraSelection(pickedIds.length ? pickedIds : [ready.id]);
    updateLoraHint();
  }

  async function applyCinemaLora() {
    const btn = $("btn-cinema-lora-save");
    if (btn) btn.disabled = true;
    try {
      await applyLora();
      const c = ensureCinema();
      c.lora_selection = selectedLoraIds("cinema-lora-select");
      c.lora_weights = collectLoraPayload().lora_strengths || {};
      await saveCinema(false);
      $("cinema-lora-panel")?.close();
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function uploadLoraFile(file) {
    if (!file) return;
    if (!/\.safetensors$/i.test(file.name || "")) {
      tToast("toast.safetensorsOnly");
      return;
    }
    toast(tf("toast.loraUploading", { name: file.name }));
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await fetch("/api/loras/upload", { method: "POST", body: fd });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      state.loraCatalog = data.loras || state.loraCatalog;
      fillLoraSelect();
      const id = data.id || `file:${data.file}`;
      if ($("lora-select")) $("lora-select").value = id;
      state.loraId = id;
      updateLoraHint();
      tToast("toast.loraAdded");
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  async function importLoraFromUrl() {
    const url = ($("lora-url")?.value || "").trim();
    if (!url) {
      tToast("toast.loraUrlHint");
      return;
    }
    try {
      tToast("toast.loraDownloadingUrl");
      const r = await fetch("/api/loras/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      const want = data.id || (data.file ? `file:${data.file}` : "");
      if (data.ready) {
        await loadLoras();
        if (want && $("lora-select")) $("lora-select").value = want;
        tToast("toast.loraReadyApply");
        return;
      }
      let ready = false;
      for (let i = 0; i < 600; i++) {
        await new Promise((res) => setTimeout(res, 2000));
        const st = await fetch("/api/loras").then((x) => x.json());
        if (st.download?.error) throw new Error(st.download.error);
        const now = (st.loras || []).find((x) => x.id === want || x.file === data.file);
        if (now?.ready) {
          state.loraCatalog = st.loras || state.loraCatalog;
          fillLoraSelect();
          if ($("lora-select") && want) $("lora-select").value = want;
          ready = true;
          break;
        }
        if (i % 5 === 0) tToast("toast.loraDownloadingUrl");
      }
      if (!ready) tToast("toast.loraStillDownloading");
      else tToast("toast.loraReadyApply");
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  $("lora-select")?.addEventListener("change", () => {
    syncLoraSelection(selectedLoraIds());
  });
  $("btn-lora-refresh")?.addEventListener("click", () => void loadLoras());
  $("cinema-lora-select")?.addEventListener("change", () => {
    syncLoraSelection(selectedLoraIds("cinema-lora-select"));
  });
  $("steps")?.addEventListener("input", () => updateLoraHint());
  $("sampler")?.addEventListener("change", () => updateLoraHint());

  // AkiFactory koprusu uretim baslarken /api/production'i okur; secimler sunucuya da yazilsin.
  // saveProduction() kullanilmaz: o, ekrani yeniden doldurup continueFrom'u sifirlar.
  let productionSettingsTimer = null;
  function autosaveProductionSettings() {
    clearTimeout(productionSettingsTimer);
    productionSettingsTimer = setTimeout(() => {
      const snap = collectProductionState();
      snap.saved_at = Date.now() / 1000;
      persistProductionLocal(snap);
      fetch("/api/production", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(snap),
      }).catch(() => {});
    }, 800);
  }
  document.addEventListener("click", (e) => {
    if (e.target.closest?.("#dur-chips, #dur-chips-cont, #quality-chips, #quality-chips-cont, #aspect-chips")) {
      autosaveProductionSettings();
    }
  });
  ["steps", "seed", "sampler", "scheduler", "lora-select"].forEach((id) => {
    $(id)?.addEventListener("change", autosaveProductionSettings);
  });

  $("cinema-seamless")?.addEventListener("change", () => {
    const el = $("cinema-seamless");
    if (el) el.dataset.userSet = "1";
  });
  async function pickLoraFromShop(id) {
    if (!id) return;
    let spec = (state.loraCatalog || []).find((x) => x.id === id);
    if (!spec) return;
    if (isStillLoraSpec(spec)) {
      if (!spec.ready) {
        try {
          spec = await downloadCatalogLora(spec);
        } catch (e) {
          toast(String(e.message || e));
          return;
        }
      }
      toast(tt("toast.loraStillOnly"));
      return;
    }
    if ($("lora-select")) $("lora-select").value = id;
    if ($("cinema-lora-select")) $("cinema-lora-select").value = id;
    state.loraId = id;
    updateLoraHint();
    if (spec.ready) {
      toast(tf("toast.loraSelectedSettings", { label: spec.label }));
      return;
    }
    try {
      spec = await downloadCatalogLora(spec);
      toast(tf("toast.loraDownloadedSettings", { label: spec.label }));
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  $("btn-lora-apply")?.addEventListener("click", () => void applyLora());
  $("btn-cinema-lora-save")?.addEventListener("click", () => void applyCinemaLora());
  $("lora-shop")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".lora-shop-item");
    if (!btn || !$("lora-shop").contains(btn)) return;
    void pickLoraFromShop(btn.dataset.id || "");
  });
  $("btn-lora-url")?.addEventListener("click", () => void importLoraFromUrl());
  $("lora-file")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    const f = e.target.files && e.target.files[0];
    if (f) void uploadLoraFile(f);
    e.target.value = "";
  });

  function setDirectorTab(mode) {
    const m = mode === "bible" ? "bible" : mode === "plan" ? "plan" : "chat";
    state.directorTab = m;
    document.querySelectorAll("#director-mode-tabs .chip").forEach((b) => {
      b.classList.toggle("on", b.dataset.dirmode === m);
    });
    $("director-bible")?.classList.toggle("hidden", m !== "bible");
    $("director-plan")?.classList.toggle("hidden", m !== "plan");
    $("director-log")?.classList.toggle("hidden", m === "bible");
    $("director-input")?.classList.toggle("hidden", m === "bible");
    const musicBar = $("director-music");
    if (musicBar && musicBar.parentElement?.id !== "cinema-music-slot") {
      musicBar.classList.toggle("hidden", m !== "chat" || state.projectPurpose !== "music_video");
    }
    if (m === "plan") {
      setDirectorOpen(true);
      renderDirectorPlanBoard();
    }
  }
  document.querySelectorAll("#director-mode-tabs .chip").forEach((btn) => {
    btn.addEventListener("click", () => setDirectorTab(btn.dataset.dirmode));
  });
  $("btn-plan-save")?.addEventListener("click", () => void saveDirectorPlan(false));
  $("btn-plan-to-cinema")?.addEventListener("click", () => void saveDirectorPlan(true));
  $("btn-plan-rewrite")?.addEventListener("click", () => void rewriteDirectorShots());
  $("btn-rewrite-brief")?.addEventListener("click", () => void rewriteDirectorShots());
  $("director-plan-shots")?.addEventListener("click", (e) => {
    const del = e.target.closest(".dir-plan-shot-del");
    if (!del) return;
    e.preventDefault();
    const card = del.closest(".dir-plan-shot");
    if (!card) return;
    const idx = Number(card.dataset.idx);
    if (!Number.isFinite(idx)) return;
    deletePlanShot(idx);
  });
  $("btn-plan-queue")?.addEventListener("click", async () => {
    await saveDirectorPlan(false);
    setProdLane("director");
    void applyBrief(true);
  });
  $("btn-prompt-rewrite")?.addEventListener("click", async () => {
    const prompt = $("prompt")?.value?.trim();
    if (!prompt) {
      toast("Prompt yaz");
      return;
    }
    const btn = $("btn-prompt-rewrite");
    if (btn) btn.disabled = true;
    try {
      toast(tt("prompt.rewriting"));
      const r = await fetch("/api/prompt/rewrite", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt,
          prompt_rewriter_enabled: true,
          lora_names: (collectLoraPayload().lora_name || "").split("|").filter(Boolean),
          context: `mode=${state.produceMode || "t2v"}`,
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (data.prompt) $("prompt").value = data.prompt;
      if ((data.motion_conflicts || []).length) toast((tt("director.motionConflict") || "Hareket çelişkisi") + ": " + data.motion_conflicts.join(" "));
      else toast(data.rewritten ? tt("prompt.rewritten") : tt("prompt.unchanged"));
    } catch (e) {
      toast(String(e.message || e));
    } finally {
      if (btn) btn.disabled = false;
    }
  });
  $("btn-bible-generate")?.addEventListener("click", async () => {
    const chars = ($("bible-characters")?.value || "")
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean)
      .map((line) => {
        const parts = line.split("|").map((x) => x.trim());
        return {
          role: parts[0] || "character",
          name: parts[1] || "",
          card: parts.slice(2).join(" | ") || parts[0] || "",
        };
      });
    const locations = ($("bible-locations")?.value || "")
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean)
      .map((name, i) => ({ id: `loc${i + 1}`, name, card: name }));
    const bible = {
      mode: "director",
      genre: $("bible-genre")?.value || "short_film",
      visualStyle: $("bible-style")?.value || state.projectStyle || "realistic",
      totalSeconds: Number($("bible-total")?.value) || 30,
      clipSeconds: Number($("bible-clip")?.value) || 5,
      logline: $("bible-logline")?.value || "",
      tone: ($("bible-tone")?.value || "")
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean),
      forbidden: ($("bible-forbidden")?.value || "")
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean),
      characters: chars,
      locations,
    };
    try {
      tToast("toast.directorBriefGenerating");
      const r = await fetch("/api/director/bible/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: state.directorSessionId,
          bible,
          clip_duration: bible.clipSeconds,
          purpose: bible.genre,
          visual_style: bible.visualStyle,
          ui_lang: uiLang(),
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (data.session_id) state.directorSessionId = data.session_id;
      if (typeof syncDirectorBriefFromResponse === "function") {
        syncDirectorBriefFromResponse(data);
      } else if (data.brief) {
        state.directorBrief = data.brief;
      }
      state.directorReady = !!data.ready || !!(data.brief && data.brief.shots?.length);
      if (data.messages) renderDirectorMessages(data.messages);
      const n = state.directorBrief?.shots?.length || data.shot_count || 0;
      if (typeof setDirectorReadyUi === "function") setDirectorReadyUi(state.directorReady, n);
      setDirectorTab("plan");
      toast(
        state.directorReady
          ? tf("dir.briefToastReady", { n: String(n) })
          : (data.reply || tt("dir.briefReady")).slice(0, 120)
      );
    } catch (e) {
      toast(String(e.message || e));
    }
  });

  document.querySelectorAll("#mode-chips .chip").forEach((btn) => {
    btn.addEventListener("click", () => setProduceMode(btn.dataset.mode));
  });
  document.querySelectorAll("#new-video-input-chips .chip").forEach((btn) => {
    btn.addEventListener("click", () => setNewVideoInput(btn.dataset.newinput));
  });
  document
    .querySelectorAll("#dur-chips .chip, #dur-chips-cont .chip, #dur-chips-story .chip")
    .forEach((btn) => {
      btn.addEventListener("click", () => setDuration(btn.dataset.dur));
    });
  document.querySelectorAll("#quality-chips .chip, #quality-chips-cont .chip").forEach((btn) => {
    btn.addEventListener("click", () => setQuality(btn.dataset.q));
  });
  document.querySelectorAll(".fps-toggle").forEach((input) => {
    input.addEventListener("change", () => setPostPass(input.checked ? "vfi" : ""));
  });
  document.querySelectorAll(".backdrop-chips .chip").forEach((btn) => {
    btn.addEventListener("click", () => setBackdrop(btn.dataset.backdrop || ""));
  });
  $("cinema-character-voice-file")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    const f = e.target.files && e.target.files[0];
    if (f) void uploadCinemaVoiceClip(f);
    e.target.value = "";
  });
  $("cinema-character-voice-ready")?.addEventListener("change", async (e) => {
    const clipId = e.target.value;
    if (!clipId) return;
    try {
      const response = await fetch(`/api/voice/library/${encodeURIComponent(clipId)}/audio`);
      if (!response.ok) throw new Error("Saved voice is missing");
      const blob = await response.blob();
      const name = e.target.selectedOptions[0]?.textContent || clipId;
      await uploadCinemaVoiceClip(new File([blob], `${name}.wav`, { type: "audio/wav" }));
    } catch (err) {
      toast(String(err.message || err));
    }
  });
  document.querySelectorAll("#aspect-chips .chip").forEach((btn) => {
    btn.addEventListener("click", () => setAspect(btn.dataset.aspect));
  });
  document.querySelectorAll("#ref-size-chips .chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.refImageSize = btn.dataset.refsize || "match";
      document.querySelectorAll("#ref-size-chips .chip").forEach((b) => {
        b.classList.toggle("on", b.dataset.refsize === state.refImageSize);
      });
    });
  });
  $("ref-files")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    void uploadRefFiles(e.target.files, "ref");
    e.target.value = "";
  });
  $("continue-ref-files")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    void uploadRefFiles(e.target.files, "continue");
    e.target.value = "";
  });
  $("btn-image-studio-ref")?.addEventListener("click", () => void generateImageStudioReference());
  $("face-files")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    void uploadRefFiles(e.target.files, "face");
    e.target.value = "";
  });
  $("v2v-video-files")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    void uploadVideoFiles(e.target.files, state.v2vVideos, "v2v-video-thumbs", { minSec: 4, maxSec: 60, maxCount: 1 });
    e.target.value = "";
  });
  function setV2vKind(kind) {
    state.v2vKind = kind === "swap" ? "swap" : "motion";
    const swap = state.v2vKind === "swap";
    document.querySelectorAll("#v2v-kind [data-v2v-kind]").forEach((button) => {
      const selected = button.dataset.v2vKind === state.v2vKind;
      button.classList.toggle("on", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
    $("v2v-hint-motion")?.classList.toggle("hidden", swap);
    $("v2v-hint-swap")?.classList.toggle("hidden", !swap);
    $("v2v-face-swap-option")?.classList.toggle("hidden", swap);
    $("v2v-face-lock-box")?.classList.toggle("hidden", swap || !$("v2v-face-swap")?.checked);
    $("v2v-character-lock-box")?.classList.toggle("hidden", !swap);
    $("v2v-swap-model-field")?.classList.toggle("hidden", !swap);
    state.swapAssign = {};
    void scanFaceLock();
    void scanCharacterLock();
    syncSwapImageUi();
    prefetchMotionLoras();
    syncMotionSwapSourceLockUi();
    for (const [id, key] of [["v2v-motion-label", swap ? "v2v.swapVideo" : "v2v.motion"], ["v2v-look-label", swap ? "v2v.swapLook" : "v2v.look"]]) {
      const label = $(id);
      if (!label) continue;
      label.setAttribute("data-i18n", key);
      label.textContent = tt(key);
    }
  }
  let faceLockToken = 0;
  function faceLockCaption(face) {
    const key = `v2v.face.${face.code || ""}`;
    const text = tt(key);
    return text && text !== key ? text : (face.label || "");
  }
  async function scanFaceLock() {
    const token = ++faceLockToken;
    const box = $("v2v-face-lock-box");
    const faceOn = state.v2vKind !== "swap" && !!$("v2v-face-swap")?.checked;
    box?.classList.toggle("hidden", !faceOn);
    const note = $("v2v-face-lock-note");
    const row = $("v2v-face-lock-faces");
    if (!faceOn || !$("v2v-face-lock")?.checked) {
      state.faceLock = null;
      state.faceLocks = [];
      state.faceScan = [];
      state.swapAssign = {};
      row?.replaceChildren();
      if (note) note.textContent = tt("v2v.faceLockHint");
      syncSwapImageUi();
      return;
    }
    const video = state.v2vVideos[0]?.name;
    if (!video) {
      state.faceLock = null;
      state.faceLocks = [];
      state.faceScan = [];
      row?.replaceChildren();
      if (note) note.textContent = tt("v2v.faceLockNeedVideo");
      syncSwapImageUi();
      return;
    }
    if (note) note.textContent = tt("v2v.faceLockScanning");
    row?.replaceChildren();
    let data = {};
    try {
      const response = await fetch("/api/face-lock/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ video }),
      });
      data = await response.json().catch(() => ({}));
      if (token !== faceLockToken) return;
      if (response.status === 404) {
        state.faceLock = null;
        state.faceLocks = [];
        state.faceScan = [];
        if (note) note.textContent = tt("v2v.faceLockWait");
        syncSwapImageUi();
        return;
      }
      if (!response.ok) throw new Error(data.detail || response.statusText);
    } catch (error) {
      if (token !== faceLockToken) return;
      state.faceLock = null;
      state.faceLocks = [];
      state.faceScan = [];
      if (note) note.textContent = String(error.message || error);
      syncSwapImageUi();
      return;
    }
    const faces = Array.isArray(data.faces) ? data.faces : [];
    state.faceScan = faces;
    if (!faces.length) {
      state.faceLock = null;
      state.faceLocks = [];
      if (note) note.textContent = tt("v2v.faceLockNone");
      syncSwapImageUi();
      return;
    }
    const keptIds = new Set((state.faceLocks || []).map((face) => face.id));
    state.faceLocks = faces.filter((face) => keptIds.has(face.id));
    state.faceLock = state.faceLocks.length === 1 ? state.faceLocks[0] : null;
    if (note) note.textContent = state.faceLocks.length
      ? state.faceLocks.map((face) => faceLockCaption(face)).join(", ")
      : tt(state.v2vImages.length ? "v2v.assignNeed" : "v2v.faceLockPick");
    paintLockFaces(row, faces, note, "face");
    syncSwapImageUi();
  }
  let characterLockToken = 0;
  async function scanCharacterLock() {
    const token = ++characterLockToken;
    const box = $("v2v-character-lock-box");
    const swap = state.v2vKind === "swap";
    box?.classList.toggle("hidden", !swap);
    const note = $("v2v-character-lock-note");
    const row = $("v2v-character-lock-faces");
    if (!swap || !$("v2v-character-lock")?.checked) {
      state.characterLock = null;
      state.characterLocks = [];
      state.characterScan = [];
      state.swapAssign = {};
      row?.replaceChildren();
      if (note) note.textContent = tt("v2v.characterLockHint");
      syncSwapImageUi();
      return;
    }
    const video = state.v2vVideos[0]?.name;
    if (!video) {
      state.characterLock = null;
      state.characterLocks = [];
      state.characterScan = [];
      row?.replaceChildren();
      if (note) note.textContent = tt("v2v.characterLockNeedVideo");
      syncSwapImageUi();
      return;
    }
    if (note) note.textContent = tt("v2v.characterLockScanning");
    row?.replaceChildren();
    let data = {};
    try {
      const response = await fetch("/api/face-lock/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ video }),
      });
      data = await response.json().catch(() => ({}));
      if (token !== characterLockToken) return;
      if (response.status === 404) {
        state.characterLock = null;
        state.characterLocks = [];
        state.characterScan = [];
        if (note) note.textContent = tt("v2v.characterLockWait");
        syncSwapImageUi();
        return;
      }
      if (!response.ok) throw new Error(data.detail || response.statusText);
    } catch (error) {
      if (token !== characterLockToken) return;
      state.characterLock = null;
      state.characterLocks = [];
      state.characterScan = [];
      if (note) note.textContent = String(error.message || error);
      syncSwapImageUi();
      return;
    }
    const faces = Array.isArray(data.faces) ? data.faces : [];
    state.characterScan = faces;
    if (!faces.length) {
      state.characterLock = null;
      state.characterLocks = [];
      if (note) note.textContent = tt("v2v.characterLockNone");
      syncSwapImageUi();
      return;
    }
    const keptIds = new Set((state.characterLocks || []).map((face) => face.id));
    state.characterLocks = faces.filter((face) => keptIds.has(face.id));
    state.characterLock = state.characterLocks.length === 1 ? state.characterLocks[0] : null;
    if (note) note.textContent = state.characterLocks.length
      ? state.characterLocks.map((face) => faceLockCaption(face)).join(", ")
      : tt(state.v2vImages.length ? "v2v.assignNeed" : "v2v.characterLockPick");
    paintLockFaces(row, faces, note, "swap");
    syncSwapImageUi();
  }
  document.addEventListener("h3-lang", () => {
    refreshMotionCharacterMap();
    renderNamedThumbs(state.v2vBackground, "v2v-background-thumbs", () => tt("v2v.backgroundName"));
  });
  $("v2v-face-swap")?.addEventListener("change", () => { void scanFaceLock(); syncSwapImageUi(); prefetchMotionLoras(); syncMotionSwapSourceLockUi(); });
  $("v2v-face-lock")?.addEventListener("change", () => { void scanFaceLock(); syncSwapImageUi(); });
  $("v2v-character-lock")?.addEventListener("change", () => { void scanCharacterLock(); syncSwapImageUi(); });
  document.querySelectorAll("#v2v-kind [data-v2v-kind]").forEach((button) => {
    button.addEventListener("click", () => setV2vKind(button.dataset.v2vKind));
  });
  $("v2v-swap-model")?.addEventListener("change", () => setV2vKind("swap"));
  document.querySelectorAll(".file-pick.v2v-drop").forEach((zone) => {
    for (const name of ["dragenter", "dragover"]) zone.addEventListener(name, () => zone.classList.add("is-dragover"));
    for (const name of ["dragleave", "drop"]) zone.addEventListener(name, () => zone.classList.remove("is-dragover"));
  });
  $("v2v-image-files")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    void uploadImageToList(
      e.target.files,
      state.v2vImages,
      "v2v-image-thumbs",
      state.v2vBackground.length ? 8 : 9,
      (i) => motionCharacterName(i)
    ).then(() => refreshMotionCharacterMap());
    e.target.value = "";
  });
  $("v2v-background-file")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    const placed = Math.max(
      state.v2vImages.length,
      Object.values(state.swapSlots || {}).filter((item) => item?.name).length
    );
    if (placed >= 9) {
      tToast("toast.v2vBackgroundLimit");
      e.target.value = "";
      return;
    }
    if (state.v2vBackground.length) {
      state.v2vBackground.splice(0, state.v2vBackground.length);
      renderNamedThumbs(state.v2vBackground, "v2v-background-thumbs", () => tt("v2v.backgroundName"));
    }
    void uploadImageToList(
      e.target.files,
      state.v2vBackground,
      "v2v-background-thumbs",
      1,
      () => tt("v2v.backgroundName")
    );
    e.target.value = "";
  });
  async function refreshPromptRewriterStatus() {
    const status = $("prompt-rewriter-status");
    if (!status) return;
    try {
      const data = await fetch("/api/prompt-rewriter/status").then((r) => r.json());
      status.textContent = data.available ? tt("prompt.optimizeReady") : tt("prompt.optimizeOffline");
      const toggle = $("prompt-rewriter-enabled");
      if (toggle) toggle.disabled = !data.available;
    } catch {
      status.textContent = tt("prompt.optimizeStatusFail");
    }
  }

  
  document.querySelectorAll(".cinema-asset-tabs").forEach((tabs) => {
    tabs.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-asset-tab]");
      if (!btn) return;
      setCinemaAssetTab(tabs.dataset.assetKind, btn.dataset.assetTab);
    });
  });
  
  document.querySelectorAll("#cinema-char-library, #cinema-loc-library, #cinema-creature-library, #cinema-vehicle-library").forEach((root) => {
    root.addEventListener("click", (e) => {
      const kind = root.id.includes("creature")
        ? "creature"
        : root.id.includes("vehicle")
          ? "vehicle"
          : root.id.includes("loc")
            ? "location"
            : "character";
      const open = e.target.closest(".cinema-lib-open");
      if (open) {
        e.preventDefault();
        openCinemaLibraryDetail(kind, open.dataset.id);
        return;
      }
      const pull = e.target.closest(".cinema-lib-pull");
      const save = e.target.closest(".cinema-lib-save");
      if (save) {
        e.preventDefault();
        const card = save.closest(".cinema-lib-card");
        if (!card) return;
        void saveCinemaAssetToLibrary(kind, card.dataset.id || "").catch((err) =>
          toast(String(err.message || err))
        );
        return;
      }
      if (pull) {
        e.preventDefault();
        const card = pull.closest(".cinema-lib-card");
        if (!card) return;
        void pullCinemaLibraryAsset(kind, card.dataset.id || "").catch((err) =>
          toast(String(err.message || err))
        );
        return;
      }
      const thumb = e.target.closest(".cinema-lib-thumb");
      if (thumb && thumb.dataset.full) {
        e.preventDefault();
        openCinemaStill(thumb.dataset.full, thumb.dataset.name || "still.png");
        return;
      }
      const del = e.target.closest(".cinema-lib-del");
      if (del) {
        e.preventDefault();
        const card = del.closest(".cinema-lib-card");
        if (!card) return;
        if (!confirm(tt("confirm.deleteCard") || "Sil?")) return;
        void fetch(
          "/api/cinema/library/" +
            encodeURIComponent(kind) +
            "/" +
            encodeURIComponent(card.dataset.id || ""),
          { method: "DELETE" }
        )
          .then(async (r) => {
            const data = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(data.detail || (window.h3Lang?.() !== "tr" ? "Could not delete" : "silinemedi"));
            toast(tt("cinema.libDeleted") || (window.h3Lang?.() !== "tr" ? "Deleted" : "Silindi"));
            await loadCinemaLibrary();
          })
          .catch((err) => toast(String(err.message || err)));
      }
    });
  });

  $("btn-cinema-create-char")?.addEventListener("click", () => void generateCinemaSheet("character"));
  $("btn-cinema-create-loc")?.addEventListener("click", () => void generateCinemaSheet("location"));
  $("btn-cinema-create-creature")?.addEventListener("click", () => void generateCinemaSheet("creature"));
  $("btn-cinema-create-vehicle")?.addEventListener("click", () => void generateCinemaSheet("vehicle"));
  $("btn-cinema-save-char-lib")?.addEventListener("click", () => void saveCinemaAssetToLibrary("character"));
  $("btn-cinema-save-loc-lib")?.addEventListener("click", () => void saveCinemaAssetToLibrary("location"));
  $("btn-cinema-save-creature-lib")?.addEventListener("click", () => void saveCinemaAssetToLibrary("creature"));
  $("btn-cinema-save-vehicle-lib")?.addEventListener("click", () => void saveCinemaAssetToLibrary("vehicle"));
  $("btn-cinema-add-creature")?.addEventListener("click", () => void addCinemaAsset("creature"));
  $("btn-cinema-add-vehicle")?.addEventListener("click", () => void addCinemaAsset("vehicle"));
  ["cinema-char-face-file", "cinema-loc-ref-file", "cinema-creature-ref-file", "cinema-vehicle-ref-file"].forEach((id) => {
    $(id)?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const kind = id.includes("loc")
        ? "location"
        : id.includes("creature")
          ? "creature"
          : id.includes("vehicle")
            ? "vehicle"
            : "character";
      const ui = cinemaSheetRefUi(kind);
      try {
        const fd = new FormData();
        fd.append("file", file);
        const r = await fetch("/api/refs/upload", { method: "POST", body: fd });
        const body = await r.json();
        if (!r.ok) throw new Error(body.detail || "upload failed");
        const name = body.name || body.filename || "";
        state.cinemaSheetRefs = state.cinemaSheetRefs || {
          character: null,
          location: null,
          creature: null,
          vehicle: null,
        };
        state.cinemaSheetRefs[ui.key] = {
          name,
          filename: name,
          url: body.url || ("/api/refs/" + encodeURIComponent(name)),
          file: name,
        };
        renderCinemaSheetRefPreview(kind);
      } catch (err) {
        toast(String(err.message || err));
      }
    });
  });
  $("btn-cinema-char-face-clear")?.addEventListener("click", () => clearCinemaSheetRef("character"));
  $("btn-cinema-loc-ref-clear")?.addEventListener("click", () => clearCinemaSheetRef("location"));
  $("btn-cinema-creature-ref-clear")?.addEventListener("click", () => clearCinemaSheetRef("creature"));
  $("btn-cinema-vehicle-ref-clear")?.addEventListener("click", () => clearCinemaSheetRef("vehicle"));

  $("btn-open-cinema")?.addEventListener("click", () => void openCinemaStudio());
  $("btn-open-cinema-landing")?.addEventListener("click", () => void openCinemaStudio());
  $("workspace-switch")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-ws]");
    if (!btn) return;
    e.preventDefault();
    setStudioWorkspace(btn.dataset.ws);
  });
  $("btn-cinema")?.addEventListener("click", () => {
    setStudioWorkspace("director");
    void openCinemaStudio();
  });
  $("btn-cinema-library-toggle")?.addEventListener("click", () => {
    setCinemaLibraryView(!state.cinemaLibraryView);
  });
  $("btn-cinema-close")?.addEventListener("click", () => closeCinemaStudio());
  $("btn-cinema-plan")?.addEventListener("click", () => void planCinemaWithDirector());
  $("btn-story-memory")?.addEventListener("click", () => void openStoryMemory());
  $("btn-cinema-ai-close")?.addEventListener("click", closeCinemaAiDirector);
  $("btn-cinema-ai-generate")?.addEventListener("click", () => void generateCinemaAiPlan());
  $("cinema-ai-total")?.addEventListener("input", syncCinemaAiCount);
  $("cinema-ai-modal")?.addEventListener("click", event => { if (event.target.id === "cinema-ai-modal") closeCinemaAiDirector(); });
  document.addEventListener("keydown", event => { if (event.key === "Escape" && !$("cinema-ai-modal")?.classList.contains("hidden")) closeCinemaAiDirector(); });
  document.addEventListener("change", (e) => {
    if (!e.target || e.target.id !== "cinema-seamless-toggle") return;
    setCinemaStudioMode(e.target.checked ? "seamless" : "assets");
    renderCinemaKnobs();
  });
  $('cinema-continuum-grouping')?.addEventListener('change', event => {
    ensureCinema().continuum_grouping = event.target.value === 'chapter' ? 'chapter' : 'cuts';
    renderCinemaShots();
    void saveCinema(true);
  });
  $("prompt-rewriter-enabled")?.addEventListener("change", () => {
    void saveProduction({ quiet: true });
  });
  (async () => {
    await refreshPromptRewriterStatus();
  })();
  $("btn-cinema-add-char")?.addEventListener("click", () => void addCinemaAsset("character"));
  $("btn-cinema-add-loc")?.addEventListener("click", () => void addCinemaAsset("location"));
  $("view-cinema")?.addEventListener("click", (e) => {
    const toggle = e.target.closest(".cinema-fold-toggle");
    if (!toggle) return;
    const key = toggle.dataset.fold;
    if (key !== "characters" && key !== "creatures" && key !== "vehicles" && key !== "locations") return;
    e.preventDefault();
    setCinemaFold(key, cinemaFoldState()[key] === false);
  });
  $("btn-cinema-add-scene")?.addEventListener("click", () => addCinemaShot("t2v"));
  $("btn-cinema-add-t2v")?.addEventListener("click", () => addEmptyCinemaChapter());
  $("btn-cinema-add-cont")?.addEventListener("click", () => addEmptyCinemaScene("continue"));
  $("btn-cinema-save")?.addEventListener("click", () => void saveCinema(false));
  $("btn-cinema-produce")?.addEventListener("click", () => void produceCinema({ all: true }));
  $("btn-cinema-redo-failed")?.addEventListener("click", () => void redoFailedCinemaShots());
  $("cinema-duration")?.addEventListener("change", () => {
    ensureCinema().duration = Number($("cinema-duration").value) || 5;
    void saveCinema(true);
  });
  $("cinema-title")?.addEventListener("change", () => {
    ensureCinema().title = $("cinema-title").value;
    void saveCinema(true);
  });
  $("cinema-steps")?.addEventListener("change", () => {
    ensureCinema().steps = Number($("cinema-steps").value) || 20;
    void saveCinema(true);
  });
  function toggleResDrop(dropId, toggleId) {
    const drop = $(dropId);
    if (!drop) return;
    const open = !drop.classList.contains("open");
    document.querySelectorAll(".res-drop.open").forEach((el) => {
      el.classList.remove("open");
      el.querySelector(".res-drop-toggle")?.setAttribute("aria-expanded", "false");
    });
    if (open) {
      drop.classList.add("open");
      $(toggleId)?.setAttribute("aria-expanded", "true");
    }
  }
  $("cinema-quality-toggle")?.addEventListener("click", (e) => {
    e.stopPropagation();
    toggleResDrop("cinema-quality-drop", "cinema-quality-toggle");
  });
  $("cinema-lora-toggle")?.addEventListener("click", (e) => {
    e.stopPropagation();
    const modal = $("cinema-lora-panel");
    if (!modal) return;
    document.body.appendChild(modal);
    modal.showModal();
    $("cinema-lora-toggle")?.setAttribute("aria-expanded", "true");
  });
  $("cinema-lora-close")?.addEventListener("click", () => $("cinema-lora-panel")?.close());
  $("cinema-lora-panel")?.addEventListener("close", () => {
    $("cinema-lora-toggle")?.setAttribute("aria-expanded", "false");
    $("cinema-lora-toggle")?.focus();
  });
  $("cinema-lora-panel")?.addEventListener("click", (e) => {
    if (e.target !== e.currentTarget) return;
    const r = e.currentTarget.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) e.currentTarget.close();
  });
  $("cinema-quality-chips")?.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-quality]");
    if (!btn) return;
    ensureCinema().quality = normalizeQuality(btn.dataset.quality);
    renderCinemaKnobs();
    $("cinema-quality-drop")?.classList.remove("open");
    $("cinema-quality-toggle")?.setAttribute("aria-expanded", "false");
    void saveCinema(true);
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest(".res-drop")) return;
    document.querySelectorAll(".res-drop.open").forEach((el) => {
      el.classList.remove("open");
      el.querySelector(".res-drop-toggle")?.setAttribute("aria-expanded", "false");
    });
  });
  $("cinema-audio-mode")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-audio]");
    if (!btn) return;
    cinemaAudio().mode = btn.dataset.audio === "silent" ? "silent" : "film";
    renderCinemaAudio();
    void saveCinema(true);
  });
  $("cinema-score-file")?.addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    e.target.value = "";
    void uploadCinemaScore(f);
  });
  $("btn-cinema-mux")?.addEventListener("click", () => void muxCinemaScore());
  $("btn-cinema-score-remove")?.addEventListener("click", () => {
    void deleteUploadedMusic(cinemaAudio().score_id, "cinema");
  });
  $("btn-cinema-concat")?.addEventListener("click", () => void concatCinemaFilm());
  $("btn-gallery-concat")?.addEventListener("click", () => onGalleryConcatClick());
  $("btn-gallery-merge-cancel")?.addEventListener("click", () => exitGalleryMergeMode());
  $("btn-merge-clips")?.addEventListener("click", () => void enterGalleryMergeMode({}));
  $("btn-cinema-film-new")?.addEventListener("click", () => {
    void cinemaFilmAction("new")
      .then(() => toast(tt("cinema.filmNew")))
      .catch((err) => toast(String(err.message || err)));
  });
  $("btn-cinema-film-delete")?.addEventListener("click", async () => {
    const id = ($("cinema-film-select")?.value || ensureCinema().film_id || "").trim();
    if (!id) return;
    if (!confirm(tt("ui.deleteFilm"))) return;
    try {
      const r = await fetch("/api/cinema/films", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "delete", id }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      state.cinema = { ...emptyCinema(), ...data };
      renderCinema();
      await fillCinemaFilms();
      toast("Film silindi");
    } catch (e) {
      toast(String(e.message || e));
    }
  });
  $("cinema-film-select")?.addEventListener("change", (e) => {
    const id = e.target.value;
    if (!id || id === ensureCinema().film_id) return;
    void cinemaFilmAction("switch", id)
      .then(() => toast(tt("cinema.filmSwitched")))
      .catch((err) => toast(String(err.message || err)));
  });
  $("btn-cinema-export")?.addEventListener("click", () => {
    window.location.href = "/api/cinema/export";
  });

  let cinemaJsonTargetChapter = "";

  function openCinemaJsonModal(chapterName) {
    const modal = $("cinema-json-modal");
    if (!modal) return;
    cinemaJsonTargetChapter = String(chapterName || "").trim() || cinemaActiveChapter();
    const title = $("cinema-json-dialog-title");
    if (title && cinemaJsonTargetChapter) {
      title.textContent = tt("cinema.jsonTitle") + " · " + cinemaJsonTargetChapter;
    }
    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
    $("cinema-json-text")?.focus();
  }

  function closeCinemaJsonModal() {
    const modal = $("cinema-json-modal");
    modal?.classList.add("hidden");
    modal?.setAttribute("aria-hidden", "true");
    cinemaJsonTargetChapter = "";
    const title = $("cinema-json-dialog-title");
    if (title) title.textContent = tt("cinema.jsonTitle");
  }

  async function applyCinemaJsonResult(data) {
    const cinemaData = data && data.cinema ? data.cinema : data;
    if (!cinemaData || typeof cinemaData !== "object") {
      throw new Error(tt("cinema.jsonBad"));
    }
    const base = emptyCinema();
    state.cinema = {
      ...base,
      ...cinemaData,
      setup: { ...base.setup, ...(cinemaData.setup || {}) },
      audio: { ...base.audio, ...(cinemaData.audio || {}) },
      characters: cinemaData.characters || [],
      locations: cinemaData.locations || [],
      creatures: cinemaData.creatures || [],
      vehicles: cinemaData.vehicles || [],
      shots: cinemaData.shots || [],
      chapters: cinemaData.chapters || [],
    };
    const importedN = Number(
      (data && data.counts && data.counts.imported) ||
        (cinemaData.shots || []).length ||
        0
    );
    const shots = state.cinema.shots || [];
    state.cinema.chapters = cinemaChapterList();
    const targetChapter =
      String((data && data.chapter) || cinemaJsonTargetChapter || "").trim() ||
      cinemaChapterList().slice(-1)[0];
    if (targetChapter) {
      cinemaChapterList().forEach((ch) => setCinemaChapterOpen(ch, ch === targetChapter));
    }
    renderCinema();
    await fillCinemaFilms();
    const c = data && data.counts ? data.counts : null;
    const extra = c
      ? ` · ${c.characters || 0} char / ${c.locations || 0} loc / ${c.creatures || 0} ${tt("cinema.creatures")} / ${c.vehicles || 0} ${tt("cinema.vehicles")} / ${c.takes || 0} take / ${c.sections || 0} shot`
      : "";
    const kept = data && data.stills_kept ? data.stills_kept : {};
    const keptN =
      Number(kept.characters || 0) +
      Number(kept.locations || 0) +
      Number(kept.creatures || 0) +
      Number(kept.vehicles || 0);
    const keptTxt = keptN ? ` · ${tf("cinema.jsonStillsKept", { n: String(keptN) })}` : "";
    const warn = Array.isArray(data.warnings) ? data.warnings.filter(Boolean) : [];
    const mergeTxt =
      data && data.mode === "merge" && importedN
        ? ` · ${tf("cinema.jsonMergedScenes", { n: String(importedN) })}`
        : "";
    const newAssets = data && data.new_assets ? data.new_assets : {};
    const newN =
      (newAssets.characters || []).length +
      (newAssets.locations || []).length +
      (newAssets.creatures || []).length +
      (newAssets.vehicles || []).length;
    const newTxt = newN
      ? ` · ${tf("cinema.jsonNewAssets", { n: String(newN) })}`
      : "";
    toast(tt("cinema.jsonImported") + extra + mergeTxt + keptTxt + newTxt + (warn.length ? " · " + warn[0] : ""));
    const isSeamless = !!(data.seamless || cinemaData.studio_mode === "seamless" || data.studio_mode === "seamless");
    if (isSeamless) setCinemaStudioMode("seamless");
    const hint = $("cinema-prod-hint");
    if (hint) {
      hint.textContent = isSeamless
        ? tt("cinema.jsonReadyProduceSeamless")
        : tt("cinema.jsonReadyProduce");
      hint.classList.remove("hidden");
    }
    $("btn-cinema-produce")?.classList.add("is-ready");
    if (targetChapter) {
      document
        .querySelector(`#cinema-shots .cinema-chapter[data-chapter="${CSS.escape(targetChapter)}"]`)
        ?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
    $("btn-cinema-produce")?.focus();
  }

  async function importCinemaJsonPayload(payload, chapterName) {
    const chapter = String(chapterName || cinemaJsonTargetChapter || "").trim() || cinemaActiveChapter();
    const r = await fetch("/api/cinema/import-json", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        payload: payload,
        mode: "merge",
        save_to_library: false,
        new_film: false,
        generate_sheets: false,
        keep_stills: true,
        redo_characters: false,
        chapter: chapter || null,
      }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(errDetail(data));
    await applyCinemaJsonResult(data);
    closeCinemaJsonModal();
  }
  window.applyCinemaJsonResult = applyCinemaJsonResult;
  window.importCinemaJsonPayload = importCinemaJsonPayload;

  $("btn-cinema-json")?.addEventListener("click", () => openCinemaJsonModal(cinemaActiveChapter()));
  $("btn-cinema-json-close")?.addEventListener("click", () => closeCinemaJsonModal());
  $("cinema-still-modal-close")?.addEventListener("click", closeCinemaStill);
  $("cinema-still-modal")?.addEventListener("click", (e) => {
    if (e.target === $("cinema-still-modal")) closeCinemaStill();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("cinema-still-modal")?.classList.contains("hidden")) {
      closeCinemaStill();
    }
  });
  $("btn-cinema-json-cancel")?.addEventListener("click", () => closeCinemaJsonModal());
  $("cinema-json-modal")?.addEventListener("click", (e) => {
    if (e.target === $("cinema-json-modal")) closeCinemaJsonModal();
  });
  $("cinema-json-file")?.addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!f) return;
    const reader = new FileReader();
    reader.onload = () => {
      const text = String(reader.result || "");
      if ($("cinema-json-text")) $("cinema-json-text").value = text;
    };
    reader.readAsText(f, "utf-8");
  });
  function downloadCinemaJsonTemplate(kind) {
    const qs = kind === "seamless" ? "?kind=seamless" : "";
    const file =
      kind === "seamless"
        ? "h3-cinema-seamless-v1-template.json"
        : "h3-cinema-v1-template.json";
    void fetch("/api/cinema/json-template" + qs)
      .then(async (r) => {
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(errDetail(data));
        const text = JSON.stringify(data, null, 2);
        if ($("cinema-json-text")) $("cinema-json-text").value = text;
        const blob = new Blob([text], { type: "application/json;charset=utf-8" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = file;
        a.click();
        URL.revokeObjectURL(a.href);
        toast(
          kind === "seamless"
            ? tt("cinema.jsonTemplateSeamlessDone")
            : tt("cinema.jsonTemplateDone")
        );
      })
      .catch((err) => toast(String(err.message || err)));
  }

  $("btn-cinema-json-template")?.addEventListener("click", () => {
    downloadCinemaJsonTemplate("");
  });
  $("btn-cinema-json-template-seamless")?.addEventListener("click", () => {
    downloadCinemaJsonTemplate("seamless");
  });
  $("btn-cinema-json-import")?.addEventListener("click", () => {
    void (async () => {
      const raw = ($("cinema-json-text")?.value || "").trim();
      if (!raw) {
        toast(tt("cinema.jsonNeed"));
        return;
      }
      let payload;
      try {
        payload = JSON.parse(raw);
      } catch (err) {
        toast(tt("cinema.jsonBad") + ": " + String(err.message || err));
        return;
      }
      try {
        await importCinemaJsonPayload(payload);
      } catch (err) {
        toast(String(err.message || err));
      }
    })();
  });

  $("cinema-import-file")?.addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!f) return;
    const name = String(f.name || "").toLowerCase();
    if (name.endsWith(".json")) {
      const reader = new FileReader();
      reader.onload = () => {
        void (async () => {
          try {
            const payload = JSON.parse(String(reader.result || ""));
            await importCinemaJsonPayload(payload);
          } catch (err) {
            toast(String(err.message || err));
          }
        })();
      };
      reader.readAsText(f, "utf-8");
      return;
    }
    const fd = new FormData();
    fd.append("file", f);
    void fetch("/api/cinema/import", { method: "POST", body: fd })
      .then(async (r) => {
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(errDetail(data));
        const base = emptyCinema();
        state.cinema = {
          ...base,
          ...data,
          setup: { ...base.setup, ...(data.setup || {}) },
          audio: { ...base.audio, ...(data.audio || {}) },
        };
        renderCinema();
        await fillCinemaFilms();
        toast(tt("cinema.filmImported"));
      })
      .catch((err) => toast(String(err.message || err)));
  });
  $("cinema-speed-chips")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-speed]");
    if (!btn) return;
    applyCinemaSpeed(btn.dataset.speed);
  });
  $("cinema-seed")?.addEventListener("change", () => {
    ensureCinema().seed = Number($("cinema-seed").value);
    void saveCinema(true);
  });
  $("cinema-seed-lock")?.addEventListener("change", () => {
    ensureCinema().seed_lock = !!$("cinema-seed-lock").checked;
    void saveCinema(true);
  });
  $("cinema-pills")?.addEventListener("click", (e) => {
    const help = e.target.closest(".film-pill-help");
    if (help) {
      e.stopPropagation();
      e.preventDefault();
      const open = help.classList.contains("open");
      $("cinema-pills")?.querySelectorAll(".film-pill-help.open").forEach((btn) => btn.classList.remove("open"));
      if (!open) help.classList.add("open");
      return;
    }
    const option = e.target.closest(".film-pill-option");
    const pill = e.target.closest(".film-pill");
    if (option && pill) {
      e.stopPropagation();
      const key = pill.dataset.setup;
      const id = option.dataset.id || "auto";
      if (key === "look") {
        applyCinemaLookPreset(id);
        pill.classList.remove("open");
        renderCinemaPills();
        renderCinemaAudio();
        toast(tt("cinema.presetApplied"));
        void saveCinema(true);
        return;
      }
      const setup = ensureCinema().setup;
      setup[key] = id;
      if (key === "purpose") {
        const allowed = CINEMA_LOOKS_BY_PURPOSE[id];
        if (Array.isArray(allowed) && setup.look !== "auto" && !allowed.includes(setup.look)) {
          setup.look = "auto";
        }
        state.projectPurpose = id === "auto" ? null : id;
        state.projectSilent = id === "music_video";
        if (id === "handmade") applyHandmadeDefaults();
        syncProjectChips();
      }
      pill.classList.remove("open");
      renderCinemaPills();
      void saveCinema(true);
      return;
    }
    if (pill) {
      e.stopPropagation();
      const open = pill.classList.contains("open");
      $("cinema-pills")
        .querySelectorAll(".film-pill")
        .forEach((el) => el.classList.remove("open"));
      if (!open) pill.classList.add("open");
    }
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest(".film-pill") || e.target.closest("#cinema-pills")) return;
    $("cinema-pills")
      ?.querySelectorAll(".film-pill.open")
      .forEach((el) => el.classList.remove("open"));
  });
  $("cinema-shots")?.addEventListener("click", (e) => {
    const summary = e.target.closest(".cinema-chapter-sum");
    if (!summary || e.target.closest("button, a, input")) return;
    // Persist synchronously before a queue refresh can replace the details element.
    e.preventDefault();
    const card = summary.closest(".cinema-chapter");
    card.open = !card.open;
    setCinemaChapterOpen(card.dataset.chapter, card.open);
    if (document.body.classList.contains("ws-director") && card.open) {
      const first = (ensureCinema().shots || []).find((shot) => cinemaChapterOf(shot) === card.dataset.chapter);
      if (first) selectDirectorShot(first.id);
    }
  }, true);
  $("cinema-shots")?.addEventListener("input", (e) => {
    if (!e.target.classList?.contains("director-shot-prompt")) return;
    const card = e.target.closest(".cinema-shot");
    const shot = card ? cinemaShotById(card.dataset.id) : null;
    if (!shot) return;
    shot.text = e.target.value;
    if (document.body.classList.contains("ws-director")) shot.source_text = e.target.value;
  });
  $("cinema-shots")?.addEventListener("change", (e) => {
    const card = e.target.closest(".cinema-shot");
    if (!card) return;
    const shot = cinemaShotById(card.dataset.id);
    if (!shot) return;
    if (e.target.dataset.field === "text") {
      shot.text = e.target.value;
      if (document.body.classList.contains("ws-director")) shot.source_text = e.target.value;
      void saveCinema(true);
      scheduleCinemaPreview();
    }
  });
  $("cinema-shots")?.addEventListener("click", (e) => {
    const chapterAdd = e.target.closest(".cinema-chapter-add-scene");
    if (chapterAdd) {
      e.preventDefault();
      const chapter = chapterAdd.closest(".cinema-chapter")?.dataset.chapter;
      openCinemaSceneModal(null, "t2v");
      cinemaSceneEditChapter = chapter || null;
      return;
    }
    const chapterProduce = e.target.closest(".cinema-chapter-produce");
    if (chapterProduce) {
      e.preventDefault();
      e.stopPropagation();
      const chapter = chapterProduce.closest(".cinema-chapter")?.dataset.chapter;
      if (chapter) {
        setCinemaChapterOpen(chapter, true);
        void produceCinema({ chapter });
      }
      return;
    }
    const chapterJson = e.target.closest(".cinema-chapter-json");
    if (chapterJson) {
      e.preventDefault();
      e.stopPropagation();
      const chapter = chapterJson.closest(".cinema-chapter")?.dataset.chapter;
      openCinemaJsonModal(chapter);
      return;
    }
    const chapterDel = e.target.closest(".cinema-chapter-del");
    if (chapterDel) {
      e.preventDefault();
      e.stopPropagation();
      const chapter = chapterDel.closest(".cinema-chapter")?.dataset.chapter;
      if (chapter) deleteCinemaChapter(chapter);
      return;
    }
    const frameBtn = e.target.closest(".cinema-shot-frame");
    if (frameBtn) {
      e.preventDefault();
      e.stopPropagation();
      const id = frameBtn.closest(".cinema-shot")?.dataset.id;
      if (id) void makeCinemaShotFrame(id, frameBtn);
      return;
    }
    const frameApprove = e.target.closest(".cinema-shot-frame-approve");
    if (frameApprove) {
      e.preventDefault();
      e.stopPropagation();
      const id = frameApprove.closest(".cinema-shot")?.dataset.id;
      if (id) {
        setCinemaShotFrame(id, frameApprove.dataset.frame || "");
        toast(tt("cinema.frameApprovedToast"));
      }
      return;
    }
    const frameClear = e.target.closest(".cinema-shot-frame-clear");
    if (frameClear) {
      e.preventDefault();
      e.stopPropagation();
      const id = frameClear.closest(".cinema-shot")?.dataset.id;
      if (id) setCinemaShotFrame(id, "");
      return;
    }
    const reproduce = e.target.closest(".cinema-shot-reproduce");
    if (reproduce) {
      e.preventDefault();
      e.stopPropagation();
      const id = reproduce.closest(".cinema-shot")?.dataset.id;
      if (id) void reproduceCinemaOne(id, reproduce);
      return;
    }
    const produce = e.target.closest(".cinema-shot-produce");
    if (produce) {
      e.preventDefault();
      e.stopPropagation();
      const id = produce.closest(".cinema-shot")?.dataset.id || produce.dataset.shotId;
      if (id) void produceCinemaOne(id, produce);
      return;
    }
    const del = e.target.closest(".cinema-shot-del");
    if (del) {
      e.preventDefault();
      e.stopPropagation();
      const card = del.closest(".cinema-shot");
      if (!card?.dataset.id) return;
      deleteCinemaShot(card.dataset.id);
      return;
    }
    const edit = e.target.closest(".cinema-shot-edit");
    if (edit) {
      e.preventDefault();
      e.stopPropagation();
      const card = edit.closest(".cinema-shot");
      if (!card?.dataset.id) return;
      openCinemaSceneModal(card.dataset.id);
      return;
    }
    const duplicate = e.target.closest(".cinema-shot-duplicate");
    if (duplicate) {
      e.preventDefault();
      e.stopPropagation();
      const card = duplicate.closest(".cinema-shot");
      if (card?.dataset.id) duplicateCinemaShot(card.dataset.id);
      return;
    }
    const toggle = e.target.closest(".cinema-shot-toggle");
    if (toggle) {
      e.preventDefault();
      e.stopPropagation();
      const card = toggle.closest(".cinema-shot");
      const shot = card ? cinemaShotById(card.dataset.id) : null;
      if (!shot) return;
      shot.enabled = shot.enabled === false;
      renderCinemaShots();
      renderCinema();
      void saveCinema(true);
      return;
    }
    const shotCard = e.target.closest(".cinema-shot");
    if (shotCard && !e.target.closest("button, textarea, input, select, a, summary, .director-continuum-heading, .continuum-toggle")) {
      selectDirectorShot(shotCard.dataset.id);
      return;
    }
    const modeBtn = e.target.closest(".cinema-shot [data-mode]");
    if (modeBtn) {
      e.preventDefault();
      e.stopPropagation();
      const card = modeBtn.closest(".cinema-shot");
      const shot = card ? cinemaShotById(card.dataset.id) : null;
      if (!shot) return;
      const next = modeBtn.dataset.mode === "continue" ? "continue" : "t2v";
      if (shot.mode === "continue" && next === "t2v") {
        const shots = ensureCinema().shots || [];
        const index = shots.findIndex((item) => item.id === shot.id);
        const affected = [];
        for (let i = index; i < shots.length; i++) {
          if (i > index && shots[i].mode !== "continue") break;
          affected.push(String(i + 1).padStart(2, "0") + " · " + directorCardTitle(shots[i]));
        }
        if (!window.confirm(tt("director.unlinkAsk") + "\n" + affected.join("\n"))) return;
      }
      shot.mode = next;
      shot.mode_locked = true;
      renderCinemaShots();
      void saveCinema(true);
    }
  });
  $("cinema-shots")?.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const card = e.target.closest(".cinema-shot");
    if (!card || e.target !== card || !card.dataset.id) return;
    e.preventDefault();
    selectDirectorShot(card.dataset.id);
  });
  function setDirectorSide(tab) {
    document.querySelectorAll("[data-director-side-tab]").forEach((btn) => {
      const on = btn.dataset.directorSideTab === tab;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    document.querySelectorAll("[data-director-side]").forEach((panel) => {
      const on = panel.dataset.directorSide === tab;
      panel.hidden = !on;
      if (panel.tagName === "DETAILS") panel.open = on;
    });
  }
  document.querySelectorAll("[data-director-side-tab]").forEach((btn) => {
    btn.addEventListener("click", () => setDirectorSide(btn.dataset.directorSideTab));
  });
  $("director-advanced-toggle")?.addEventListener("click", () => {
    const open = document.body.classList.toggle("director-advanced-open");
    $("director-advanced-toggle")?.setAttribute("aria-expanded", open ? "true" : "false");
  });
  $("director-fold-left")?.addEventListener("click", () => {
    document.body.classList.toggle("director-left-open");
    document.body.classList.remove("director-right-open");
  });
  $("director-fold-right")?.addEventListener("click", () => {
    document.body.classList.toggle("director-right-open");
    document.body.classList.remove("director-left-open");
  });
  $("btn-cinema-scene-close")?.addEventListener("click", closeCinemaSceneModal);
  $("btn-cinema-scene-cancel")?.addEventListener("click", closeCinemaSceneModal);
  $("btn-cinema-scene-save")?.addEventListener("click", () => saveCinemaSceneModal());
  $("cinema-scene-timeline-fold")?.addEventListener("toggle", () => {
    if ($("cinema-scene-timeline-fold")?.open) refreshCinemaTimelineEditor({ force: true });
  });
  $("btn-cinema-timeline-build")?.addEventListener("click", async () => {
    try {
      await validateCinemaTimeline(true);
      $("cinema-scene-timeline-fold").open = true;
      refreshCinemaTimelineEditor({ force: true });
      toast(tt("scene.editor.timelineBuilt") || "Second rows ready");
    } catch (e) {
      toast(String(e.message || e));
    }
  });
  $("btn-cinema-timeline-validate")?.addEventListener("click", async () => {
    try {
      syncBeatsFromTimelineGrid();
      await validateCinemaTimeline(false);
    } catch (e) {
      toast(String(e.message || e));
    }
  });
  $("btn-cinema-timeline-rewrite")?.addEventListener("click", async () => {
    try {
      syncBeatsFromTimelineGrid();
      const form = readCinemaSceneForm();
      const r = await fetch("/api/cinema/rewrite-beat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          beats: $("cinema-scene-beats")?.value || "",
          duration: cinemaSceneDurationSec(),
          second_index: cinemaTimelineSelected,
          action: form.action || "",
          camera: form.camera || "",
          context: [form.opening_frame, form.ending_frame].filter(Boolean).join(" | "),
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if ($("cinema-scene-beats")) $("cinema-scene-beats").value = data.beats || "";
      refreshCinemaTimelineEditor({ force: true });
      refreshCinemaScenePreview();
      toast(tt("scene.editor.timelineRewrote") || "Second rewritten");
    } catch (e) {
      toast(String(e.message || e));
    }
  });
  $("cinema-scene-beats")?.addEventListener("change", () => refreshCinemaTimelineEditor({ force: true }));
  $("cinema-scene-duration")?.addEventListener("change", () => {
    if ($("cinema-scene-timeline-fold")?.open) refreshCinemaTimelineEditor({ force: true });
  });
  $("cinema-scene-modal")?.addEventListener("click", (e) => {
    if (e.target === $("cinema-scene-modal")) closeCinemaSceneModal();
  });
  $("cinema-scene-modal")?.addEventListener("input", (e) => {
    if (e.target.closest("[data-scene-field]")) refreshCinemaScenePreview();
  });
  $("cinema-scene-modal")?.addEventListener("change", (e) => {
    if (e.target.id === "cinema-scene-backdrop") syncSceneBackdropFields();
    if (e.target.closest("[data-scene-field]")) refreshCinemaScenePreview();
  });
  const cinemaDelegate = (rootId, kind) => {
    $(rootId)?.addEventListener("change", (e) => {
      const card = e.target.closest(".cinema-card");
      if (!card) return;
      const id = card.dataset.id;
      if (e.target.classList.contains("cinema-img")) {
        void uploadCinemaImage(kind, id, e.target.files);
        e.target.value = "";
        return;
      }
      const field = e.target.dataset.field;
      if (!field) return;
      void patchCinemaAsset(kind, id, { [field]: e.target.type === "checkbox" ? e.target.checked : e.target.value }).then(() => {
        if (field === "name") renderCinema();
      });
    });
    $(rootId)?.addEventListener("change", async (e) => {
      const input = e.target.closest(".cinema-look-ref");
      const file = input?.files?.[0];
      const id = input?.closest(".cinema-card")?.dataset.id;
      if (!file || !id) return;
      input.disabled = true;
      try {
        await stageCinemaLookReference(kind, id, file);
      } catch (err) {
        toast(String(err.message || err));
      } finally {
        if (input.isConnected) { input.disabled = false; input.value = ""; }
      }
    });
    $(rootId)?.addEventListener("click", (e) => {
      const lookAction = e.target.closest(".cinema-look-generate, .cinema-look-clear");
      if (lookAction) {
        e.preventDefault();
        e.stopPropagation();
        const id = lookAction.closest(".cinema-card")?.dataset.id;
        if (!id) return;
        const key = cinemaLookReferenceKey(kind, id);
        if (state.cinemaLookRefs[key]?.busy) return;
        if (lookAction.classList.contains("cinema-look-generate")) {
          void produceCinemaLookSheet(kind, id, lookAction);
        } else {
          delete state.cinemaLookRefs[key];
          flushCinemaFields();
          renderCinemaAssetCards(kind, { force: true });
        }
        return;
      }
      const regen = e.target.closest(".cinema-asset-regen");
      if (regen) {
        e.preventDefault();
        e.stopPropagation();
        const id = regen.closest(".cinema-card")?.dataset.id;
        if (id) void regenerateCinemaAsset(kind, id, regen);
        return;
      }
      if (e.target.closest(".cinema-img-dl")) {
        e.stopPropagation();
        return;
      }
      const zoom = e.target.closest(".cinema-img-zoom");
      if (zoom) {
        e.preventDefault();
        e.stopPropagation();
        openCinemaStill(zoom.dataset.url || "", zoom.dataset.name || "");
        return;
      }
      const stillImg = e.target.closest(".cinema-asset img");
      if (stillImg) {
        e.preventDefault();
        e.stopPropagation();
        openCinemaStill(stillImg.dataset.full || stillImg.getAttribute("src") || "", stillImg.dataset.name || "");
        return;
      }
      const callEl = e.target.closest(".cinema-call");
      if (callEl) {
        e.preventDefault();
        e.stopPropagation();
        const call = callEl.dataset.call || callEl.textContent || "";
        if (call) void copyText(call, tf("cinema.copiedCall", { call }));
        return;
      }
      const imgDel = e.target.closest(".cinema-img-del");
      if (imgDel) {
        e.preventDefault();
        e.stopPropagation();
        const card = imgDel.closest(".cinema-card");
        if (!card) return;
        void removeCinemaImage(kind, card.dataset.id || "", imgDel.dataset.file || "").catch((error) => {
          toast(String(error.message || error));
        });
        return;
      }
      const del = e.target.closest(".cinema-del");
      if (del) {
        e.preventDefault();
        e.stopPropagation();
        const card = del.closest(".cinema-card");
        if (!card) return;
        void deleteCinemaAsset(kind, card.dataset.id || "");
        return;
      }
      if (kind !== "character" || e.target.closest("input, textarea, select, button, label")) return;
      const card = e.target.closest(".cinema-card");
      if (!card) return;
      const item = cinemaItem(kind, card.dataset.id || "");
      if (!item) return;
      e.preventDefault();
      e.stopPropagation();
      state.selectedCharacter = item;
      renderCinemaCharacterModal();
    });
  };
  cinemaDelegate("cinema-chars", "character");
  cinemaDelegate("cinema-creatures", "creature");
  cinemaDelegate("cinema-vehicles", "vehicle");
  cinemaDelegate("cinema-locs", "location");
  $("btn-cinema-character-close")?.addEventListener("click", closeCinemaCharacterModal);
  $("btn-cinema-character-cancel")?.addEventListener("click", closeCinemaCharacterModal);
  $("btn-cinema-character-save")?.addEventListener("click", () => void saveCinemaCharacterModal());
  $("cinema-character-modal")?.addEventListener("click", (e) => {
    if (e.target === $("cinema-character-modal")) closeCinemaCharacterModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("cinema-scene-modal")?.classList.contains("hidden")) {
      closeCinemaSceneModal();
      e.preventDefault();
    }
  });
  $("first-frame-file")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    const f = e.target.files && e.target.files[0];
    void uploadSingleFrame(f, "first");
    e.target.value = "";
  });
  document.querySelectorAll(".ios-segment [data-frame-source]").forEach((btn) => {
    btn.addEventListener("click", () => setFrameSource(btn.dataset.frame, btn.dataset.frameSource));
  });
  $("btn-first-frame-generate")?.addEventListener("click", () => void generateSingleFrame("first"));
  $("continue-source")?.addEventListener("change", () => {
    const id = $("continue-source").value;
    if (id) {
      state.continueSourceManual = true;
      void setContinueMode(id);
    }
  });
  $("cinema-image-provider")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-image-provider]");
    if (!btn) return;
    ensureCinema().image_provider = normalizeCinemaImageProvider(btn.dataset.imageProvider);
    renderCinemaKnobs();
    void saveCinema(true);
  });
  $("btn-player-close")?.addEventListener("click", () => clearPlayer());
  $("btn-reproduce")?.addEventListener("click", (event) => {
    void reproduceClip(state.selectedJobId, event.currentTarget);
  });
  $("btn-player-delete")?.addEventListener("click", () => {
    if (state.selectedJobId) void deleteGalleryItem(state.selectedJobId);
  });
  $("btn-player-next")?.addEventListener("click", () => void navigatePlayerVideo("next"));
  $("btn-player-prev")?.addEventListener("click", () => void navigatePlayerVideo("previous"));
  $("btn-player-fullscreen")?.addEventListener("click", () => { void togglePlayerFullscreen(); });
  $("player")?.addEventListener("dblclick", () => { void togglePlayerFullscreen(); });
  document.addEventListener("fullscreenchange", paintPlayerFullscreen);
  document.addEventListener("h3-lang", paintPlayerFullscreen);
  paintPlayerFullscreen();
  $("btn-open-prompt")?.addEventListener("click", () => openPromptView());
  $("btn-clip-prompt-close")?.addEventListener("click", () => closePromptView());
  $("view-clip-prompt")?.addEventListener("click", (e) => {
    if (e.target === $("view-clip-prompt")) closePromptView();
  });
  $("btn-copy-prompt")?.addEventListener("click", () => void copyText(state.clipPrompt));
  $("btn-use-prompt")?.addEventListener("click", () => {
    const t = (state.clipPrompt || "").trim();
    if (!t) {
      toast(tt("toast.noPrompt"));
      return;
    }
    const ta = $("prompt");
    if (ta) ta.value = t;
    closePromptView();
    tToast("toast.promptToScene");
  });
  $("btn-use-in-continue")?.addEventListener("click", async () => {
    const id = state.selectedJobId || $("continue-source")?.value || "";
    if (!id) {
      tToast("toast.pickFromGallery");
      return;
    }
    const job =
      findContinueJob(id) ||
      (state.galleryItems || []).find((x) => x.id === id) ||
      { id, status: "done", url: `/api/gallery/${id}/video` };
    await useClipAsContinue(job);
  });

  $("btn-batch-add")?.addEventListener("click", () => addPromptFromScene());
  $("prompt")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      addPromptFromScene();
    }
  });
  $("btn-batch-clear")?.addEventListener("click", () => {
    state.queueItems = [];
    renderQueue();
    tToast("toast.listCleared");
  });

  $("btn-batch")?.addEventListener("click", async () => {
    const lines = state.queueItems.map((x) => x.text.trim()).filter(Boolean);
    if (!lines.length) {
      tToast("toast.batchAddFirst");
      return;
    }
    state.queueItems.forEach((item, i) => {
      const ta = $("batch-list")?.querySelectorAll("textarea")[i];
      if (ta) item.text = ta.value;
    });
    const prompts = state.queueItems.map((x) => x.text.trim()).filter(Boolean);
    const tip = chainTipJob();
    const faceLockOn = !!$("face-lock-chain")?.checked && state.faceImages.length > 0;
    try {
      const payload = {
        prompts: prompts.map(withStyleLock),
        ...sceneAssetReferences?.payload(),
        duration: state.duration,
        aspect: state.aspect || "16:9",
        quality: state.quality,
        // Scene batch: intra-batch continue; do not append to global tip by default
        link_continue: true,
        append_to_chain: false,
        face_lock: true,
        seed: numOr("seed", -1),
        purpose: state.projectPurpose || null,
        silent_audio: state.projectSilent || state.projectPurpose === "music_video",
        music_id: state.projectPurpose === "music_video" ? state.musicId : null,
        ...collectGenerateKnobs(),
        backdrop: state.backdrop || null,
      };
      if (faceLockOn) {
        payload.ref_images = state.faceImages.map((x) => x.name);
        payload.ref_image_size = "max";
        payload.ref_role = "face";
      }
      const r = await fetch("/api/batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await r.json();
      if (!r.ok) throw new Error(errDetail(data));
      toast(
        faceLockOn
          ? tf("toast.batchFaceLock", { n: String(data.count) })
          : tip
            ? tf("toast.batchContinueChain", { n: String(data.count) })
            : data.count > 1
              ? tf("toast.batchMixed", { n: String(data.count) })
              : tf("toast.batchQueued", { n: String(data.count) })
      );
      setDirectorOpen(false);
      state.playerCleared = false;
      await refreshJobs();
    } catch (e) {
      toast(String(e.message || e));
    }
  });

  $("btn-stop").onclick = async () => {
    try {
      // Only stop the running clip — keep the rest of the batch queued
      await fetch("/api/interrupt", { method: "POST" });
      tToast("toast.stopped");
      // If nothing was running, clear sticky bar immediately
      const hadRunning = state.jobs.some((j) => j.status === "running");
      if (!hadRunning && !state.jobs.some((j) => j.status === "queued")) {
        hideProgressNow();
        toast(tt("prod.ready"));
      }
      await refreshJobs();
    } catch (e) {
      toast(String(e.message || e));
    }
  };

  function closeDirectorQueueMenu() {
    const pop = $("director-queue-menu-pop");
    const btn = $("director-queue-menu-btn");
    if (pop) pop.hidden = true;
    if (btn) btn.setAttribute("aria-expanded", "false");
  }
  $("director-queue-menu-btn")?.addEventListener("click", (e) => {
    e.stopPropagation();
    const pop = $("director-queue-menu-pop");
    const open = !!(pop && pop.hidden);
    if (pop) pop.hidden = !open;
    $("director-queue-menu-btn")?.setAttribute("aria-expanded", open ? "true" : "false");
  });
  $("director-queue-menu-pop")?.addEventListener("click", (e) => {
    const item = e.target.closest("[data-queue-target]");
    if (!item) return;
    closeDirectorQueueMenu();
    $(item.dataset.queueTarget)?.click();
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest(".director-queue-actions")) return;
    closeDirectorQueueMenu();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeDirectorQueueMenu();
  });

  $("btn-cancel-queue")?.addEventListener("click", async () => {
    if (!tConfirm("confirm.cancelQueue")) return;
    try {
      const r = await fetch("/api/interrupt?cancel_queued=true", { method: "POST" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      tToast("toast.queueCancelled", { n: String((data.cancelled || []).length) });
      await refreshJobs();
    } catch (e) {
      toast(String(e.message || e));
    }
  });

  async function queueSaveRequest(url, init) {
    const r = await fetch(url, init);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(errDetail(data));
    return data;
  }

  function renderQueueSaves() {
    const box = $("queue-saves");
    const ul = $("queue-save-list");
    if (!box || !ul) return;
    const saves = state.queueSaves || [];
    box.classList.toggle("hidden", !saves.length);
    $("queue-saves-title").textContent = tf("queue.savesTitle", { n: saves.length });
    ul.innerHTML = "";
    for (const s of saves) {
      const li = document.createElement("li");
      const left = document.createElement("div");
      const when = s.created_at ? new Date(s.created_at * 1000).toLocaleString(uiLocale("en-GB"),
        { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
      left.innerHTML = `<strong>${htmlEsc(s.name || "")}</strong> · ${tf("queue.saveCount", { n: s.count })}${when ? ` · ${when}` : ""}`;
      const right = document.createElement("div");
      right.className = "job-actions";
      const load = document.createElement("button");
      load.className = "btn-secondary job-action-main";
      load.textContent = tt("queue.load");
      load.title = tt("queue.loadTitle");
      load.onclick = async () => {
        load.disabled = true;
        try {
          const data = await queueSaveRequest(`/api/queue/saves/${encodeURIComponent(s.id)}/load`, { method: "POST" });
          tToast("toast.queueLoaded", { name: data.name || s.name, n: data.count });
          await Promise.all([refreshJobs(), refreshQueueSaves()]);
        } catch (e) {
          toast(String(e.message || e));
          load.disabled = false;
        }
      };
      const del = document.createElement("button");
      del.className = "btn-ghost job-action-delete";
      del.textContent = tt("queue.deleteSave");
      del.onclick = async () => {
        const sure = await askDialog({
          title: tt("queue.deleteSave"),
          message: tf("confirm.queueSaveDelete", { name: s.name, n: s.count }),
          okLabel: tt("queue.deleteSave"),
        });
        if (!sure) return;
        try {
          await queueSaveRequest(`/api/queue/saves/${encodeURIComponent(s.id)}`, { method: "DELETE" });
          tToast("toast.queueSaveDeleted");
          await refreshQueueSaves();
        } catch (e) {
          toast(String(e.message || e));
        }
      };
      right.append(load, del);
      li.append(left, right);
      ul.appendChild(li);
    }
  }

  async function refreshQueueSaves() {
    try {
      state.queueSaves = (await queueSaveRequest("/api/queue/saves")).saves || [];
    } catch (e) {
      console.warn("queue saves", e);
      return;
    }
    renderQueueSaves();
  }

  $("btn-queue-save")?.addEventListener("click", async (e) => {
    const lane = normLane(state.prodLane);
    const active = state.jobs.filter((j) => jobLane(j) === lane && (j.status === "queued" || j.status === "running"));
    if (!active.length) return tToast("queue.saveNothing");
    const when = new Date().toLocaleString(uiLocale("en-GB"),
      { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
    const button = e.currentTarget;
    const name = await askDialog({
      title: tt("queue.save"),
      message: active.some((j) => j.status === "running") ? tt("queue.saveRunningWarn") : "",
      label: tt("queue.saveName"),
      value: `${tt("queue.save")} ${when}`,
      okLabel: tt("queue.save"),
    });
    if (name === null) return;
    button.disabled = true;
    try {
      const data = await queueSaveRequest("/api/queue/saves", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, lane }),
      });
      tToast("toast.queueSaved", { name: data.name, n: data.count });
      await Promise.all([refreshJobs(), refreshQueueSaves()]);
    } catch (err) {
      toast(String(err.message || err));
    } finally {
      button.disabled = false;
    }
  });
  void refreshQueueSaves();

  async function deleteJob(jobId) {
    try {
      const r = await fetch(`/api/jobs/${jobId}?delete_files=true`, { method: "DELETE" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      if (state.selectedJobId === jobId) {
        clearPlayer();
      }
      if (state.continueFrom === jobId) clearContinueMode();
      tToast("toast.recordDeleted");
      await refreshJobs();
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  async function clearJobs(scope) {
    const lane = normLane(state.prodLane);
    const labels = {
      errors: tt("clearScope.errors"),
      finished: tt("clearScope.finished"),
      done: tt("clearScope.done"),
    };
    if (!tConfirm("confirm.clearScope", { lane: laneLabel(lane), scope: labels[scope] || scope })) return;
    try {
      const r = await fetch("/api/jobs/clear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope, delete_files: true, lane }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      tToast(data.removed ? "toast.recordsCleared" : "toast.nothingToClear", data.removed ? { n: String(data.removed) } : {});
      if (!state.jobs.some((j) => j.status === "running" || j.status === "queued")) {
        hideProgressNow();
      }
      await refreshJobs();
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  $("btn-clear-errors").onclick = () => clearJobs("errors");
  $("btn-clear-finished").onclick = () => clearJobs("finished");
  document.querySelectorAll("#prod-lane-tabs .chip").forEach((btn) => {
    btn.addEventListener("click", () => setProdLane(btn.dataset.lane));
  });


  $("btn-reset-production")?.addEventListener("click", async () => {
    if (
      !confirm(
        tt("confirm.resetProd")
      )
    ) {
      return;
    }
    try {
      const r = await fetch("/api/reset-production", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ wipe_logs: false }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      state.queueItems = [];
      renderQueue();
      clearPlayer();
      hideProgressNow();
      tToast("toast.resetDone");
      await refreshJobs();
    } catch (e) {
      toast(String(e.message || e));
    }
  });

  $("btn-open-logs")?.addEventListener("click", async () => {
    try {
      const r = await fetch("/api/logs?which=errors&lines=180");
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      $("error-logs-meta").textContent = tf("logs.header", { file: data.file, lines: String(data.lines) });
      $("error-logs-text").textContent = data.text || tt("logs.empty");
      $("view-error-logs")?.classList.remove("hidden");
      $("view-error-logs")?.setAttribute("aria-hidden", "false");
      $("btn-copy-error-logs")?.focus();
    } catch (e) {
      toast(String(e.message || e));
    }
  });
  const closeErrorLogs = () => {
    $("view-error-logs")?.classList.add("hidden");
    $("view-error-logs")?.setAttribute("aria-hidden", "true");
  };
  $("btn-error-logs-close")?.addEventListener("click", closeErrorLogs);
  $("view-error-logs")?.addEventListener("click", (e) => {
    if (e.target === $("view-error-logs")) closeErrorLogs();
  });
  $("btn-copy-error-logs")?.addEventListener("click", () =>
    void copyText($("error-logs-text")?.textContent, tt("ui.logsCopied"))
  );
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("view-error-logs")?.classList.contains("hidden")) {
      closeErrorLogs();
      e.preventDefault();
    }
  });

  $("btn-director-send").onclick = () => directorSend($("director-msg").value);
  $("director-msg").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      directorSend($("director-msg").value);
    }
    // Shift+Enter → new line (default textarea behavior)
  });
  $("director-msg").addEventListener("focus", () => setDirectorOpen(true));
  $("director-msg").addEventListener("input", () => {
    if (($("director-msg").value || "").trim()) setDirectorOpen(true);
  });
  document.querySelectorAll("#director-chips .chip").forEach((btn) => {
    btn.addEventListener("click", () => selectProjectChip(btn));
  });
  const sceneProject = $("scene-project");
  if (sceneProject) {
    sceneProject.addEventListener("click", (e) => {
      const btn = e.target.closest("#scene-purpose-chips .chip, #scene-style-chips .chip");
      if (btn) selectProjectChip(btn, { fromScene: true });
    });
  }
  syncProjectChips();
  $("llm-provider")?.addEventListener("change", () => {
    void onLlmProviderChanged($("llm-provider").value);
  });
  $("llm-provider-settings")?.addEventListener("change", () => {
    void onLlmProviderChanged($("llm-provider-settings").value);
  });
  $("director-model")?.addEventListener("change", () => {
    syncModelSelects($("director-model").value);
  });
  $("director-model-settings")?.addEventListener("change", () => {
    syncModelSelects($("director-model-settings").value);
  });
  $("llm-ollama-url")?.addEventListener("input", () => {
    if ($("llm-ollama-url")) $("llm-ollama-url").dataset.dirty = "1";
  });
  $("llm-lmstudio-url")?.addEventListener("input", () => {
    if ($("llm-lmstudio-url")) $("llm-lmstudio-url").dataset.dirty = "1";
  });
  $("llm-llamacpp-url")?.addEventListener("input", () => {
    if ($("llm-llamacpp-url")) $("llm-llamacpp-url").dataset.dirty = "1";
  });
  const KEY_TO_PROVIDER = {
    "llm-openai-key": "openai",
    "llm-nvidia-key": "nvidia",
    "llm-gemini-key": "gemini",
    "llm-grok-key": "grok",
    "llm-claude-key": "claude",
  };
  function _providerForKeyInput(id, value) {
    const raw = (value || "").trim();
    if (id === "llm-openai-key" && /^nvapi-/i.test(raw)) return "nvidia";
    return KEY_TO_PROVIDER[id];
  }
  for (const f of LLM_KEY_FIELDS) {
    $(f.id)?.addEventListener("input", () => {
      const el = $(f.id);
      if (el) el.dataset.dirty = "1";
      const prov = _providerForKeyInput(f.id, el && el.value);
      if (prov && el && el.value.trim()) {
        syncProviderSelects(prov);
        void onLlmProviderChanged(prov);
      }
    });
  }
  $("btn-llm-save")?.addEventListener("click", () => saveLlmSettings());
  $("btn-llm-provider-save")?.addEventListener("click", () => saveLlmProviderOnly());
  const directorTab = $("btn-director-llm-tab");
  if (directorTab) {
    const positionKey = "h3-director-tab-top";
    const clampTabTop = (top) => {
      const topbar = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--topbar-h")) || 48;
      return Math.min(Math.max(top, topbar + 8), Math.max(topbar + 8, window.innerHeight - directorTab.offsetHeight - 8));
    };
    try {
      const saved = localStorage.getItem(positionKey);
      if (saved !== null && Number.isFinite(Number(saved))) directorTab.style.top = `${clampTabTop(Number(saved))}px`;
    } catch (_) { /* Storage may be unavailable in a private window. */ }
    let drag = null;
    let suppressClickUntil = 0;
    directorTab.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      drag = { pointerId: event.pointerId, y: event.clientY, top: directorTab.getBoundingClientRect().top, moved: false };
      directorTab.setPointerCapture(event.pointerId);
    });
    directorTab.addEventListener("pointermove", (event) => {
      if (!drag || event.pointerId !== drag.pointerId) return;
      const delta = event.clientY - drag.y;
      if (Math.abs(delta) > 4) drag.moved = true;
      if (drag.moved) directorTab.style.top = `${clampTabTop(drag.top + delta)}px`;
    });
    const finishTabDrag = (event) => {
      if (!drag || event.pointerId !== drag.pointerId) return;
      if (drag.moved) {
        suppressClickUntil = Date.now() + 350;
        try { localStorage.setItem(positionKey, String(clampTabTop(parseFloat(directorTab.style.top)))); } catch (_) { /* Keep the position for this session. */ }
      }
      drag = null;
      if (directorTab.hasPointerCapture(event.pointerId)) directorTab.releasePointerCapture(event.pointerId);
    };
    directorTab.addEventListener("pointerup", finishTabDrag);
    directorTab.addEventListener("pointercancel", finishTabDrag);
    directorTab.addEventListener("click", (event) => {
      if (Date.now() >= suppressClickUntil) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      suppressClickUntil = 0;
    }, true);
    window.addEventListener("resize", () => {
      if (directorTab.style.top) directorTab.style.top = `${clampTabTop(parseFloat(directorTab.style.top))}px`;
    });
  }
  directorTab?.addEventListener("click", () => {
    setDirectorModal(!$("director-dock")?.classList.contains("modal-open"));
  });

  function syncNotifyProviderUi() {
    const prov = ($("notify-provider")?.value || "telegram").toLowerCase();
    $("notify-telegram-wrap")?.classList.toggle("hidden", prov !== "telegram");
    $("notify-ntfy-wrap")?.classList.toggle("hidden", prov !== "ntfy");
  }

  function fillNotifySettings(s) {
    if (!s) return;
    if ($("notify-enabled")) $("notify-enabled").checked = !!s.enabled;
    if ($("notify-provider")) $("notify-provider").value = s.provider || "telegram";
    if ($("notify-tg-chat")) $("notify-tg-chat").value = s.telegram_chat_id || "";
    if ($("notify-tg-token")) {
      $("notify-tg-token").value = "";
      $("notify-tg-token").placeholder = s.telegram_bot_token_masked
        ? tf("notify.tokenSaved", { mask: s.telegram_bot_token_masked })
        : tt("notify.tokenPlaceholder");
    }
    if ($("notify-tg-token-hint")) {
      $("notify-tg-token-hint").textContent = s.telegram_configured
        ? tf("notify.tgReady", { chat: s.telegram_chat_id || "?", user: s.telegram_bot_username ? tf("notify.tgUser", { user: s.telegram_bot_username }) : "" })
        : tt("notify.tokenKeep");
    }
    if ($("notify-server")) $("notify-server").value = s.ntfy_server || "https://ntfy.sh";
    if ($("notify-topic")) $("notify-topic").value = s.ntfy_topic || "";
    if ($("notify-batch-done")) $("notify-batch-done").checked = s.on_batch_done !== false;
    if ($("notify-each-clip")) $("notify-each-clip").checked = !!s.on_each_clip;
    if ($("notify-error")) $("notify-error").checked = s.on_error !== false;
    const hint = $("notify-subscribe-hint");
    if (hint) {
      hint.textContent = s.subscribe_url
        ? tf("notify.subscribeReady", { url: s.subscribe_url })
        : tt("notify.subscribe");
    }
    const sh = $("notify-settings-hint");
    if (sh) {
      if (!s.enabled) sh.textContent = tt("notify.off");
      else if ((s.provider || "telegram") === "telegram") {
        sh.textContent = s.telegram_configured
          ? tt("notify.tgOn")
          : tt("notify.tgMissing");
      } else {
        sh.textContent = s.subscribe_url ? `ntfy · ${s.subscribe_url}` : tt("notify.ntfyTopic");
      }
    }
    syncNotifyProviderUi();
  }

  async function refreshNotifySettings() {
    try {
      const s = await fetch("/api/notify/settings").then((r) => r.json());
      fillNotifySettings(s);
    } catch {
      /* ignore until Studio restart */
    }
  }

  async function saveNotifySettings({ quiet = false } = {}) {
    try {
      const body = {
        enabled: !!$("notify-enabled")?.checked,
        provider: ($("notify-provider")?.value || "telegram").trim(),
        telegram_chat_id: ($("notify-tg-chat")?.value || "").trim(),
        ntfy_server: ($("notify-server")?.value || "").trim() || "https://ntfy.sh",
        ntfy_topic: ($("notify-topic")?.value || "").trim(),
        on_batch_done: !!$("notify-batch-done")?.checked,
        on_each_clip: !!$("notify-each-clip")?.checked,
        on_error: !!$("notify-error")?.checked,
      };
      const tok = ($("notify-tg-token")?.value || "").trim();
      if (tok) body.telegram_bot_token = tok;
      const r = await fetch("/api/notify/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      fillNotifySettings(data);
      if (quiet) {
        const sh = $("notify-settings-hint");
        if (sh) sh.textContent = tt("notify.saved");
      } else {
        tToast("notify.saved");
      }
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  let _notifyAutosaveTimer = null;
  function scheduleNotifyAutosave() {
    if (_notifyAutosaveTimer) clearTimeout(_notifyAutosaveTimer);
    _notifyAutosaveTimer = setTimeout(() => {
      _notifyAutosaveTimer = null;
      void saveNotifySettings({ quiet: true });
    }, 280);
  }

  async function importNotifyAki() {
    try {
      const r = await fetch("/api/notify/import-akifactory", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          path: "C:\\\\Users\\\\ERDIN\\\\Desktop\\\\AkiFactory\\\\data\\\\telegram.json",
        }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      fillNotifySettings(data);
      tToast("toast.akiImported");
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  async function testNotify() {
    try {
      await saveNotifySettings();
      const r = await fetch("/api/notify/test", { method: "POST" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      tToast("toast.testSent");
      if ($("notify-settings-hint")) {
        $("notify-settings-hint").textContent =
          tt("ui.notificationTestHint");
      }
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  $("notify-provider")?.addEventListener("change", () => {
    syncNotifyProviderUi();
    scheduleNotifyAutosave();
  });
  [
    "notify-enabled",
    "notify-batch-done",
    "notify-each-clip",
    "notify-error",
  ].forEach((id) => {
    $(id)?.addEventListener("change", () => scheduleNotifyAutosave());
  });
  ["notify-tg-chat", "notify-tg-token", "notify-server", "notify-topic"].forEach((id) => {
    $(id)?.addEventListener("change", () => scheduleNotifyAutosave());
  });
  $("btn-notify-save")?.addEventListener("click", () => saveNotifySettings());
  $("btn-notify-test")?.addEventListener("click", () => testNotify());
  $("btn-notify-import-aki")?.addEventListener("click", () => importNotifyAki());
  $("btn-queue-brief")?.addEventListener("click", () => applyBrief(true));

  $("music-file")?.addEventListener("change", (e) => {
    syncFilePickName(e.target);
    const f = e.target.files && e.target.files[0];
    if (f) uploadMusicFile(f);
  });
  $("music-concept")?.addEventListener("input", (e) => {
    state.musicConcept = e.target.value || "";
    persistProductionLocal(collectProductionState());
  });
  $("music-lyrics")?.addEventListener("input", (e) => {
    state.musicLyrics = e.target.value || "";
    state.musicLyricTimeline = [];
    renderMusicLyricTimeline();
    persistProductionLocal(collectProductionState());
  });
  $("btn-music-timeline")?.addEventListener("click", () => buildMusicLyricTimeline());
  $("music-lyric-timeline")?.addEventListener("input", (e) => {
    const field = e.target?.dataset?.lyricField;
    const row = e.target.closest(".music-lyric-row");
    const index = Number(row?.dataset?.index);
    if (!field || !Number.isInteger(index) || !state.musicLyricTimeline[index]) return;
    state.musicLyricTimeline[index][field] = field === "text" ? e.target.value : Number(e.target.value || 0);
    persistProductionLocal(collectProductionState());
  });
  $("btn-music-analyze")?.addEventListener("click", () => analyzeMusic());
  $("btn-music-remove")?.addEventListener("click", () => {
    void deleteUploadedMusic(state.musicId, "director");
  });
  $("btn-music-mux")?.addEventListener("click", () => muxMusicFinal());
  $("btn-gallery")?.addEventListener("click", () => {
    setDirectorLlmOpen(false);
    $("view-settings")?.classList.add("hidden");
    $("view-support")?.classList.add("hidden");
    $("view-gallery")?.classList.remove("hidden");
    void renderGallery();
  });
  document.querySelectorAll("#gallery-kind-switch [data-gallery-kind]").forEach((button) => {
    button.addEventListener("click", () => setGalleryKind(button.dataset.galleryKind));
  });
  $("btn-gallery-photo-select")?.addEventListener("click", () => {
    state.galleryPhotoSelectMode = !state.galleryPhotoSelectMode;
    if (!state.galleryPhotoSelectMode) state.galleryPhotoPickNames = [];
    syncGalleryPhotoToolbar();
    void renderGalleryPhotos();
  });
  $("btn-gallery-photo-delete")?.addEventListener("click", () => void deletePickedGalleryPhotos());
  $('btn-render-pause')?.addEventListener('click',async e=>{
    const button=e.currentTarget;
    const job=state.jobs.find(row=>row.id===button.dataset.jobId && row.status==='running');
    if(!job)return;
    button.disabled=true;
    try{
      const response=await fetch(`/api/jobs/${encodeURIComponent(job.id)}/pause`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({paused:!job.render_pause_requested})});
      const result=await response.json();if(!response.ok)throw Error(errDetail(result));
      await refreshJobs();
    }catch(error){toast(error.message);}finally{button.disabled=false;}
  });
  $('btn-queue-pause')?.addEventListener('click',async e=>{
    const button=e.currentTarget;button.disabled=true;
    try{
      const response=await fetch('/api/queue/pause',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({paused:!state.queuePaused})});
      const result=await response.json();if(!response.ok)throw Error(errDetail(result));
      state.queuePaused=result.paused; await refreshJobs();
    }catch(error){toast(error.message);}finally{button.disabled=false;}
  });
  $("btn-gallery-download-zip")?.addEventListener("click", async e => {
    const button=e.currentTarget; button.disabled=true;
    try {
      const ids=state.galleryVideoSelectMode ? state.galleryVideoPickIds || [] : [];
      if(state.galleryVideoSelectMode && !ids.length) throw Error(tt('merge.pick'));
      const link=document.createElement('a');link.href='/api/gallery-download?ids='+encodeURIComponent(ids.join(','));link.download='h3-studio-videos.zip';document.body.appendChild(link);link.click();link.remove();
    }catch(error){toast(error.message);}finally{button.disabled=false;}
  });
  $("btn-gallery-video-select")?.addEventListener("click", () => {
    if (!state.galleryVideoSelectMode && state.galleryMergeMode) exitGalleryMergeMode();
    state.galleryVideoSelectMode = !state.galleryVideoSelectMode;
    if (!state.galleryVideoSelectMode) state.galleryVideoPickIds = [];
    syncGalleryVideoToolbar();
    void renderGallery();
  });
  $("btn-gallery-video-delete")?.addEventListener("click", () => void deletePickedGalleryVideos());
  $("btn-gallery-select-all")?.addEventListener("click", toggleGallerySelectAll);
  document.addEventListener("keydown", (event) => {
    if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "a" || event.altKey || event.shiftKey) return;
    if ($("view-gallery")?.classList.contains("hidden") || !gallerySelecting()) return;
    if (event.target.closest?.("input, textarea, select, [contenteditable='true']")) return;
    event.preventDefault();
    toggleGallerySelectAll();
  });
  document.addEventListener("h3-lang", syncGallerySelectAll);
  $("btn-gallery-close")?.addEventListener("click", () => {
    exitGalleryMergeMode();
    $("view-gallery")?.classList.add("hidden");
  });
  const settingsTabs = [...document.querySelectorAll("#view-settings [role=tab]")];
  function selectSettingsTab(tab, focus = false) {
    for (const item of settingsTabs) {
      const selected = item === tab;
      item.setAttribute("aria-selected", String(selected));
      item.tabIndex = selected ? 0 : -1;
      $(item.getAttribute("aria-controls")).hidden = !selected;
    }
    if (focus) tab.focus();
  }
  settingsTabs.forEach((tab, index) => {
    tab.addEventListener("click", () => selectSettingsTab(tab));
    tab.addEventListener("keydown", event => {
      const last = settingsTabs.length - 1;
      const target = { ArrowLeft: index ? index - 1 : last,
        ArrowRight: index === last ? 0 : index + 1, Home: 0, End: last }[event.key];
      if (target === undefined) return;
      event.preventDefault();
      selectSettingsTab(settingsTabs[target], true);
    });
  });

  const hardwareForm = $("hardware-profile");
  const hardwareSummary = $("hardware-summary");
  function hardwareRecommendation() {
    const ram = Number($("hardware-ram").value);
    const vram = Number($("hardware-vram").value);
    if (!$("hardware-gpu").value || !(ram > 0 && vram > 0)) return null;
    // Fresh installs stay on the working MiniMax stack: INT8, FP16 VAE, Low VRAM off, 736p / 20 steps.
    return { quality: "736", lowMemory: false };
  }

  function showHardwareRecommendation() {
    const profile = hardwareRecommendation();
    hardwareSummary.textContent = profile
      ? tf("settings.hardwareRecommendation", { quality: profile.quality }) +
        (profile.lowMemory ? " " + tt("settings.hardwareLowVram") : "")
      : tt("settings.hardwareEnter");
  }

  async function applyHardwareLowVram(enabled) {
    const response = await fetch("/api/h3-acceleration", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        spectrum_enabled: true,
        spectrum_preset: "balanced",
        sparse_enabled: true,
        sage_enabled: true,
        low_vram_enabled: !!enabled,
        low_vram_profile: "low_vram",
        low_vram_prefetch: "keep",
      }),
    });
    if (response.ok) return { ok: true };
    let detail = "";
    try {
      const body = await response.json();
      detail = String(body?.detail || "");
    } catch {
      /* ignore */
    }
    return { ok: false, status: response.status, detail };
  }

  hardwareForm.addEventListener("input", showHardwareRecommendation);
  document.addEventListener("h3-lang", showHardwareRecommendation);
  showHardwareRecommendation();
  function selectHardwareCapacity(select, measuredGb) {
    if (!(measuredGb > 0)) return;
    // Drivers can report a little less than the advertised capacity.
    const size = [...select.options].reverse().find(option =>
      Number(option.value) > 0 && Number(option.value) <= measuredGb + 0.5);
    select.value = size?.value || "";
  }

  $("hardware-detect").addEventListener("click", async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const response = await fetch("/api/system", { cache: "no-store" });
      if (!response.ok) throw Error(tt("settings.hardwareDetectFail"));
      const system = await response.json();
      const gpu = $("hardware-gpu");
      const name = String(system.gpu_name || "").toUpperCase().replace(/\s+/g, " ").trim();
      const detected = [...gpu.options]
        .map(option => option.value)
        .filter(value => value.startsWith("RTX "))
        .sort((a, b) => b.length - a.length)
        .find(value => {
          const label = value.toUpperCase();
          return (" " + name + " ").includes(" " + label + " ");
        });
      if (name) gpu.value = detected || "other";
      selectHardwareCapacity($("hardware-ram"), system.ram_total_gb);
      selectHardwareCapacity($("hardware-vram"), system.vram_total_gb);
      showHardwareRecommendation();
      if (!(system.vram_total_gb > 0)) hardwareSummary.textContent = tt("settings.hardwareDetectFail");
    } catch {
      hardwareSummary.textContent = tt("settings.hardwareDetectFail");
    } finally {
      button.disabled = false;
    }
  });

  const hardwareSetup = $("hardware-onboarding");
  const hardwarePendingKey = "h3.hardwarePendingModel";
  async function activateHardwareModel() {
    // Older setup stored INT4 here. Fresh installs stay on the MiniMax defaults.
    if (localStorage.getItem(hardwarePendingKey)) localStorage.removeItem(hardwarePendingKey);
    return false;
  }

  let hardwareActivation;
  function syncHardwareModel() {
    if (hardwareActivation) return hardwareActivation;
    hardwareActivation = activateHardwareModel().finally(() => { hardwareActivation = null; });
    return hardwareActivation;
  }
  window.addEventListener("h3-model-files-changed", () => {
    void syncHardwareModel().catch(error => { hardwareSummary.textContent = error.message; });
  });

  hardwareSetup.addEventListener("close", () => {
    $("settings-profiles").append(hardwareForm);
    localStorage.setItem("h3.hardwareSetupSeen", "1");
  });
  $("hardware-later").addEventListener("click", () => hardwareSetup.close());

  hardwareForm.addEventListener("submit", async event => {
    event.preventDefault();
    const profile = hardwareRecommendation();
    if (!profile) return;
    const button = event.submitter;
    if (button) button.disabled = true;
    try {
      const introspection = await fetch("/api/models/downloads");
      if (!introspection.ok) throw Error(tt("settings.h3Fail"));
      const downloads = await introspection.json();
      const ids = ["shared", "fl2va", "ref2va"];
      if (!ids.every(key => downloads.items.some(item => item.id === key))) {
        throw Error(tt("settings.hardwareCatalogMissing"));
      }
      const missing = downloads.items.filter(item => ids.includes(item.id) && !item.installed);
      const response = await fetch("/api/models/downloads/install", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids: missing.map(item => item.id) }),
      });
      if (!response.ok) throw Error(tt("settings.h3Fail"));
      localStorage.removeItem(hardwarePendingKey);
      const resetModels = await fetch("/api/h3-models", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reset: true }),
      });
      const resetResult = await resetModels.json();
      if (!resetModels.ok || resetResult.resolved?.fl2va?.vae !== "minimax_h3_video_vae_fp16.safetensors") {
        throw Error(tt("settings.h3Fail"));
      }
      await loadH3Models();
      window.dispatchEvent(new Event("h3-model-selection-changed"));
      const modelNote = missing.length ? tt("settings.hardwareQueued") : tt("settings.hardwareModelReady");
      const lowVram = await applyHardwareLowVram(false);
      const lowVramNote = lowVram.ok ? "" : tt("settings.h3Fail");
      setDuration(5);
      setQuality(profile.quality);
      $("steps").value = "20";
      document.querySelectorAll("#speed-chips [data-speed]").forEach(chip => {
        chip.classList.remove("on");
        chip.setAttribute("aria-pressed", "false");
      });
      autosaveProductionSettings();
      hardwareSummary.textContent = [
        tf("settings.hardwareApplied", { quality: profile.quality }),
        modelNote,
        lowVramNote,
      ].filter(Boolean).join(" ");
      if (hardwareSetup.open) {
        hardwareSetup.close();
        $("btn-settings").click();
        selectSettingsTab($("settings-tab-weights"));
      }
    } catch (error) {
      hardwareSummary.textContent = error.message;
    } finally {
      if (button) button.disabled = false;
    }
  });

  async function offerHardwareSetup() {
    if (localStorage.getItem("h3.hardwareSetupSeen") || localStorage.getItem(PRODUCTION_LS_KEY)) return;
    const response = await fetch("/api/production");
    if (!response.ok || (await response.json()).saved || localStorage.getItem("h3.hardwareSetupSeen")) return;
    $("hardware-onboarding-fields").append(hardwareForm);
    hardwareSetup.showModal();
  }
  void offerHardwareSetup().catch(() => {});
  void syncHardwareModel().catch(() => {});
  void loadH3Models();
  $("btn-settings")?.addEventListener("click", () => {
    setDirectorLlmOpen(false);
    $("view-gallery")?.classList.add("hidden");
    $("view-support")?.classList.add("hidden");
    $("view-settings")?.classList.remove("hidden");
    syncChromeFitFromStorage();
    void refreshDirectorStatus();
    void refreshNotifySettings();
    void loadLoras();
    void loadH3Models();
  });
  $("settings-chrome-fit")?.addEventListener("change", (e) => {
    applyChromeFit(!!e.target.checked);
  });
  $("btn-h3-models-save")?.addEventListener("click", () => void saveH3Models(false));
  $("btn-h3-models-reset")?.addEventListener("click", () => void saveH3Models(true));
  $("btn-settings-close")?.addEventListener("click", () => {
    void saveNotifySettings({ quiet: true });
    $("view-settings")?.classList.add("hidden");
  });
  const SUPPORT_REPO = "https://github.com/erdinoral/minimax-h3-studio";
  $("btn-support")?.addEventListener("click", () => {
    setDirectorLlmOpen(false);
    $("view-gallery")?.classList.add("hidden");
    $("view-settings")?.classList.add("hidden");
    $("view-support")?.classList.remove("hidden");
  });
  $("btn-support-close")?.addEventListener("click", () => $("view-support")?.classList.add("hidden"));
  $("btn-support-bug")?.addEventListener("click", () => {
    window.open(SUPPORT_REPO + "/issues/new?template=bug.md", "_blank", "noopener");
  });
  $("btn-support-idea")?.addEventListener("click", () => {
    window.open(SUPPORT_REPO + "/issues/new?template=feature.md", "_blank", "noopener");
  });

  const OC_SLUG = "minimax-h3-studio";

  const roadmapDialog = $("view-roadmap");
  $("btn-roadmap")?.addEventListener("click", () => {
    roadmapDialog?.showModal();
    window.startRoadmapMap?.();
  });
  roadmapDialog?.addEventListener("keydown", (event) => {
    if (event.key === "Escape") event.stopPropagation();
  });

  (() => {
    const button = $("sys-toggle");
    const panel = $("sys-drawer-panel");
    if (!button || !panel) return;

    let closeTimer;
    function setExpanded(expanded) {
      clearTimeout(closeTimer);
      button.setAttribute("aria-expanded", String(expanded));
      panel.inert = !expanded;
      if (expanded) closeTimer = setTimeout(() => setExpanded(false), 6000);
    }

    button.addEventListener("click", () => {
      setExpanded(button.getAttribute("aria-expanded") !== "true");
    });
  })();

  function setDonorRoll(names, update = null) {
    const bar = $("donor-ticker");
    const track = $("donor-ticker-track");
    const list = $("support-donors-list");
    const empty = $("support-donors-empty");
    const clean = [];
    const seen = new Set();
    for (const value of names || []) {
      const name = String(value || "").trim();
      const key = name.normalize("NFC").toLowerCase();
      if (!name || seen.has(key)) continue;
      seen.add(key);
      clean.push(name);
    }
    const notice = update?.update_available
      ? (window.h3Lang?.() === "tr"
        ? (update.label_tr || "Güncelleme var")
        : (update.label_en || "Update available"))
      : "";
    const scrollNames = notice ? [...clean, notice] : clean;
    document.dispatchEvent(new CustomEvent("h3-donors", { detail: { names: clean, update } }));
    if (!scrollNames.length) {
      document.body.classList.remove("has-donors");
      bar?.classList.add("hidden");
      if (bar) bar.hidden = true;
      if (track) track.innerHTML = "";
      if (list) {
        list.textContent = "";
        list.classList.add("hidden");
        list.hidden = true;
      }
      empty?.classList.remove("hidden");
      return;
    }
    if (bar) {
      bar.classList.remove("hidden");
      bar.hidden = false;
    }
    document.body.classList.add("has-donors");
    const chips = scrollNames.map((n) => {
      const isUpdate = notice && n === notice;
      return `<span${isUpdate ? ' class="donor-update-notice"' : ""}>${htmlEsc(n)}</span>`;
    }).join("");
    if (track) track.innerHTML = chips + chips;
    if (list) {
      list.textContent = clean.join(" · ");
      list.classList.remove("hidden");
      list.hidden = false;
    }
    empty?.classList.add("hidden");
  }

  async function loadDonorRoll() {
    let names = [];
    let update = null;
    try {
      const data = await fetch("/api/donors").then((r) => (r.ok ? r.json() : null));
      if (data) {
        names = Array.isArray(data.names) ? data.names : [];
        update = data.update || null;
      }
    } catch {
      /* old Studio process — try public Open Collective */
    }
    if (!names.length) {
      try {
        const rows = await fetch(`https://opencollective.com/${OC_SLUG}/members.json`).then((r) =>
          r.ok ? r.json() : []
        );
        names = (Array.isArray(rows) ? rows : [])
          .filter(
            (x) =>
              String(x?.role || "").toUpperCase() === "BACKER" &&
              Number(x?.totalAmountDonated || 0) > 0
          )
          .map((x) => String(x.name || "").trim())
          .filter(Boolean);
      } catch {
        names = [];
      }
    }
    setDonorRoll(["Diamond204a", "Corey", "Jürgen", "Robert Schock", "John Carstarphen", ...names], update);
  }

  $("btn-donor-ticker")?.addEventListener("click", () => $("btn-support")?.click());
  $("btn-donor-join")?.addEventListener("click", () => $("btn-support")?.click());
  void loadDonorRoll();

  // Director tabs: per-session chat state and tab UI
  state.directorSessions = state.directorSessions || [];
  state.directorSessionCounter = state.directorSessionCounter || 0;

  function directorSessionIdFrom(data) {
    return (data && (data.session_id || data.id || data.session)) || null;
  }

  function findSession(sid) {
    return state.directorSessions.find((s) => s.id === sid);
  }

  function clearDirectorSessionState() {
    state.directorBrief = null;
    state.directorReady = false;
    $("director-shot-panel")?.remove();
    setDirectorReadyUi(false);
  }

  function syncDirectorSessionFromResponse(data) {
    const sid = directorSessionIdFrom(data);
    if (!sid) return null;
    let session = findSession(sid);
    if (!session) {
      state.directorSessionCounter += 1;
      session = {
        id: sid,
        title: `Sohbet ${state.directorSessionCounter}`,
        messages: [],
      };
      state.directorSessions.push(session);
    }
    if (Array.isArray(data.messages) && data.messages.length) {
      session.messages = data.messages.slice();
    }
    if (data.brief && Array.isArray(data.brief.shots) && data.brief.shots.length) {
      state.directorBrief = data.brief;
      session.brief = data.brief;
      session.ready = !!data.ready;
    } else if (data.ready === false && !data.brief) {
      /* keep existing brief while chatting */
    } else if (data.ready) {
      session.ready = true;
    }
    state.directorSessionId = sid;
    renderDirectorTabs();
    return session;
  }

  function renderDirectorTabs() {
    const wrap = $("director-tabs");
    if (!wrap) return;
    wrap.innerHTML = "";
    state.directorSessions.forEach((s, i) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "dir-tab";
      if (state.directorSessionId === s.id) btn.classList.add("on");
      const label = document.createElement("span");
      label.textContent = s.title || `Sohbet ${i + 1}`;
      btn.appendChild(label);
      const close = document.createElement("button");
      close.type = "button";
      close.className = "dir-tab-close";
      close.textContent = "✕";
      close.title = "Sekmeyi kapat";
      close.onclick = (e) => {
        e.stopPropagation();
        void closeDirectorTab(s.id);
      };
      btn.onclick = () => switchDirectorTab(s.id);
      btn.appendChild(close);
      wrap.appendChild(btn);
    });
  }

  function renderDirectorMessages(messages) {
    const log = $("director-log");
    if (!log) return;
    log.innerHTML = "";
    const arr = Array.isArray(messages) ? messages : [];
    const session = findSession(state.directorSessionId);
    if (session) session.messages = arr.slice();
    arr.forEach((m) => {
      const role = m.role === "user" ? "user" : "assistant";
      const text = (m.content == null ? "" : String(m.content)).trimEnd();
      if (!text && role === "assistant") return;
      log.appendChild(createDirectorMessage(role, text));
    });
    log.scrollTop = log.scrollHeight;
  }

  async function newDirectorSession() {
    if (state.directorBusy) {
      tToast("toast.directorBusyNewChat");
      return;
    }
    try {
      const r = await fetch("/api/director/session?lang=" + encodeURIComponent(uiLang()), { method: "POST" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      const sid = directorSessionIdFrom(data);
      if (!sid) throw new Error(tt("err.sessionCreate"));
      state.directorSessionCounter += 1;
      const sess = {
        id: sid,
        title: `Sohbet ${state.directorSessionCounter}`,
        messages: Array.isArray(data.messages) ? data.messages : [],
      };
      state.directorSessions.push(sess);
      state.directorSessionId = sid;
      clearDirectorSessionState();
      renderDirectorTabs();
      renderDirectorMessages(sess.messages);
      setDirectorOpen(true);
      setDirectorTab("chat");
      $("director-msg")?.focus();
      tToast("toast.newChatOpened");
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  function switchDirectorTab(sid) {
    if (state.directorBusy) {
      tToast("toast.directorBusyTab");
      return;
    }
    state.directorSessionId = sid;
    const s = findSession(sid);
    renderDirectorTabs();
    renderDirectorMessages(s ? s.messages || [] : []);
    clearDirectorSessionState();
    if (s && s.brief) {
      state.directorBrief = s.brief;
      setDirectorReadyUi(!!s.ready, (s.brief.shots || []).length);
    }
    setDirectorTab("chat");
    setDirectorOpen(true);
  }

  async function closeDirectorTab(sid) {
    if (state.directorBusy) {
      tToast("toast.directorBusyClose");
      return;
    }
    const idx = state.directorSessions.findIndex((s) => s.id === sid);
    if (idx === -1) return;
    try {
      await fetch(`/api/director/session/${sid}`, { method: "DELETE" });
    } catch {
      /* local close even if server miss */
    }
    const wasActive = state.directorSessionId === sid;
    state.directorSessions.splice(idx, 1);
    if (wasActive) {
      const next = state.directorSessions[idx] || state.directorSessions[idx - 1];
      state.directorSessionId = next ? next.id : null;
      clearDirectorSessionState();
      renderDirectorMessages(next ? next.messages || [] : []);
      if (next && next.brief) {
        state.directorBrief = next.brief;
        setDirectorReadyUi(!!next.ready, (next.brief.shots || []).length);
      }
    }
    renderDirectorTabs();
  }

  async function resetDirectorSession() {
    if (state.directorBusy) {
      tToast("toast.directorBusyReset");
      return;
    }
    if (
      !confirm(
        tt("ui.resetChat")
      )
    ) {
      return;
    }
    const oldSid = state.directorSessionId;
    const oldTitle =
      (oldSid && findSession(oldSid) && findSession(oldSid).title) ||
      `Sohbet ${state.directorSessionCounter + 1}`;
    try {
      if (oldSid) {
        await fetch(`/api/director/session/${oldSid}`, { method: "DELETE" }).catch(() => {});
        const idx = state.directorSessions.findIndex((s) => s.id === oldSid);
        if (idx !== -1) state.directorSessions.splice(idx, 1);
      }
      const r = await fetch("/api/director/session?lang=" + encodeURIComponent(uiLang()), { method: "POST" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(errDetail(data));
      const sid = directorSessionIdFrom(data);
      if (!sid) throw new Error(tt("err.sessionCreate"));
      if (!oldSid) state.directorSessionCounter += 1;
      const sess = {
        id: sid,
        title: oldTitle,
        messages: Array.isArray(data.messages) ? data.messages : [],
      };
      state.directorSessions.push(sess);
      state.directorSessionId = sid;
      clearDirectorSessionState();
      renderDirectorTabs();
      renderDirectorMessages(sess.messages);
      setDirectorOpen(true);
      setDirectorTab("chat");
      $("director-msg")?.focus();
      tToast("toast.chatReset");
    } catch (e) {
      toast(String(e.message || e));
    }
  }

  async function loadDirectorSessions() {
    try {
      const r = await fetch("/api/director/sessions");
      const data = await r.json().catch(() => ({}));
      if (!r.ok) return;
      const list = data.sessions || [];
      if (!Array.isArray(list) || !list.length) return;
      state.directorSessions = list.map((s, i) => ({
        id: s.id || s.session_id,
        title: s.title || `Sohbet ${i + 1}`,
        messages: Array.isArray(s.messages) ? s.messages : [],
        brief: s.brief || null,
        ready: !!s.ready,
      }));
      state.directorSessionCounter = state.directorSessions.length;
      const last = state.directorSessions[state.directorSessions.length - 1];
      state.directorSessionId = last.id;
      if (last.brief) {
        state.directorBrief = last.brief;
        state.directorReady = !!last.ready;
      }
      renderDirectorTabs();
      renderDirectorMessages(last.messages || []);
      if (state.directorReady || (state.directorBrief && state.directorBrief.shots?.length)) {
        setDirectorReadyUi(true, state.directorBrief?.shots?.length || 0);
        renderDirectorShotPanel(state.directorBrief);
      }
    } catch {
      /* ignore — status endpoint still seeds opening line */
    }
  }

  $("btn-director-new-session")?.addEventListener("click", () => void newDirectorSession());
  $("btn-director-reset")?.addEventListener("click", () => void resetDirectorSession());

  document.addEventListener("h3-lang", () => {
    if ($("h3-engine-control")) void loadH3Models();
    syncGalleryPhotoToolbar();
    syncGalleryVideoToolbar();
    if (!$("view-settings")?.classList.contains("hidden")) void refreshNotifySettings();
    if (state.musicMeta) renderMusicLyricTimeline();
    ensureCinema();
    refreshStudioWorkspaceChrome();
    syncProjectChips();
    refreshModeHints();
    updateProjectAudioHint();
    fillLoraSelect();
    fillLoraShop();
    updateLoraHint();
    renderJobs();
    renderQueueSaves();
    renderQueue();
    if (state.directorBrief?.shots?.length) {
      renderDirectorShotPanel(state.directorBrief, { open: !!$("director-shot-panel")?.open });
    }
    if (state.directorReady) {
      setDirectorReadyUi(true, state.directorBrief?.shots?.length || 0);
    }
    if (state.musicMeta) updateMusicMetaUi();
    void refreshPromptRewriterStatus();
    if ($("gallery-grid")) void renderGallery();
    if (typeof syncLlmSettingsUi === "function") {
      const prov = _selectedLlmProvider();
      syncLlmSettingsUi({ ...(state.llmPub || {}), provider: prov }, { provider: prov });
    }
    if (state.directorTab === "plan") renderDirectorPlanBoard();
    document.querySelectorAll("#director-log .dir-msg").forEach((el) => {
      const who = el.querySelector(".who");
      if (!who) return;
      who.textContent = el.classList.contains("user") ? tt("dir.you") : tt("dir.who");
    });
    if (typeof renderCinema === "function") renderCinema();
    const ph = [
      ["bible-logline", "dir.bibleLogPh"],
      ["bible-characters", "dir.bibleCharPh"],
      ["bible-locations", "dir.bibleLocPh"],
      ["bible-tone", "dir.tonePh"],
      ["bible-forbidden", "dir.forbidPh"],
      ["music-concept", "dir.musicPh"],
      ["music-lyrics", "dir.lyricsPh"],
    ];
    ph.forEach(([id, key]) => {
      const el = $(id);
      if (el) el.placeholder = tt(key);
    });
  });

  try {
    ["h3_layout_v1", "h3_layout_v2", "h3_layout_v3", "h3_layout_v4", "h3_layout_v5", "h3_layout_v6", "h3_layout_v7", "h3_layout_v8"].forEach((k) => {
      localStorage.removeItem(k);
    });
  } catch {
    /* ignore */
  }

  setQuality(state.quality);
  setPostPass(state.postPass);
  setProduceMode("t2v");
  syncChromeFitFromStorage();
  setStudioWorkspace("scene");
  try {
    if (new URLSearchParams(location.search).get("ws") === "audio") setStudioWorkspace("audio");
  } catch {}
  // Açılış / yenileme: player hattı sıfır; Comfy kuyruğuna dokunulmaz
  clearPlayer({ quiet: true });
  setDirectorOpen(false);
  syncDirectorDockHeight();
  renderQueue();
  syncProjectChips();
  refreshHealth();
  pollSystem();
  refreshJobs();
  void loadDirectorSessions().then(() => refreshDirectorStatus());
  // LoRAs are independent from optional Studio settings. Do not make their
  // picker wait for that request: a missing/older settings endpoint used to
  // leave the otherwise healthy local LoRA list permanently blank.
  void loadStudioSettings();
  void loadLoras();
  setTimeout(() => void loadLoras(), 1200);
  syncDirectorDockHeight();
  window.addEventListener("resize", syncDirectorDockHeight);
  setInterval(syncDirectorDockHeight, 2000);
  setInterval(refreshHealth, 5000);
  setInterval(pollSystem, 2000);
  setInterval(refreshJobs, 2000);
  setInterval(refreshDirectorStatus, 10000);
})();
