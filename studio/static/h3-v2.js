/* H3 Studio V2 chrome. Moves existing nodes; it does not create a second app. */
(() => {
  const CLASSIC = ['modern', 'old-school', 'studio', 'soft', 'editorial'];
  const homes = new Map();
  let zoom = 18;
  let zoomLocked = false;
  try {
    const savedZoom = Number(localStorage.getItem('h3-v2-zoom'));
    if (Number.isFinite(savedZoom) && savedZoom > 0) { zoom = savedZoom; zoomLocked = true; }
  } catch (e) {}
  window.H3V2Zoom = zoom;
  let inspectorTab = 'summary';
  let bound = false;
  let density = 'simple';
  try { density = localStorage.getItem('h3-v2-density') === 'expert' ? 'expert' : 'simple'; } catch (e) {}

  const style = () => document.documentElement.dataset.uiStyle || 'modern';
  const v2 = () => style() === 'h3-v2';
  const t = (key, fallback) => (window.t && window.t(key)) || fallback;

  function remember(node) {
    if (!node || homes.has(node)) return;
    homes.set(node, { parent: node.parentNode, next: node.nextSibling });
  }
  function restore(node) {
    const home = homes.get(node);
    if (!home || !home.parent) return;
    if (node.parentNode !== home.parent) home.parent.insertBefore(node, home.next && home.next.parentNode === home.parent ? home.next : null);
  }
  function move(node, parent) {
    if (!node || !parent) return;
    remember(node);
    if (node.parentNode !== parent) parent.append(node);
  }

  const KEEP = ['btn-roadmap', 'btn-gallery', 'sys-toggle', 'btn-settings', 'btn-workflow-guide'];
  const MENU_ORDER = ['btn-roadmap', 'lang-switch', 'btn-gallery', 'ws-prompts', 'sys-toggle', 'btn-settings', 'btn-support', 'btn-workflow-guide', 'comfy-pill'];

  function shortNav(el) {
    const tr = document.documentElement.lang === 'tr';
    if (el.id === 'btn-roadmap') return t('ui.navRoadmapShort', tr ? 'Yol' : 'Map');
    if (el.id === 'btn-workflow-guide') return t('ui.navGuideShort', tr ? 'Rehber' : 'Guide');
    return '';
  }

  function fitKeep(narrow) {
    document.documentElement.classList.toggle('nav-keep-fit', narrow);
    document.body.classList.toggle('nav-keep-fit', narrow);
    ['btn-roadmap', 'btn-workflow-guide'].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      const short = shortNav(el);
      const shown = (el.textContent || '').trim();
      if (narrow) {
        if (shown && shown !== short) el.dataset.navFull = shown;
        const full = el.dataset.navFull || shown;
        el.dataset.navFull = full;
        el.title = full;
        el.setAttribute('aria-label', full);
        if (el.textContent !== short) el.textContent = short;
      } else if (el.dataset.navFull) {
        el.textContent = el.dataset.navFull;
        delete el.dataset.navFull;
        el.removeAttribute('title');
        el.removeAttribute('aria-label');
      }
    });
    const sys = document.getElementById('sys-toggle');
    if (sys) {
      const full = (sys.querySelector('span')?.textContent || 'Sistem performansı').trim();
      sys.title = full;
      sys.setAttribute('aria-label', full);
    }
  }

  function compactNav() {
    const narrow = window.innerWidth <= 1500 || window.innerHeight <= 820;
    document.documentElement.classList.toggle('nav-compact', narrow);
    document.body.classList.toggle('nav-compact', narrow);
    const menu = document.querySelector('.topbar .menu');
    if (!menu) return;
    let more = document.getElementById('nav-overflow');
    if (!more) {
      more = document.createElement('div');
      more.id = 'nav-overflow';
      more.className = 'nav-overflow';
      more.innerHTML = `<button type="button" class="menu-btn" id="nav-overflow-btn" aria-expanded="false" aria-haspopup="true">${t('ui.navMore', 'Diğer')}</button><div class="nav-overflow-pop" id="nav-overflow-pop" hidden></div>`;
      menu.append(more);
      more.querySelector('#nav-overflow-btn').addEventListener('click', () => {
        const pop = document.getElementById('nav-overflow-pop');
        const open = pop.hidden;
        pop.hidden = !open;
        more.querySelector('#nav-overflow-btn').setAttribute('aria-expanded', open ? 'true' : 'false');
      });
      more.querySelector('#nav-overflow-pop').addEventListener('click', () => {
        const pop = document.getElementById('nav-overflow-pop');
        pop.hidden = true;
        more.querySelector('#nav-overflow-btn').setAttribute('aria-expanded', 'false');
      });
    }
    const pop = document.getElementById('nav-overflow-pop');
    const parked = [...pop.querySelectorAll(':scope > .menu-btn, :scope > .comfy-pill')];
    parked.forEach((el) => {
      el.classList.remove('nav-overflow-item');
      menu.insertBefore(el, more);
    });
    MENU_ORDER.forEach((id) => {
      const el = document.getElementById(id);
      if (el && el.parentNode === menu) menu.insertBefore(el, more);
    });
    const extras = [...menu.querySelectorAll(':scope > .menu-btn, :scope > .comfy-pill')].filter((el) => !KEEP.includes(el.id));
    extras.forEach((el) => {
      el.classList.toggle('nav-overflow-item', narrow);
      if (narrow) pop.append(el);
    });
    KEEP.forEach((id) => document.getElementById(id)?.classList.remove('nav-overflow-item'));
    more.hidden = !narrow;
    if (!narrow) {
      pop.hidden = true;
      more.querySelector('#nav-overflow-btn')?.setAttribute('aria-expanded', 'false');
    }
    fitKeep(narrow);
  }

  function groupSetup() {
    const bar = document.querySelector('.cinema-setup-bar .cinema-knobs');
    if (!bar || bar.dataset.v2Grouped === '1') return;
    const visual = document.createElement('details');
    visual.className = 'v2-setup-menu';
    visual.dataset.v2Kind = 'visual';
    visual.innerHTML = `<summary data-v2-label="director.v2.lookMenu">${t('director.v2.lookMenu', 'Look')}</summary>`;
    const quality = document.createElement('details');
    quality.className = 'v2-setup-menu';
    quality.dataset.v2Kind = 'quality';
    quality.innerHTML = `<summary data-v2-label="director.v2.qualityMenu">${t('director.v2.qualityMenu', 'Kalite')}</summary>`;
    const advanced = document.createElement('details');
    advanced.className = 'v2-setup-menu';
    advanced.dataset.v2Kind = 'advanced';
    advanced.innerHTML = `<summary data-v2-label="director.v2.advancedMenu">${t('director.v2.advancedMenu', 'Gelişmiş üretim')}</summary>`;
    const qualityDrop = document.getElementById('cinema-quality-drop');
    const duration = document.getElementById('cinema-duration')?.closest('label');
    const speed = document.getElementById('cinema-speed-chips');
    const steps = document.getElementById('cinema-steps')?.closest('label');
    const seed = document.getElementById('cinema-seed')?.closest('label');
    const lora = document.querySelector('.cinema-lora-row');
    const pills = document.getElementById('cinema-pills');
    const fps = document.getElementById('cinema-post-pass-chips');
    const seedLock = document.getElementById('cinema-seed-lock')?.closest('label');
    const beta57 = document.getElementById('cinema-beta57-wrap');
    const advancedToggle = document.getElementById('director-advanced-toggle');
    if (qualityDrop) move(qualityDrop, quality);
    if (speed) move(speed, quality);
    if (duration) move(duration, quality);
    if (pills) move(pills, visual);
    [steps, seed, seedLock, beta57, fps, lora, advancedToggle].forEach((node) => move(node, advanced));
    bar.append(visual, quality, advanced);
    bar.dataset.v2Grouped = '1';
    if (!document.getElementById('v2-scope-note')) {
      const note = document.createElement('p');
      note.id = 'v2-scope-note';
      note.textContent = t('director.v2.filmWide', 'Üst ayarlar filmin tamamına uygulanır.');
      bar.parentNode.insertBefore(note, bar.nextSibling);
    }
  }

  function ungroupSetup() {
    const bar = document.querySelector('.cinema-setup-bar .cinema-knobs');
    if (!bar || bar.dataset.v2Grouped !== '1') return;
    document.querySelectorAll('.v2-setup-menu').forEach((menu) => {
      [...menu.children].forEach((child) => { if (child.tagName !== 'SUMMARY') restore(child); });
      menu.remove();
    });
    document.getElementById('v2-scope-note')?.remove();
    bar.dataset.v2Grouped = '0';
  }
  function relabel() {
    document.querySelectorAll('[data-v2-label]').forEach((node) => { node.textContent = t(node.dataset.v2Label, node.textContent); });
    const note = document.getElementById('v2-scope-note');
    if (note) note.textContent = t('director.v2.filmWide', 'Üst ayarlar filmin tamamına uygulanır.');
    const more = document.getElementById('nav-overflow-btn');
    if (more) more.textContent = t('ui.navMore', 'Diğer');
  }

  function dockTimeline() {
    const panel = document.querySelector('#view-cinema .cinema-panel');
    const grid = document.querySelector('.cinema-grid.director-board');
    if (!panel || !grid) return;
    let dock = document.getElementById('v2-timeline-dock');
    if (!dock) {
      dock = document.createElement('section');
      dock.id = 'v2-timeline-dock';
      dock.innerHTML = `<div class="v2-dock-bar"><div class="v2-zoom"><button type="button" data-v2-zoom="-1" aria-label="${t('director.v2.zoomOut', 'Uzaklaştır')}">−</button><span>${t('director.v2.zoom', 'Yakınlaştır')}</span><button type="button" data-v2-zoom="1" aria-label="${t('director.v2.zoomIn', 'Yakınlaştır')}">+</button></div></div><div id="v2-ruler"><i id="v2-playhead"></i></div>`;
      grid.after(dock);
      dock.addEventListener('click', (event) => {
        const btn = event.target.closest('[data-v2-zoom]');
        if (!btn) return;
        zoom = Math.max(6, Math.min(48, zoom + Number(btn.dataset.v2Zoom) * 2));
        zoomLocked = true;
        window.H3V2Zoom = zoom;
        try { localStorage.setItem('h3-v2-zoom', String(zoom)); } catch (e) {}
        applyZoom();
        paintRuler();
      });
    }
    const bar = dock.querySelector('.v2-dock-bar');
    [document.querySelector('.director-edit-tabs'), document.getElementById('director-edit-panel'), document.getElementById('director-queue-slot')].forEach((node) => move(node, dock));
    const tabs = document.querySelector('#v2-timeline-dock .director-edit-tabs');
    if (bar && tabs && tabs.parentNode !== bar) bar.prepend(tabs);
    fitTimeline();
    paintRuler();
  }

  function cardSeconds(card) {
    return Number((card.querySelector('small')?.textContent || '5').split('s')[0]) || 5;
  }

  function applyZoom() {
    document.querySelectorAll('#v2-timeline-dock button[data-shot]').forEach((card) => {
      const width = Math.max(36, Math.round(cardSeconds(card) * zoom));
      card.style.flexBasis = width + 'px';
      card.style.width = width + 'px';
    });
  }

  function fitTimeline() {
    const strip = document.querySelector('#v2-timeline-dock .film-shot-strip');
    if (!strip) return;
    const cards = [...strip.querySelectorAll('button[data-shot]')];
    if (!cards.length) return;
    if (!zoomLocked) {
      const total = cards.reduce((sum, card) => sum + cardSeconds(card), 0) || 1;
      const gaps = Math.max(0, strip.querySelectorAll('.film-clip').length - 1) * 8;
      zoom = Math.max(6, (strip.clientWidth - gaps - 8) / total);
      window.H3V2Zoom = zoom;
    }
    applyZoom();
    strip.querySelectorAll('.film-chain-mark').forEach((mark) => {
      const next = mark.nextElementSibling;
      if (next) mark.style.left = `${next.offsetLeft}px`;
    });
  }

  function paintRuler() {
    const ruler = document.getElementById('v2-ruler');
    const strip = document.querySelector('#v2-timeline-dock .film-shot-strip');
    if (!ruler || !strip) return;
    const cards = [...strip.querySelectorAll('button[data-shot]')];
    let total = 0;
    const marks = cards.map((card) => {
      const seconds = cardSeconds(card);
      const start = total;
      total += seconds;
      return { card, start };
    });
    const head = ruler.querySelector('#v2-playhead') || document.createElement('i');
    head.id = 'v2-playhead';
    const origin = strip.getBoundingClientRect().left - ruler.getBoundingClientRect().left;
    const ticks = marks.map(({ card, start }) => {
      const tick = document.createElement('span');
      tick.style.left = `${origin + card.offsetLeft - strip.scrollLeft}px`;
      tick.textContent = `${start}s`;
      return tick;
    });
    const chapters = [];
    let lastChapter = '';
    marks.forEach(({ card }) => {
      const clip = card.closest('.film-clip');
      const mark = clip?.previousElementSibling?.classList?.contains('film-chapter-mark') ? clip.previousElementSibling : null;
      const name = mark?.textContent || '';
      if (name && name !== lastChapter) {
        const label = document.createElement('span');
        label.className = 'v2-chapter-label';
        label.style.left = `${origin + card.offsetLeft - strip.scrollLeft}px`;
        label.textContent = name;
        chapters.push(label);
        lastChapter = name;
      }
    });
    ruler.replaceChildren(head, ...ticks, ...chapters);
  }

  function undockTimeline() {
    const stage = document.getElementById('director-stage');
    [document.querySelector('.director-edit-tabs'), document.getElementById('director-edit-panel'), document.getElementById('director-queue-slot')].forEach((node) => {
      if (node && stage) restore(node);
    });
    document.getElementById('v2-timeline-dock')?.remove();
  }

  function inspector() {
    const col = document.querySelector('.cinema-script-col');
    const shots = document.getElementById('cinema-shots');
    if (!col || !shots) return;
    let bar = document.getElementById('v2-inspector');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'v2-inspector';
      bar.innerHTML = `<p id="v2-shot-scope"></p><label>${t('director.v2.scenePicker', 'Sahne')}<select id="v2-scene-picker"></select></label><div class="v2-inspector-tabs" role="tablist"></div>`;
      remember(shots);
      col.prepend(bar);
      bar.after(shots);
      bar.querySelector('#v2-scene-picker').addEventListener('change', (event) => {
        const card = document.querySelector(`#film-workspace button[data-shot="${CSS.escape(event.target.value)}"]`);
        card?.click();
      });
      bar.querySelector('.v2-inspector-tabs').addEventListener('click', (event) => {
        const btn = event.target.closest('[data-v2-tab]');
        if (!btn) return;
        inspectorTab = btn.dataset.v2Tab;
        paintInspector();
      });
    }
    paintInspector();
  }

  let painting = false;
  function paintInspector() {
    if (painting) return;
    const tabs = document.querySelector('#v2-inspector .v2-inspector-tabs');
    if (!tabs) return;
    painting = true;
    try { paintInspectorNow(tabs); } finally { setTimeout(() => { painting = false; }, 0); }
  }
  function paintInspectorNow(tabs) {
    const items = density === 'expert'
      ? [['summary', 'director.v2.tabSummary', 'Özet'], ['camera', 'director.v2.tabCamera', 'Kamera ve ışık'], ['prompt', 'director.v2.tabPrompt', 'Prompt'], ['production', 'director.v2.tabProduction', 'Üretim']]
      : [['summary', 'director.v2.tabSummary', 'Özet']];
    tabs.innerHTML = items.map(([id, key, fallback]) => `<button type="button" role="tab" data-v2-tab="${id}" aria-selected="${inspectorTab === id}">${t(key, fallback)}</button>`).join('');
    const selected = document.querySelector('#cinema-shots .cinema-shot.is-selected');
    if (selected) selected.dataset.v2Tab = density === 'simple' ? 'summary' : inspectorTab;
    placeAdvanced();
    const picker = document.getElementById('v2-scene-picker');
    const cards = [...document.querySelectorAll('#film-workspace button[data-shot]')];
    if (picker) {
      const current = cards.find((card) => card.classList.contains('selected'))?.dataset.shot || '';
      picker.innerHTML = cards.map((card) => {
        const name = card.querySelector('b')?.textContent || card.dataset.shot;
        const range = card.getAttribute('title') || '';
        return `<option value="${card.dataset.shot}" ${card.dataset.shot === current ? 'selected' : ''}>${name}${range ? ' · ' + range : ''}</option>`;
      }).join('');
    }
    const scope = document.getElementById('v2-shot-scope');
    if (scope) {
      scope.textContent = t('director.v2.shotScopeShort', 'Seçili çekim');
      scope.title = t('director.v2.shotScope', 'Sağdaki ayarlar seçili çekime aittir.');
    }
    const bar = document.getElementById('v2-inspector');
    const fresh = selected && selected.querySelector('.cinema-shot-produce');
    const col = document.querySelector('.cinema-script-col');
    let dock = document.getElementById('v2-produce-dock');
    if (col && !dock) {
      dock = document.createElement('div');
      dock.id = 'v2-produce-dock';
      dock.className = 'v2-produce-dock';
      col.append(dock);
    }
    if (fresh && dock) {
      dock.querySelectorAll('.cinema-shot-produce').forEach((btn) => btn.remove());
      dock.append(fresh);
    }
    const produce = document.querySelector('#v2-produce-dock .cinema-shot-produce');
    if (produce && selected) {
      produce.dataset.shotId = selected.dataset.id || '';
      produce.classList.add('v2-sticky-produce');
      const card = document.querySelector(`#film-workspace button[data-shot="${CSS.escape(selected.dataset.id || '')}"]`);
      const clip = card?.closest('.film-clip');
      const members = clip?.classList.contains('is-continuum') ? [...clip.querySelectorAll('button[data-shot]')] : (card ? [card] : []);
      const numbers = members.map((item) => cards.indexOf(item) + 1).filter((n) => n > 0);
      const span = numbers.length > 1
        ? String(numbers[0]).padStart(2, '0') + '–' + String(numbers[numbers.length - 1]).padStart(2, '0')
        : String(numbers[0] || 0).padStart(2, '0');
      const seconds = members.reduce((sum, item) => sum + (Number((item.querySelector('small')?.textContent || '5').split('s')[0]) || 5), 0);
      const unit = (t('sec', 'sn') || 'sn').trim();
      const label = numbers.length > 1
        ? t('director.v2.produceLinked', '{span} birlikte üret · {seconds} {unit}').replace('{span}', span).replace('{seconds}', String(seconds)).replace('{unit}', unit)
        : t('director.v2.produceOne', '{span} üret · {seconds} {unit}').replace('{span}', span).replace('{seconds}', String(seconds)).replace('{unit}', unit);
      produce.textContent = label + ' · ' + etaLabel(seconds);
    }
    paintProduceAll();
    const promptLabel = selected?.querySelector('.director-shot-edit span');
    if (promptLabel && density === 'simple') promptLabel.textContent = t('director.v2.simplePrompt', 'Bu çekimde ne oluyor?');
  }

  function draftOn() {
    return !!document.getElementById('cinema-speed-draft')?.classList.contains('on');
  }
  function estimateMinutes(seconds) {
    return Math.max(1, Math.round((Number(seconds) || 5) * (draftOn() ? 0.4 : 0.8)));
  }
  function etaLabel(seconds) {
    return t('director.v2.eta', '~{minutes} dk').replace('{minutes}', String(estimateMinutes(seconds)));
  }
  function paintProduceAll() {
    const all = document.getElementById('btn-cinema-produce');
    if (!all || !v2()) return;
    const cards = [...document.querySelectorAll('#v2-timeline-dock button[data-shot]')];
    const seconds = cards.reduce((sum, card) => sum + cardSeconds(card), 0);
    const base = t('cinema.produceAll', 'Tümünü üret');
    all.textContent = seconds ? base + ' · ' + etaLabel(seconds) : base;
  }

  function libraryMenu() {
    const stack = document.getElementById('cinema-asset-stack');
    if (!stack || document.getElementById('v2-add-menu')) return;
    const menu = document.createElement('details');
    menu.id = 'v2-add-menu';
    menu.className = 'v2-setup-menu';
    menu.innerHTML = `<summary>${t('director.v2.addMenu', 'Ekle')}</summary>
      <button type="button" data-v2-add="btn-cinema-add-char">${t('cinema.addChar', 'Karakter')}</button>
      <button type="button" data-v2-add="btn-cinema-add-creature">${t('cinema.addCreature', 'Varlık')}</button>
      <button type="button" data-v2-add="btn-cinema-add-vehicle">${t('cinema.addVehicle', 'Araç')}</button>
      <button type="button" data-v2-add="btn-cinema-add-loc">${t('cinema.addLoc', 'Mekân')}</button>`;
    stack.querySelector('.director-side-tabs')?.after(menu);
    menu.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-v2-add]');
      if (!btn) return;
      document.getElementById(btn.dataset.v2Add)?.click();
      menu.open = false;
    });
  }

  function bindPlayer() {
    if (bound) return;
    bound = true;
    const volume = document.getElementById('director-volume');
    const full = document.getElementById('director-fullscreen');
    volume?.addEventListener('input', () => {
      const video = document.getElementById('player');
      if (video) video.volume = Number(volume.value);
    });
    document.addEventListener('keydown', (event) => {
      if (!v2() || !document.body.classList.contains('ws-director')) return;
      if (event.target.closest('input, textarea, select, [contenteditable="true"]')) return;
      if (event.key === ' ' || event.code === 'Space') {
        event.preventDefault();
        document.getElementById('director-play')?.click();
      } else if (event.key === 'j' || event.key === 'J' || event.key === 'k' || event.key === 'K') {
        const cards = [...document.querySelectorAll('#v2-timeline-dock button[data-shot]')];
        const index = cards.findIndex((card) => card.classList.contains('selected'));
        const next = cards[index + (event.key.toLowerCase() === 'k' ? 1 : -1)];
        next?.click();
      }
    });
    document.addEventListener('click', (event) => {
      if (!v2() || event.target.closest('#v2-preview-tools .v2-setup-menu')) return;
      document.querySelectorAll('#v2-preview-tools .v2-setup-menu[open]').forEach((menu) => { menu.open = false; });
    });
    document.getElementById('v2-timeline-dock')?.addEventListener('dragover', (event) => event.preventDefault());
    document.addEventListener('dragover', (event) => {
      if (v2() && event.target.closest?.('#v2-timeline-dock button[data-shot]')) event.preventDefault();
    });
    document.addEventListener('drop', (event) => {
      if (!v2()) return;
      const shot = event.target.closest?.('#v2-timeline-dock button[data-shot]');
      const name = event.dataTransfer?.getData('text/v2-character');
      if (!shot || !name) return;
      event.preventDefault();
      shot.click();
      const field = document.querySelector('#cinema-shots .cinema-shot.is-selected .director-shot-prompt');
      if (!field || field.value.includes(name)) return;
      field.value = (field.value.trim() + ' ' + name).trim();
      field.dispatchEvent(new Event('input', { bubbles: true }));
      field.dispatchEvent(new Event('change', { bubbles: true }));
    });
    full?.addEventListener('click', () => {
      const stage = document.getElementById('player-stage');
      if (!stage) return;
      const current = document.fullscreenElement;
      const owned = !!(current && (current === stage || stage.contains(current)));
      const action = owned ? document.exitFullscreen?.() : stage.requestFullscreen?.();
      if (action && typeof action.catch === 'function') action.catch(() => {});
    });
    document.getElementById('player')?.addEventListener('timeupdate', () => {
      const video = document.getElementById('player');
      const head = document.getElementById('v2-playhead');
      const ruler = document.getElementById('v2-ruler');
      const card = document.querySelector('#v2-timeline-dock button[data-shot].selected');
      const strip = document.querySelector('#v2-timeline-dock .film-shot-strip');
      if (!video || !head || !ruler || !video.duration || !card || !strip) return;
      const ratio = Math.max(0, Math.min(1, video.currentTime / video.duration));
      const origin = strip.getBoundingClientRect().left - ruler.getBoundingClientRect().left;
      head.style.left = `${origin + card.offsetLeft - strip.scrollLeft + ratio * card.offsetWidth}px`;
    });
  }

  function densityToggle() {
    const header = document.querySelector('#view-cinema .cinema-panel > header');
    if (!header || document.getElementById('v2-density')) return;
    const box = document.createElement('div');
    box.id = 'v2-density';
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', t('director.v2.mode', 'Mod'));
    box.innerHTML = `<button type="button" data-v2-density="simple">${t('director.v2.simple', 'Basit')}</button><button type="button" data-v2-density="expert">${t('director.v2.expert', 'Uzman')}</button>`;
    box.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-v2-density]');
      if (!btn) return;
      density = btn.dataset.v2Density === 'expert' ? 'expert' : 'simple';
      try { localStorage.setItem('h3-v2-density', density); } catch (e) {}
      applyDensity();
      paintInspector();
      placeAdvanced();
    });
    header.append(box);
  }
  function applyDensity() {
    if (!v2()) return;
    document.documentElement.dataset.v2Mode = density;
    document.querySelectorAll('#v2-density [data-v2-density]').forEach((btn) => {
      const on = btn.dataset.v2Density === density;
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    if (density === 'simple') inspectorTab = 'summary';
  }
  function placePreviewTools() {
    const stage = document.getElementById('director-stage');
    if (!stage) return;
    let tools = document.getElementById('v2-preview-tools');
    if (!tools) {
      tools = document.createElement('div');
      tools.id = 'v2-preview-tools';
      const slot = document.getElementById('director-player-slot');
      if (slot) slot.after(tools);
      else stage.append(tools);
    }
    const visual = document.querySelector('.v2-setup-menu[data-v2-kind="visual"]');
    const quality = document.querySelector('.v2-setup-menu[data-v2-kind="quality"]');
    if (visual) move(visual, tools);
    if (quality) move(quality, tools);
  }
  function placeAdvanced() {
    const advanced = document.querySelector('.v2-setup-menu[data-v2-kind="advanced"]');
    const host = document.getElementById('cinema-shots') || document.querySelector('.cinema-script-col');
    if (!advanced) return;
    if (density === 'expert' && host) move(advanced, host);
    advanced.hidden = density !== 'expert' || inspectorTab !== 'production';
  }

  function apply() {
    compactNav();
    bindPlayer();
    relabel();
    if (v2()) {
      document.getElementById('cinema-asset-stack')?.classList.remove('is-collapsed');
      compactHeader();
      densityToggle();
      applyDensity();
      groupSetup();
      placePreviewTools();
      placeAdvanced();
      const note = document.getElementById('v2-scope-note');
      if (note) {
        note.className = 'v2-scope-chip';
        note.title = t('director.v2.filmWide', 'Üst ayarlar filmin tamamına uygulanır.');
        note.textContent = t('director.v2.filmWideShort', 'Film geneli');
      }
      libraryMenu();
      decorateCards();
      if (document.body.classList.contains('ws-director')) {
        dockTimeline();
        inspector();
      }
    } else {
      restoreHeader();
      ungroupSetup();
      document.getElementById('v2-density')?.remove();
      document.getElementById('v2-preview-tools')?.remove();
      delete document.documentElement.dataset.v2Mode;
      undockTimeline();
      restore(document.getElementById('cinema-shots'));
      document.getElementById('v2-inspector')?.remove();
      document.getElementById('v2-add-menu')?.remove();
      document.getElementById('v2-produce-dock')?.remove();
      document.querySelectorAll('.v2-card-edit').forEach((btn) => btn.remove());
    }
  }

  function compactHeader() {
    const header = document.querySelector('#view-cinema .cinema-panel > header');
    if (!header || document.getElementById('v2-film-menu')) return;
    const menu = document.createElement('details');
    menu.id = 'v2-film-menu';
    menu.innerHTML = `<summary data-v2-label="director.v2.filmMenu">${t('director.v2.filmMenu', 'Film')}</summary>`;
    ['cinema-film-select', 'btn-cinema-film-new', 'btn-cinema-film-delete', 'btn-cinema-add-scene', 'btn-cinema-add-t2v', 'btn-cinema-save', 'btn-cinema-redo-failed'].forEach((id) => {
      move(document.getElementById(id), menu);
    });
    const continueAdd = document.querySelector('.director-scene-tools [data-director-continue-add]');
    if (continueAdd) move(continueAdd, menu);
    header.querySelector('.cinema-header-left')?.append(menu);
    const note = document.getElementById('v2-scope-note');
    if (note) {
      note.className = 'v2-scope-chip';
      note.title = note.textContent;
      note.textContent = t('director.v2.filmWideShort', 'Film geneli');
    }
  }
  function restoreHeader() {
    const menu = document.getElementById('v2-film-menu');
    if (!menu) return;
    [...menu.children].forEach((child) => { if (child.tagName !== 'SUMMARY') restore(child); });
    menu.remove();
  }
  function hideEmptyAssets() {
    document.querySelectorAll('#cinema-asset-stack .cinema-stack').forEach((stack) => {
      const raw = (stack.querySelector('[id$="-count"]')?.textContent || '0').trim();
      const count = Number((raw.match(/\d+/) || ['0'])[0]) || 0;
      stack.hidden = count === 0;
    });
  }
  function decorateCards() {
    hideEmptyAssets();
    document.querySelectorAll('#cinema-asset-stack .cinema-card').forEach((card) => {
      if (!card.dataset.v2Drag) {
        card.dataset.v2Drag = '1';
        card.draggable = true;
        card.addEventListener('dragstart', (event) => {
          const name = (card.querySelector('.cinema-folder-tab')?.textContent || '').trim().split('\n')[0].trim();
          event.dataTransfer?.setData('text/v2-character', name);
        });
      }
      if (card.querySelector('.v2-card-edit')) return;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'v2-card-edit';
      btn.textContent = t('director.v2.editCard', 'Düzenle');
      btn.addEventListener('click', () => card.classList.toggle('is-v2-open'));
      card.querySelector('.cinema-folder-tab')?.after(btn);
    });
  }

  document.addEventListener('h3-ui-style', apply);
  document.addEventListener('h3-lang', apply);
  document.addEventListener('h3-workspace', apply);
  window.addEventListener('resize', compactNav);
  const shots = document.getElementById('cinema-shots');
  const filmHost = document.getElementById('film-workspace');
  if (typeof MutationObserver === 'function') {
    const watch = (node) => {
      if (!node) return;
      new MutationObserver(() => {
        if (!v2() || painting) return;
        paintInspector();
        decorateCards();
        fitTimeline();
        paintRuler();
      }).observe(node, { childList: true, subtree: true });
    };
    watch(shots);
    watch(filmHost);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', apply);
  else apply();
})();
