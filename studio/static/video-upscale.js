(() => {
  const $ = (id) => document.getElementById(id);
  const t = (key) => (typeof window.t === 'function' ? window.t(key) : key);
  let clip = null;
  let catalog = null;

  function syncButton() {
    const button = $('btn-video-upscale');
    if (!button) return;
    button.disabled = !clip?.id;
    button.title = clip?.id ? t('upscale.hint') : t('upscale.needClip');
  }

  async function loadCatalog() {
    const response = await fetch('/api/upscale/catalog', { cache: 'no-store' });
    if (!response.ok) throw Error(String(response.status));
    catalog = await response.json();
    return catalog;
  }

  async function postJson(url, body) {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw Error(window.h3ErrDetail?.(data) || data.detail?.detail || data.detail || String(response.status));
    }
    return data;
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function openSettingsUpscale() {
    $('btn-settings')?.click();
    const tab = $('settings-tab-weights');
    if (tab) tab.click();
    setTimeout(() => {
      const host = $('model-downloads');
      const details = [...(host?.querySelectorAll('details[data-group]') || [])]
        .find((node) => node.dataset.group === 'upscale');
      if (details) details.open = true;
      details?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 250);
  }

  async function openModal() {
    if (!clip?.id) return;
    const id = clip.id;
    let busy = false;
    let downloading = false;
    let selected = null;
    let runToken = 0;
    const modal = document.createElement('dialog');
    modal.className = 'video-upscale-dialog';
    modal.innerHTML = `<form method="dialog">
      <h3>${t('upscale.title')}</h3>
      <p class="muted">${t('upscale.intro')}</p>
      <div class="vu-tiers" role="radiogroup" aria-label="${t('upscale.quality')}"></div>
      <p class="muted vu-note"></p>
      <p role="status" class="vu-status"></p>
      <div class="row-btns">
        <button type="button" class="btn-ghost vu-models">${t('upscale.models')}</button>
        <button class="btn-secondary">${t('upscale.cancel')}</button>
      </div>
    </form>`;
    document.body.appendChild(modal);
    const tiers = modal.querySelector('.vu-tiers');
    const note = modal.querySelector('.vu-note');
    const status = modal.querySelector('.vu-status');
    const modelsButton = modal.querySelector('.vu-models');

    function currentQuality() {
      return (catalog?.qualities || []).find((item) => item.id === selected) || null;
    }

    function renderTiers() {
      const qualities = catalog?.qualities || [];
      tiers.replaceChildren();
      qualities.forEach((item) => {
        const en = window.h3Lang?.() !== 'tr';
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'vu-tier' + (selected === item.id ? ' on' : '') + (item.ready ? '' : ' missing');
        btn.setAttribute('role', 'radio');
        btn.setAttribute('aria-checked', selected === item.id ? 'true' : 'false');
        btn.disabled = busy || downloading;
        let state = t('upscale.tapToStart');
        if (selected === item.id && downloading) state = t('upscale.downloading');
        else if (selected === item.id && busy) state = t('upscale.working');
        else if (!item.ready) state = t('upscale.willDownload');
        else if (item.ready) state = t('upscale.ready');
        btn.innerHTML = `<strong>${en ? item.label_en : item.label_tr}</strong>
          <span>${en ? item.note_en : item.note_tr}</span>
          <em>${state}</em>`;
        btn.onclick = () => startQuality(item.id);
        tiers.appendChild(btn);
      });
      const current = currentQuality();
      note.textContent = current
        ? (window.h3Lang?.() !== 'tr' ? current.note_en : current.note_tr)
        : t('upscale.pickHint');
    }

    async function ensureModels(qualityId, token) {
      await loadCatalog();
      const current = (catalog?.qualities || []).find((item) => item.id === qualityId);
      if (!current) throw Error(t('upscale.failed'));
      if (current.ready) return current;
      const packIds = current.missing_pack_ids || [];
      if (!packIds.length) return current;
      downloading = true;
      renderTiers();
      status.textContent = t('upscale.downloading');
      await postJson('/api/models/downloads/install', { ids: packIds });
      while (token === runToken && modal.open) {
        await sleep(1500);
        if (token !== runToken || !modal.open) return null;
        const state = await fetch('/api/models/downloads', { cache: 'no-store' }).then((r) => {
          if (!r.ok) throw Error(String(r.status));
          return r.json();
        });
        const tracked = state.items.filter((item) => packIds.includes(item.id));
        const active = tracked.find((item) => item.active);
        const errored = tracked.find((item) => item.error && !item.installed);
        if (errored) throw Error(errored.error || t('upscale.downloadFailed'));
        if (active) {
          const pct = Number(active.progress) || 0;
          status.textContent = t('upscale.downloadingPct').replace('{pct}', String(Math.round(pct)));
        } else if (!state.busy || tracked.every((item) => item.installed)) {
          break;
        } else {
          status.textContent = t('upscale.downloading');
        }
      }
      if (token !== runToken || !modal.open) return null;
      await loadCatalog();
      window.dispatchEvent(new Event('h3-model-files-changed'));
      const ready = (catalog?.qualities || []).find((item) => item.id === qualityId);
      if (!ready?.ready) throw Error(t('upscale.downloadFailed'));
      downloading = false;
      status.textContent = t('upscale.downloadDone');
      renderTiers();
      return ready;
    }

    async function queueUpscale(qualityId) {
      status.textContent = t('upscale.working');
      const response = await fetch(`/api/clips/${encodeURIComponent(id)}/upscale`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ quality: qualityId }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = data.detail;
        throw Error(window.h3ErrDetail?.(data) || detail?.detail || detail || t('upscale.failed'));
      }
      status.textContent = t('upscale.queued');
      await window.h3RefreshJobs?.();
      modal.close();
    }

    async function startQuality(qualityId) {
      if (busy || downloading) return;
      selected = qualityId;
      const token = ++runToken;
      busy = true;
      downloading = false;
      renderTiers();
      try {
        status.textContent = t('upscale.preparing');
        const ready = await ensureModels(qualityId, token);
        if (token !== runToken || !modal.open || !ready) return;
        downloading = false;
        await queueUpscale(qualityId);
      } catch (error) {
        if (token !== runToken) return;
        status.textContent = error.message || t('upscale.failed');
      } finally {
        if (token === runToken) {
          busy = false;
          downloading = false;
          renderTiers();
        }
      }
    }

    try {
      status.textContent = t('upscale.loading');
      await loadCatalog();
      status.textContent = t('upscale.pickHint');
      renderTiers();
    } catch (error) {
      status.textContent = error.message || t('upscale.failed');
    }

    modelsButton.onclick = () => {
      modal.close();
      openSettingsUpscale();
    };

    modal.onclose = () => {
      runToken += 1;
      modal.remove();
    };
    modal.showModal();
  }

  document.addEventListener('h3-player-clip', (e) => { clip = e.detail; syncButton(); });
  document.addEventListener('h3-lang', syncButton);
  function bind() {
    const button = $('btn-video-upscale');
    if (button) button.onclick = openModal;
    syncButton();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind);
  else bind();
})();
