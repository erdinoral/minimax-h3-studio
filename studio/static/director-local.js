/* Phase 9 local director: rewrite menu, review dialog, embedded model controls. */
(() => {
  const TASKS = [
    ["to_h3", "H3 promptuna dönüştür", "Convert to H3 prompt"],
    ["cinematic", "Sinematikleştir", "Make cinematic"],
    ["movement", "Hareketleri iyileştir", "Improve movement"],
    ["physics", "Fiziği düzelt", "Fix physics"],
    ["camera", "Kamera açısı öner", "Suggest camera angle"],
    ["dialogue", "Diyaloğu iyileştir", "Improve dialogue"],
    ["consistency", "Tutarlılığı kontrol et", "Check consistency"],
    ["alternative", "Alternatif sahne oluştur", "Create alternative scene"],
  ];
  const state = {
    lastTask: localStorage.getItem("h3-rewrite-task") || "to_h3",
    preview: null,
    applying: false,
    suggestions: [],
    suggestionHashes: {},
  };

  const lang = () => (document.documentElement.lang || "tr").toLowerCase().startsWith("en") ? "en" : "tr";
  const label = (tr, en) => (lang() === "en" ? en : tr);
  const $ = (id) => document.getElementById(id);

  function selectedShotId() {
    const card = document.querySelector("#cinema-shots .cinema-shot.is-selected, .cinema-shot.is-selected");
    return card?.dataset?.id || "";
  }

  function libChapters() {
    const names = [];
    document.querySelectorAll("#cinema-shots .cinema-shot, .cinema-shot").forEach((card) => {
      const name = String(card.dataset?.chapter || card.getAttribute("data-chapter") || "").trim();
      if (name && !names.includes(name)) names.push(name);
    });
    return names;
  }

  async function refreshDurationChapters() {
    const chapterSelect = $("director-duration-chapter");
    if (!chapterSelect) return;
    const lib = await fetch("/api/cinema").then((response) => response.json()).catch(() => ({}));
    const chapters = [];
    for (const name of [...(lib.chapters || []), ...(lib.shots || []).map((shot) => shot.chapter)]) {
      const labelText = String(name || "").trim();
      if (labelText && !chapters.includes(labelText)) chapters.push(labelText);
    }
    const previous = chapterSelect.value;
    chapterSelect.innerHTML = chapters.map((name) => `<option value="${name}">${name}</option>`).join("");
    if (chapters.includes(previous)) chapterSelect.value = previous;
  }

  function activeWorkspace() {
    const on = document.querySelector("[data-ws].on, [data-ws][aria-selected='true']");
    return on?.dataset?.ws || "scene";
  }

  function activeModule() {
    return activeWorkspace() === "director" ? "director" : "scene";
  }

  function supportedWorkspace() {
    const ws = activeWorkspace();
    return ws === "scene" || ws === "director";
  }

  function ensureProviderOptions() {
    for (const id of ["llm-provider", "llm-provider-settings"]) {
      const select = $(id);
      if (!select || select.querySelector('option[value="embedded"]')) continue;
      const option = document.createElement("option");
      option.value = "embedded";
      option.textContent = label("Gömülü GGUF (yerel)", "Embedded GGUF (local)");
      select.insertBefore(option, select.firstChild);
    }
  }

  function ensureDialog() {
    if ($("director-plan-dialog")) return;
    const dialog = document.createElement("div");
    dialog.id = "director-plan-dialog";
    dialog.className = "director-plan-dialog hidden";
    dialog.innerHTML = `
      <div class="director-stage-label" id="director-plan-stage"></div>
      <p class="muted" id="director-plan-last"></p>
      <div class="director-plan-diff">
        <label><span data-local="source"></span><textarea id="director-plan-source" readonly></textarea></label>
        <label><span data-local="plan"></span><textarea id="director-plan-edit"></textarea></label>
      </div>
      <label><span data-local="compiled"></span><textarea id="director-plan-compiled" readonly></textarea></label>
      <p id="director-plan-conflicts" class="muted" hidden></p>
      <p id="director-plan-shots"></p>
      <div class="row-btns">
        <button type="button" class="cta" id="director-plan-apply"></button>
        <button type="button" class="btn-secondary" id="director-plan-cancel"></button>
        <button type="button" class="btn-ghost" id="director-plan-undo"></button>
      </div>`;
    document.body.appendChild(dialog);
    $("director-plan-apply")?.addEventListener("click", () => void applyPreview());
    $("director-plan-cancel")?.addEventListener("click", () => void cancelPreview());
    $("director-plan-undo")?.addEventListener("click", () => void undoPreview());
  }

  function refreshDialogLabels() {
    const dialog = $("director-plan-dialog");
    if (!dialog) return;
    const set = (key, tr, en) => {
      const node = dialog.querySelector(`[data-local="${key}"]`);
      if (node) node.textContent = label(tr, en);
    };
    set("source", "Kaynak", "Source");
    set("plan", "Plan", "Plan");
    set("compiled", "Derlenen H3", "Compiled H3");
    if ($("director-plan-apply")) $("director-plan-apply").textContent = label("Uygula", "Apply");
    if ($("director-plan-cancel")) $("director-plan-cancel").textContent = label("Vazgeç", "Cancel");
    if ($("director-plan-undo")) $("director-plan-undo").textContent = label("Geri al", "Undo");
  }

  function showStage(text) {
    ensureDialog();
    refreshDialogLabels();
    const dialog = $("director-plan-dialog");
    dialog?.classList.remove("hidden");
    if ($("director-plan-stage")) $("director-plan-stage").textContent = text;
  }

  function renderPreview(preview) {
    state.preview = preview;
    ensureDialog();
    refreshDialogLabels();
    $("director-plan-dialog")?.classList.remove("hidden");
    if ($("director-plan-stage")) $("director-plan-stage").textContent = label("Onay bekleniyor", "Awaiting approval");
    if ($("director-plan-source")) $("director-plan-source").value = preview.source_text || preview.diff?.before || "";
    if ($("director-plan-edit")) $("director-plan-edit").value = JSON.stringify(preview.plan || preview.ops || preview.sections || preview, null, 2);
    if ($("director-plan-compiled")) $("director-plan-compiled").value = preview.compiled || preview.diff?.after || "";
    const conflictNode = $("director-plan-conflicts");
    if (conflictNode) {
      const conflicts = preview.motion_conflicts || [];
      conflictNode.hidden = !conflicts.length;
      conflictNode.textContent = conflicts.length
        ? ((window.t && window.t("director.motionConflict")) || "Hareket çelişkisi") + ": " + conflicts.join(" ")
        : "";
    }
    if ($("director-plan-shots")) {
      const shots = (preview.affected_shots || []).join(", ");
      $("director-plan-shots").textContent = label("Etkilenen çekimler: ", "Affected shots: ") + (shots || "—");
    }
    if ($("director-plan-last")) {
      $("director-plan-last").textContent = label("Son işlem: ", "Last action: ") + state.lastTask;
    }
    const box = $("director-plan-suggestions");
    if (box) box.innerHTML = "";
  }

  function currentShotText(shotId) {
    if (!shotId) return $("prompt")?.value || "";
    const card = document.querySelector(`.cinema-shot[data-id="${shotId}"], .dir-plan-shot[data-id="${shotId}"]`);
    return card?.querySelector("textarea")?.value || card?.textContent || "";
  }

  function renderConsistency(report) {
    state.preview = { consistency: true, source_text: $("prompt")?.value || "" };
    state.suggestions = report.suggestions || [];
    state.suggestionHashes = Object.fromEntries(state.suggestions.map((item) => [item.id, item.text_hash]));
    state.suggestionPrompt = $("prompt")?.value || "";
    ensureDialog();
    refreshDialogLabels();
    $("director-plan-dialog")?.classList.remove("hidden");
    if ($("director-plan-stage")) $("director-plan-stage").textContent = label("Onay bekleniyor", "Awaiting approval");
    if ($("director-plan-source")) $("director-plan-source").value = $("prompt")?.value || "";
    if ($("director-plan-edit")) {
      $("director-plan-edit").value = JSON.stringify({
        errors: report.errors || [],
        warnings: report.warnings || [],
      }, null, 2);
    }
    if ($("director-plan-compiled")) $("director-plan-compiled").value = "";
    if ($("director-plan-shots")) {
      $("director-plan-shots").textContent = label("Kurallar model olmadan çalışır.", "Rules run without a model.");
    }
    let box = $("director-plan-suggestions");
    if (!box) {
      box = document.createElement("div");
      box.id = "director-plan-suggestions";
      $("director-plan-dialog")?.appendChild(box);
    }
    box.innerHTML = state.suggestions.map((item) => `
      <div class="director-suggestion" data-suggestion="${item.id}">
        <p><strong>${item.shot_id || "—"}</strong> · ${item.reason || ""}</p>
        <p class="muted">${label("Önerilen fark", "Proposed diff")}: ${JSON.stringify(item.diff || {})}</p>
        <div class="row-btns">
          <button type="button" data-apply-suggestion="${item.id}">${label("Uygula", "Apply")}</button>
          <button type="button" data-ignore-suggestion="${item.id}">${label("Yoksay", "Ignore")}</button>
        </div>
      </div>`).join("");
    box.querySelectorAll("[data-ignore-suggestion]").forEach((button) => {
      button.addEventListener("click", () => {
        button.closest(".director-suggestion")?.remove();
      });
    });
    box.querySelectorAll("[data-apply-suggestion]").forEach((button) => {
      button.addEventListener("click", () => void applySuggestion(button.dataset.applySuggestion));
    });
  }

  function invalidateSuggestions() {
    const box = $("director-plan-suggestions");
    if (!box || !state.suggestions.length) return;
    if (($("prompt")?.value || "") === (state.suggestionPrompt || "")) return;
    box.innerHTML = `<p>${label("Metin değişti; eski öneriler geçersiz.", "The text changed; old suggestions are invalid.")}</p>`;
    state.suggestions = [];
  }

  async function applySuggestion(id) {
    const item = state.suggestions.find((entry) => entry.id === id);
    if (!item) return;
    await runTask("camera");
  }

  async function post(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || data.error || response.statusText);
    return data;
  }

  async function runTask(task) {
    if (!supportedWorkspace()) {
      showStage(label("Bu sekmede yalnız desteklenen işlemler gösterilir.", "Only supported actions are shown on this tab."));
      return;
    }
    state.lastTask = task;
    localStorage.setItem("h3-rewrite-task", task);
    const module = activeModule();
    const shotId = module === "director" ? selectedShotId() : "";
    const selectedText = shotId ? currentShotText(shotId) : "";
    const prompt = module === "scene"
      ? ($("prompt")?.value || "").trim()
      : (($("director-msg")?.value || "").trim() || selectedText || ($("prompt")?.value || "").trim());
    showStage(label("Sahne inceleniyor", "Reviewing the scene"));
    try {
      if (task === "consistency") {
        const report = await post("/api/director/consistency", {});
        renderConsistency(report);
        return;
      }
      showStage(label("Plan doğrulanıyor", "Validating the plan"));
      const preview = await post("/api/director/plan/preview", {
        prompt,
        task,
        shot_id: shotId,
        module,
        language: lang(),
      });
      if (preview.ok === false) throw new Error((preview.errors || [preview.error]).join(", "));
      renderPreview(preview);
    } catch (error) {
      const message = String(error.message || error);
      showStage(message);
      if (/GPU|video job|Waiting|bek/i.test(message)) showGpuChoice(message);
    }
  }

  function showGpuChoice(message) {
    const dialog = $("director-plan-dialog");
    if (!dialog) return;
    let row = $("director-gpu-choice");
    if (!row) {
      row = document.createElement("div");
      row.id = "director-gpu-choice";
      row.className = "row-btns";
      dialog.appendChild(row);
    }
    row.innerHTML = `
      <button type="button" id="director-gpu-wait">${label("Bekle", "Wait")}</button>
      <button type="button" id="director-gpu-cancel">${label("İptal", "Cancel")}</button>
      <button type="button" id="director-gpu-cpu">${label("CPU kullan", "Use CPU")}</button>`;
    $("director-gpu-wait")?.addEventListener("click", () => void post("/api/llm/settings", { embedded_wait: true }).then(() => runTask(state.lastTask)));
    $("director-gpu-cancel")?.addEventListener("click", () => void post("/api/llm/embedded/cancel", {}));
    $("director-gpu-cpu")?.addEventListener("click", () => void post("/api/llm/settings", { embedded_device: "cpu" }).then(() => runTask(state.lastTask)));
    if ($("director-plan-stage")) $("director-plan-stage").textContent = message;
  }

  async function applyPreview() {
    if (state.applying || !state.preview || state.preview.consistency) return;
    state.applying = true;
    try {
      if (state.preview.ops) {
        await post("/api/director/ops/apply", {
          token: state.preview.token,
          film_id: state.preview.film_id,
          revision: state.preview.revision,
        });
      } else if (state.preview.sections) {
        let confirmScope = false;
        if (state.preview.scope_change) {
          const affected = (state.preview.affected_existing_shot_ids || []).join(", ");
          confirmScope = window.confirm(label(
            `Bu plan mevcut çekimlerin iş kapsamını değiştirir: ${affected}. Onaylıyor musunuz?`,
            `This plan changes the job scope of existing shots: ${affected}. Approve?`,
          ));
          if (!confirmScope) return;
        }
        await post("/api/cinema/duration-plan/apply", {
          token: state.preview.token,
          film_id: state.preview.film_id,
          revision: state.preview.revision,
          scope: state.preview.scope,
          confirm_scope_change: confirmScope || !state.preview.scope_change,
        });
      } else if (state.preview.affected_shots && state.preview.affected_shots[0]) {
        await post("/api/director/plan/apply", {
          token: state.preview.token,
          film_id: state.preview.film_id,
          revision: state.preview.revision,
        });
      } else {
        state.sceneUndo = $("prompt")?.value || state.preview.source_text || "";
        if ($("prompt") && state.preview.compiled) $("prompt").value = state.preview.compiled;
        if (state.preview.token) await post("/api/director/plan/cancel", { token: state.preview.token }).catch(() => ({}));
      }
      $("director-plan-dialog")?.classList.add("hidden");
    } catch (error) {
      showStage(String(error.message || error));
    } finally {
      state.applying = false;
    }
  }

  async function cancelPreview() {
    if (state.preview?.token) {
      await post("/api/director/plan/cancel", { token: state.preview.token }).catch(() => ({}));
    }
    $("director-plan-dialog")?.classList.add("hidden");
  }

  async function undoPreview() {
    if (state.sceneUndo != null && $("prompt")) {
      $("prompt").value = state.sceneUndo;
      state.sceneUndo = null;
    } else {
      await post("/api/director/plan/undo", {});
    }
    $("director-plan-dialog")?.classList.add("hidden");
  }

  function openTaskMenu(anchor) {
    let menu = $("rewrite-task-menu");
    if (!menu) {
      menu = document.createElement("div");
      menu.id = "rewrite-task-menu";
      menu.className = "rewrite-task-menu";
      document.body.appendChild(menu);
    }
    const rect = anchor.getBoundingClientRect();
    menu.style.left = `${rect.left}px`;
    menu.style.top = `${rect.bottom + 4}px`;
    const tasks = supportedWorkspace()
      ? TASKS
      : TASKS.filter(([id]) => id === "consistency");
    menu.innerHTML = tasks.map(([id, tr, en]) => `<button type="button" data-task="${id}">${label(tr, en)}</button>`).join("")
      + `<p class="muted">${label("Son işlem: ", "Last action: ")}${state.lastTask}</p>`;
    menu.classList.remove("hidden");
    menu.querySelectorAll("button").forEach((item) => {
      item.addEventListener("click", () => {
        menu.classList.add("hidden");
        void runTask(item.dataset.task);
      });
    });
  }

  function bindRewrite() {
    const buttons = [$("btn-prompt-rewrite"), $("btn-plan-rewrite"), $("btn-rewrite-brief")].filter(Boolean);
    for (const btn of buttons) {
      if (btn.dataset.phase9 === "1") continue;
      btn.dataset.phase9 = "1";
      btn.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopImmediatePropagation();
        openTaskMenu(btn);
      }, true);
    }
  }

  function ensureDirectorOps() {
    const host = $("director-input");
    if (!host || $("director-ops-panel")) return;
    const panel = document.createElement("div");
    panel.id = "director-ops-panel";
    panel.className = "director-local-panel";
    panel.innerHTML = `
      <label><span id="director-ops-label"></span>
        <textarea id="director-ops-request" rows="2"></textarea>
      </label>
      <div class="row-btns">
        <button type="button" class="btn-secondary" id="director-ops-preview"></button>
        <button type="button" class="btn-secondary" id="director-consistency"></button>
        <button type="button" class="btn-secondary" id="director-duration-plan"></button>
      </div>
      <label><span id="director-duration-label"></span>
        <input id="director-duration-seconds" type="number" min="1" step="1" />
      </label>
      <label><span id="director-duration-source-label"></span>
        <select id="director-duration-source">
          <option value="scene"></option>
          <option value="plan"></option>
          <option value="template"></option>
        </select>
      </label>
      <label><span id="director-duration-scope-label"></span>
        <select id="director-duration-scope">
          <option value="append"></option>
          <option value="replace_selected"></option>
        </select>
      </label>
      <label><span id="director-duration-chapter-label"></span>
        <select id="director-duration-chapter"></select>
      </label>
      <p class="muted" id="director-ops-supported"></p>`;
    const paintOps = () => {
      if ($("director-ops-label")) $("director-ops-label").textContent = label("Yönetmen işlemi", "Director operation");
      if ($("director-ops-request")) $("director-ops-request").placeholder = label("Üçüncü çekimi alçak açıdan başlat.", "Start the third shot from a low angle.");
      if ($("director-ops-preview")) $("director-ops-preview").textContent = label("İşlemi incele", "Review operation");
      if ($("director-consistency")) $("director-consistency").textContent = label("Tutarlılık", "Consistency");
      if ($("director-duration-plan")) $("director-duration-plan").textContent = label("Süre planını incele", "Review duration plan");
      if ($("director-duration-label")) $("director-duration-label").textContent = label("Hedef süre (sn)", "Target duration (s)");
      if ($("director-duration-source-label")) $("director-duration-source-label").textContent = label("Kaynak", "Source");
      if ($("director-duration-scope-label")) $("director-duration-scope-label").textContent = label("Kapsam", "Scope");
      if ($("director-duration-chapter-label")) $("director-duration-chapter-label").textContent = label("Hedef bölüm", "Target chapter");
      const source = $("director-duration-source");
      if (source) {
        source.options[0].textContent = label("Sahne anlatımı", "Scene narration");
        source.options[1].textContent = label("Seçili plan", "Selected plan");
        source.options[2].textContent = label("Sınırlı zaman şablonu", "Limited time template");
      }
      const scope = $("director-duration-scope");
      if (scope) {
        scope.options[0].textContent = label("Mevcut plana ekle", "Append to the current plan");
        scope.options[1].textContent = label("Seçili alanı değiştir", "Change the selected area");
      }
      const chapterSelect = $("director-duration-chapter");
      if (chapterSelect) {
        const chapters = [];
        for (const name of libChapters()) {
          if (name && !chapters.includes(name)) chapters.push(name);
        }
        const previous = chapterSelect.value;
        chapterSelect.innerHTML = chapters.map((name) => `<option value="${name}">${name}</option>`).join("");
        if (chapters.includes(previous)) chapterSelect.value = previous;
        void refreshDurationChapters();
      }
      if ($("director-ops-supported")) $("director-ops-supported").textContent = label(
        "Modelsiz ayrıştırıcı: kamera, bağlı bölme, mod ve koruma. Sayı, yazılı sıra, seçili çekim ve bölüm kapsamı.",
        "Parser without a model: camera, linked split, mode, and protection. Numbers, written order, the selected shot, and section scope.",
      );
    };
    paintOps();
    document.addEventListener("h3-lang", paintOps);
    host.parentElement?.insertBefore(panel, host);
    $("director-ops-preview")?.addEventListener("click", () => void previewOps());
    $("director-consistency")?.addEventListener("click", () => void runTask("consistency"));
    $("director-duration-plan")?.addEventListener("click", () => void previewDuration());
  }

  async function previewOps() {
    showStage(label("Sahne inceleniyor", "Reviewing the scene"));
    const preview = await post("/api/director/ops/preview", {
      request: $("director-ops-request")?.value || "",
      selected_shot_id: selectedShotId(),
    });
    renderPreview({
      ...preview,
      source_text: $("director-ops-request")?.value || "",
      plan: preview.ops,
      compiled: JSON.stringify({
        jobs: preview.job_scope,
        errors: preview.errors,
        question: preview.question || "",
        protected: preview.protected_shot_ids || [],
        supported: preview.supported_commands || [],
      }, null, 2),
      affected_shots: (preview.ops || []).map((item) => item.shot_id),
    });
  }

  async function previewDuration() {
    const lib = await fetch("/api/cinema").then((response) => response.json());
    const filmSeconds = Number($("director-duration-seconds")?.value || 0);
    const source = $("director-duration-source")?.value || (lib.shots?.length ? "plan" : "scene");
    const scope = $("director-duration-scope")?.value || "append";
    const selected = selectedShotId();
    const plan = await post("/api/cinema/duration-plan", {
      film_id: lib.film_id || "",
      film_seconds: filmSeconds || undefined,
      clip_seconds: Number($("cinema-duration")?.value || lib.duration || 0) || undefined,
      quality: lib.quality,
      grouping: lib.continuum_grouping,
      source,
      story: source === "scene" ? (lib.script || $("prompt")?.value || "") : "",
      scope,
      selected_shot_ids: scope === "replace_selected" && selected ? [selected] : [],
      target_chapter: $("director-duration-chapter")?.value || "",
      hardware_known: false,
    });
    const sourceLabel = source === "scene"
      ? label("Kaynak: sahne anlatımı", "Source: scene narration")
      : source === "plan"
        ? label("Kaynak: seçili plan", "Source: selected plan")
        : label("Kaynak: sınırlı zaman şablonu", "Source: limited time template");
    renderPreview({
      ...plan,
      source_text: `${sourceLabel}. ${plan.scope_label || ""}`.trim(),
      plan: plan.sections,
      compiled: JSON.stringify({
        total: plan.total_seconds,
        remainder: plan.remainder_seconds,
        jobs: plan.job_count,
        linked: plan.linked_groups,
        references: plan.references || [],
        continuum_scene_ids: plan.continuum_scene_ids || plan.jobs,
        warnings: plan.warnings,
        scope: plan.scope_label || plan.scope,
        target_chapter: plan.target_chapter || "",
        piece_seconds: plan.piece_seconds,
        job_seconds: plan.job_seconds,
        total_seconds: plan.total_seconds,
        affected_existing_shot_ids: plan.affected_existing_shot_ids || [],
        hardware_certain: plan.hardware_certain,
        story_analyzed: plan.story_analyzed,
      }, null, 2),
      affected_shots: (plan.sections || []).map((item) => item.id),
    });
  }

  async function refreshEmbedded() {
    const host = $("embedded-model-panel");
    if (!host) return;
    const data = await fetch("/api/llm/embedded").then((response) => response.json()).catch(() => null);
    if (!data) return;
    const rows = (data.models || []).map((model) => `
      <div class="embedded-model-row" data-model="${model.id}">
        <span>${model.label}</span>
        <span>${model.installed ? label("kurulu", "installed") : model.corrupt ? label("bozuk", "corrupt") : label("eksik", "missing")}</span>
        <span>${model.bytes ? model.bytes : (model.approx_gb || "")}</span>
        <button type="button" data-download="${model.id}">${label("İndir", "Download")}</button>
      </div>`).join("");
    const candidates = (data.candidates || []).map((item) => `<li>${item.name} — ${label("doğrulanmadı", "unverified")}</li>`).join("");
    const progress = data.download || {};
    const progressText = progress.total
      ? `${progress.bytes || 0} / ${progress.total}`
      : (progress.bytes ? String(progress.bytes) : "");
    host.innerHTML = `
      <label>${label("Model", "Model")}
        <select id="embedded-model-select">${(data.models || []).map((model) => `<option value="${model.id}" ${model.id === data.selected ? "selected" : ""}>${model.label}</option>`).join("")}</select>
      </label>
      <label>${label("Cihaz", "Device")}
        <select id="embedded-device-select">
          <option value="gpu" ${data.device === "cpu" ? "" : "selected"}>GPU</option>
          <option value="cpu" ${data.device === "cpu" ? "selected" : ""}>CPU</option>
        </select>
      </label>
      <label><input type="checkbox" id="embedded-wait-select" ${data.wait ? "checked" : ""}/> ${label("Video işi bitene kadar bekle", "Wait until the video job finishes")}</label>
      <p>${label("Cihaz", "Device")}: ${data.device || "gpu"} · ${data.loaded ? label("bellekte", "loaded") : label("bellekte değil", "not loaded")}</p>
      ${rows}
      <p class="muted">${label("İndirme", "Download")}: ${progress.state || "idle"} ${progress.detail || ""} ${progressText}</p>
      <div class="row-btns">
        <button type="button" id="embedded-cancel">${label("İptal", "Cancel")}</button>
        <button type="button" id="embedded-retry">${label("Tekrar dene", "Retry")}</button>
        <button type="button" id="embedded-test">${label("Bağlantıyı test et", "Test connection")}</button>
        <button type="button" id="embedded-unload">${label("Bellekten kaldır", "Unload")}</button>
      </div>
      <p class="muted">${label("Adaylar kurulum listesi değildir.", "Candidates are not an install list.")}</p>
      <ul>${candidates}</ul>`;
    host.querySelectorAll("[data-download]").forEach((button) => {
      button.addEventListener("click", () => void post("/api/llm/embedded/download", { model_id: button.dataset.download }).then(refreshEmbedded).catch((error) => {
        host.insertAdjacentHTML("beforeend", `<p>${error.message}</p>`);
      }));
    });
    $("embedded-cancel")?.addEventListener("click", () => void post("/api/llm/embedded/cancel", {}).then(refreshEmbedded));
    $("embedded-retry")?.addEventListener("click", () => void post("/api/llm/embedded/retry", { model_id: data.selected }).then(refreshEmbedded).catch((error) => {
      host.insertAdjacentHTML("beforeend", `<p>${error.message}</p>`);
    }));
    $("embedded-test")?.addEventListener("click", () => void post("/api/llm/embedded/test", { model_id: data.selected }).then((result) => {
      host.insertAdjacentHTML("beforeend", `<p>${result.detail || ""}</p>`);
    }));
    $("embedded-unload")?.addEventListener("click", () => void post("/api/llm/embedded/unload", {}).then(refreshEmbedded));
    $("embedded-model-select")?.addEventListener("change", (event) => {
      void post("/api/llm/settings", { embedded_model: event.target.value }).then(refreshEmbedded);
    });
    $("embedded-device-select")?.addEventListener("change", (event) => {
      void post("/api/llm/settings", { embedded_device: event.target.value }).then(refreshEmbedded);
    });
    $("embedded-wait-select")?.addEventListener("change", (event) => {
      void post("/api/llm/settings", { embedded_wait: event.target.checked }).then(refreshEmbedded);
    });
    if ((progress.state === "running" || progress.state === "cancelling") && !host.dataset.polling) {
      host.dataset.polling = "1";
      setTimeout(() => {
        host.dataset.polling = "";
        void refreshEmbedded();
      }, 800);
    }
  }

  function ensureEmbeddedPanel() {
    const anchor = $("llm-provider-settings");
    if (!anchor || $("embedded-model-panel")) return;
    const panel = document.createElement("div");
    panel.id = "embedded-model-panel";
    panel.className = "director-local-panel";
    anchor.closest("label")?.after(panel);
    void refreshEmbedded();
  }

  function boot() {
    ensureProviderOptions();
    ensureDialog();
    bindRewrite();
    ensureDirectorOps();
    ensureEmbeddedPanel();
    $("prompt")?.addEventListener("input", invalidateSuggestions);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
