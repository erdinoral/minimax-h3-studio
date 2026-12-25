(function (root) {
  'use strict';
  const FIELDS = ['visual_language', 'lighting', 'world_physics', 'camera_axis', 'performance', 'sound', 'audience'];

  function emptyRules() {
    return Object.fromEntries(FIELDS.map((key) => [key, '']));
  }

  function readRules(cinema) {
    const rules = { ...emptyRules(), ...((cinema && cinema.film_rules) || {}) };
    const host = document.getElementById('cinema-film-rules');
    if (!host) return rules;
    host.querySelectorAll('[data-film-rule]').forEach((el) => {
      rules[el.getAttribute('data-film-rule')] = el.value || '';
    });
    return rules;
  }

  function fillRules(cinema) {
    const host = document.getElementById('cinema-film-rules');
    if (!host) return;
    const rules = { ...emptyRules(), ...((cinema && cinema.film_rules) || {}) };
    host.querySelectorAll('[data-film-rule]').forEach((el) => {
      if (document.activeElement === el) return;
      el.value = rules[el.getAttribute('data-film-rule')] || '';
    });
  }

  function renderReview(payload) {
    const box = document.getElementById('cinema-direction-review');
    if (!box) return;
    const t = typeof root.t === 'function' ? root.t : (key) => key;
    const shots = (payload && payload.shots) || [];
    const issues = []
      .concat((payload && payload.physical_errors) || [])
      .concat((payload && payload.physical_warnings) || [])
      .map((item) => {
        const level = item.level === 'error' ? t('cinema.physical.error') : t('cinema.physical.warning');
        return level + ' #' + (item.shot_id || '') + ' ' + String(item.second ?? '') + 's: ' + (item.detail || '');
      });
    const exclusions = ((payload && payload.identity_cleanup && payload.identity_cleanup.scenes) || []).flatMap((scene) => (
      (scene.excluded || []).map((item) => (
        t('cinema.filmRules.excluded') + ' #' + (scene.shot_id || '') + ': ' + (item.name || item.id || '') + ' — ' + (item.reason || '')
      ))
    ));
    const lines = shots.map((shot, index) => {
      const stale = shot.stale ? ' [' + t('cinema.filmRules.stale') + ']' : '';
      const missing = (shot.references || []).flatMap((ref) => ref.missing || []);
      const excluded = (shot.identity_exclusions || []).map((item) => (item.name || item.id || '') + ' — ' + (item.reason || '')).join('; ');
      return [
        '#' + (index + 1) + stale,
        t('cinema.filmRules.entry') + ': ' + JSON.stringify(shot.entry_state || {}),
        t('cinema.filmRules.exit') + ': ' + JSON.stringify(shot.exit_state || {}),
        t('cinema.filmRules.refs') + ': ' + ((shot.references || []).map((ref) => ref.name + ' (' + ref.role + ')').join(', ') || '—'),
        excluded ? t('cinema.filmRules.excluded') + ': ' + excluded : '',
        missing.length ? t('cinema.filmRules.missing') + ': ' + missing.join(', ') : '',
        t('cinema.filmRules.prompt') + ':\n' + (shot.prompt || ''),
      ].filter(Boolean).join('\n');
    });
    box.hidden = false;
    box.textContent = [issues.join('\n'), exclusions.join('\n'), lines.join('\n\n')].filter(Boolean).join('\n\n') || t('cinema.filmRules.empty');
    if ((payload && payload.identity_cleanup && (payload.identity_cleanup.remove || []).length)) {
      const button = document.createElement('button');
      button.type = 'button';
      button.id = 'btn-cinema-identity-cleanup';
      button.textContent = t('cinema.filmRules.cleanup');
      button.addEventListener('click', async () => {
        const preview = payload.identity_cleanup;
        const names = (preview.remove || []).map((item) => item.name || item.id).join(', ');
        if (!window.confirm(t('cinema.filmRules.cleanupAsk') + ' ' + names)) return;
        await fetch('/api/cinema/identity-cleanup', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ confirm: true }),
        });
      });
      box.appendChild(button);
    }
  }

  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[ch]));
  }

  function physicalSummary(event) {
    return [event.actor_id, event.action, event.outcome, event.target_id, event.at != null ? event.at + 's' : '']
      .filter(Boolean)
      .join(' · ');
  }

  function physicalPanelHtml(shot) {
    const t = typeof root.t === 'function' ? root.t : (key) => key;
    const events = Array.isArray(shot && shot.physical_events) ? shot.physical_events : [];
    const open = root.__h3PhysicalOpen === shot.id ? ' open' : '';
    const rows = events.map((event, index) => {
      const field = (name, value, type) => (
        '<label><span>' + esc(t('cinema.physical.' + name)) + '</span>' +
        '<input data-physical="' + index + '" data-key="' + name + '" type="' + (type || 'text') + '" value="' + esc(value) + '"></label>'
      );
      return (
        '<article class="director-physical-event" data-physical-index="' + index + '">' +
        '<p class="director-physical-summary">' + esc(physicalSummary(event) || t('cinema.physical.emptyEvent')) + '</p>' +
        '<div class="director-physical-grid">' +
        field('start', event.start, 'number') +
        field('at', event.at, 'number') +
        field('end', event.end, 'number') +
        field('actor_id', event.actor_id) +
        field('target_id', event.target_id) +
        field('action', event.action) +
        field('effector', event.effector) +
        field('target_area', event.target_area) +
        '<label><span>' + esc(t('cinema.physical.outcome')) + '</span><select data-physical="' + index + '" data-key="outcome">' +
        ['', 'hit', 'block', 'parry', 'miss', 'evade'].map((value) => (
          '<option value="' + value + '"' + (String(event.outcome || '') === value ? ' selected' : '') + '>' +
          esc(value ? t('cinema.physical.outcome.' + value) : t('cinema.physical.outcome.none')) + '</option>'
        )).join('') +
        '</select></label>' +
        field('reaction', event.reaction) +
        '</div>' +
        '<details class="director-physical-more"><summary>' + esc(t('cinema.physical.details')) + '</summary>' +
        '<div class="director-physical-grid">' +
        field('trigger', event.trigger) +
        field('contact_surface', event.contact_surface) +
        field('direction', event.direction) +
        field('recovery', event.recovery) +
        field('environment', event.environment) +
        field('support', event.support) +
        field('held', event.held) +
        '</div>' +
        '<label class="director-physical-enable"><input data-physical="' + index + '" data-key="enabled" type="checkbox"' +
        (event.enabled === false ? '' : ' checked') + '> ' + esc(t('cinema.physical.enabled')) + '</label>' +
        '<button type="button" class="btn-ghost" data-physical-remove="' + index + '">' + esc(t('cinema.physical.remove')) + '</button>' +
        '</details></article>'
      );
    }).join('');
    return (
      '<details class="director-physical"' + open + '>' +
      '<summary>' + esc(t('cinema.physical')) + '</summary>' +
      '<p class="muted">' + esc(t('cinema.physicalHelp')) + '</p>' +
      rows +
      '<button type="button" class="btn-ghost" data-physical-add="1">' + esc(t('cinema.physical.add')) + '</button>' +
      '<pre class="director-physical-prompt">' + esc(shot.production_prompt || shot.text || '') + '</pre>' +
      '</details>'
    );
  }

  function readPhysicalEvent(card, index, previous) {
    const event = { ...(previous || {}), id: (previous && previous.id) || ('event-' + (index + 1)) };
    card.querySelectorAll('[data-physical="' + index + '"]').forEach((el) => {
      const key = el.getAttribute('data-key');
      if (el.type === 'checkbox') event[key] = el.checked;
      else if (el.type === 'number') event[key] = el.value === '' ? 0 : Number(el.value);
      else event[key] = el.value;
    });
    return event;
  }

  function bindPhysical(getCinema, save) {
    const host = document.getElementById('cinema-shots');
    if (!host || host.dataset.physicalBound === '1') return;
    host.dataset.physicalBound = '1';
    let pressedSummary = false;
    host.addEventListener('pointerdown', (e) => {
      pressedSummary = !!(e.target.closest && e.target.closest('.director-physical > summary'));
    }, true);
    host.addEventListener('click', (e) => {
      const summary = e.target.closest && e.target.closest('.director-physical > summary');
      if (!summary || pressedSummary) return;
      e.preventDefault();
      const panel = summary.parentElement;
      if (panel) panel.open = false;
      root.__h3PhysicalOpen = '';
    }, true);
    host.addEventListener('toggle', (e) => {
      const panel = e.target;
      if (!(panel instanceof HTMLDetailsElement) || !panel.classList.contains('director-physical')) return;
      const card = panel.closest('.cinema-shot');
      root.__h3PhysicalOpen = panel.open && card ? card.dataset.id : '';
    }, true);
    const commit = (card) => {
      const t = typeof root.t === 'function' ? root.t : (key) => key;
      const cinema = getCinema();
      const shot = (cinema.shots || []).find((item) => String(item.id) === String(card.dataset.id));
      if (!shot) return;
      const previous = Array.isArray(shot.physical_events) ? shot.physical_events : [];
      const next = [];
      card.querySelectorAll('.director-physical-event').forEach((row, index) => {
        next.push(readPhysicalEvent(row, index, previous[index]));
      });
      if (next.length) shot.physical_events = next;
      else delete shot.physical_events;
      card.querySelectorAll('.director-physical-event').forEach((row, index) => {
        const summary = row.querySelector('.director-physical-summary');
        if (summary) summary.textContent = physicalSummary(next[index] || {}) || t('cinema.physical.emptyEvent');
      });
      if (typeof save === 'function') save();
    };
    host.addEventListener('change', (e) => {
      const card = e.target.closest && e.target.closest('.cinema-shot');
      if (!card || !e.target.closest('.director-physical')) return;
      commit(card);
    });
    host.addEventListener('click', (e) => {
      if (e.target.closest && e.target.closest('.director-physical')) e.stopPropagation();
      const add = e.target.closest && e.target.closest('[data-physical-add]');
      const remove = e.target.closest && e.target.closest('[data-physical-remove]');
      if (!add && !remove) return;
      e.preventDefault();
      e.stopPropagation();
      const card = e.target.closest('.cinema-shot');
      const cinema = getCinema();
      const shot = (cinema.shots || []).find((item) => String(item.id) === String(card && card.dataset.id));
      if (!shot) return;
      const events = Array.isArray(shot.physical_events) ? shot.physical_events.slice() : [];
      if (add) {
        events.push({
          id: 'event-' + Date.now().toString(36),
          start: 0,
          at: 0.4,
          end: 1.2,
          actor_id: '',
          target_id: '',
          action: '',
          effector: '',
          target_area: '',
          outcome: '',
          reaction: '',
          enabled: true,
        });
      } else {
        events.splice(Number(remove.getAttribute('data-physical-remove')), 1);
      }
      if (events.length) shot.physical_events = events;
      else delete shot.physical_events;
      root.__h3PhysicalOpen = shot.id;
      if (typeof save === 'function') save();
    });
  }

  function bind(getCinema, save) {
    const host = document.getElementById('cinema-film-rules');
    if (!host || host.dataset.bound === '1') return;
    host.dataset.bound = '1';
    host.addEventListener('change', () => {
      const cinema = getCinema();
      cinema.film_rules = readRules(cinema);
      if (typeof save === 'function') save();
    });
    document.getElementById('btn-cinema-direction-review')?.addEventListener('click', async () => {
      const cinema = getCinema();
      cinema.film_rules = readRules(cinema);
      if (typeof save === 'function') await save();
      const payload = await fetch('/api/cinema/direction-review').then((r) => r.json());
      renderReview(payload);
    });
    bindPhysical(getCinema, save);
  }

  root.H3FilmRules = { FIELDS, emptyRules, readRules, fillRules, renderReview, bind, physicalPanelHtml, bindPhysical };
})(typeof window !== 'undefined' ? window : globalThis);
