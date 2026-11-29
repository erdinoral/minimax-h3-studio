/* Scene and Director share the server's ordered reference preview. */
(() => {
  const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const tr = () => window.h3Lang?.() === 'tr';
  const word = (a,b) => tr() ? a : b;
  const ROLE_LABELS = () => tr()
    ? {front_full:'Ön tam boy', back_full:'Arka tam boy', face_close:'Yakın yüz', auto:'Otomatik', manual:'Elle'}
    : {front_full:'Front full body', back_full:'Back full body', face_close:'Close face', auto:'Auto', manual:'Manual'};
  window.assetReferenceLabel = im => {
    const roles = ROLE_LABELS();
    const view = im.view_role || im.sheet_role;
    if (view && roles[view]) return (im.name || im.file) + ' · ' + roles[view];
    const angle = /_(front|rear|right|left)\.png$/i.exec(im.file || '');
    const labels = tr() ? {front:'Ön',rear:'Arka',right:'Sağ yan',left:'Sol yan'} :
      {front:'Front',rear:'Rear',right:'Right side',left:'Left side'};
    return (im.name || im.file) + (angle ? ' · ' + labels[angle[1].toLowerCase()] : '');
  };
  window.previewAssetReferences = async payload => {
    const response = await fetch('/api/asset-references/preview', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const data = await response.json();
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : word('Referans seçimi geçersiz','Invalid references'));
    const dialog = document.createElement('dialog'); dialog.className = 'media-trim-dialog';
    const budget = data.budget || {};
    const budgetLine = budget.message
      ? `<p class="film-warning">${esc(budget.message)}</p>`
      : `<p class="muted">${word('Bütçe','Budget')}: ${budget.count ?? data.references?.length ?? 0}/${budget.limit ?? 9}</p>`;
    dialog.innerHTML = `<h3>${word('Üretime gönderilecek referanslar','References sent to generation')}</h3>
      ${budgetLine}
      ${data.first_frame_reserved ? `<p>&lt;Picture 1&gt; · ${word('Başlangıç / önceki son kare','Opening / previous final frame')}</p>` : ''}
      ${data.references.map(r=>`<figure><img style="max-width:140px;max-height:100px" src="/api/refs/${encodeURIComponent(r.file)}" alt="${esc(r.asset)}"><figcaption>&lt;Picture ${r.picture}&gt; · ${esc(r.asset)} · ${esc(r.kind)}${r.view_role?` · ${esc(ROLE_LABELS()[r.view_role]||r.view_role)}`:''}<br>${esc(r.file)}</figcaption></figure>`).join('')}
      ${!data.references.length ? `<p>${word('Asset referansı yok','No asset references')}</p>` : ''}
      ${(data.selection_reasons||[]).length ? `<details open><summary>${word('Seçim gerekçeleri','Selection reasons')}</summary><ul>${data.selection_reasons.map(r=>`<li>${esc(r.asset||r.asset_id)} · ${esc(r.resolved_view_role||'')} · ${esc(r.reason||'')}</li>`).join('')}</ul></details>` : ''}
      <details><summary>Prompt</summary><pre style="white-space:pre-wrap">${esc(data.prompt)}</pre></details>
      <button class="btn-secondary">${word('Kapat','Close')}</button>`;
    dialog.querySelector('button').onclick = () => dialog.close();
    dialog.addEventListener('close',()=>dialog.remove());document.body.append(dialog);dialog.showModal();
    return data;
  };
  window.createSceneAssetReferences = api => {
    const host = document.getElementById('scene-asset-references');
    let film = null, selected = new Map(), prefs = new Map(), explicit = true;
    const assets = () => ['characters','creatures','vehicles','locations'].flatMap(key => film?.[key] || []);
    const payload = () => ({asset_film_id:film?.film_id,
      asset_auto_match:!explicit,
      asset_bindings:explicit ? [...selected].map(([asset_id,files])=>{
        const pref = prefs.get(asset_id) || 'auto';
        if (pref === 'manual') return {asset_id, view_pref:'manual', files:[...files]};
        return {asset_id, view_pref: pref};
      }) : null});
    function remember() {
      try { localStorage.setItem('h3-scene-assets', JSON.stringify(payload())); } catch {}
    }
    function render() {
      if (!host) return;
      const roles = ROLE_LABELS();
      host.innerHTML = `
      <p>${esc(film?.title || '')} · ${word('Direktör kütüphanesinden bu sahnede kullanılacak görselleri seç.','Select images from the Director library for this scene.')}</p>
      <div class="row-btns"><button class="btn-secondary" data-action="refresh">${word('Yenile','Refresh')}</button><button class="btn-secondary" data-action="auto">${word('İsimlerden otomatik','Automatic by name')}</button><button class="btn-secondary" data-action="none">${word('Seçimi temizle','No assets')}</button><button class="btn-secondary" data-action="preview">${word('Seçimi önizle','Preview references')}</button></div>
      ${assets().map(a=>{
        const pref = prefs.get(a.id) || (selected.has(a.id) ? 'manual' : 'auto');
        const isChar = a.kind === 'character' || a.kind === 'creature';
        return `<div class="film-asset"><strong>${esc(a.name)}</strong>
        ${isChar?`<label>${word('Referans seçimi','Reference pick')}<select data-pref="${esc(a.id)}">
          <option value="auto" ${pref==='auto'?'selected':''}>${roles.auto}</option>
          <option value="face_close" ${pref==='face_close'?'selected':''}>${roles.face_close}</option>
          <option value="front_full" ${pref==='front_full'?'selected':''}>${roles.front_full}</option>
          <option value="back_full" ${pref==='back_full'?'selected':''}>${roles.back_full}</option>
          <option value="manual" ${pref==='manual'?'selected':''}>${roles.manual}</option>
        </select></label>`:''}
        <div class="film-ref-images">${(a.images||[]).map(im=>`<label><img src="${esc(im.url||'/api/refs/'+encodeURIComponent(im.file))}" alt="${esc(window.assetReferenceLabel(im))}"><input type="checkbox" data-owner="${esc(a.id)}" data-file="${esc(im.file)}" ${selected.get(a.id)?.has(im.file)?'checked':''}>${esc(window.assetReferenceLabel(im))}</label>`).join('') || `<small>${word('Görsel eksik; Director kartından yükle veya üret.','Missing image; upload or generate it in the Director card.')}</small>`}</div></div>`;
      }).join('')}
      <p>${explicit ? word('Otomatik/rol seçimi tek görsel gönderir; elle işaretlenenler önceliklidir.','Auto/role pick sends one image; manual checkboxes override.') : word('Asset isimleri otomatik eşleştirilecek.','Asset names will be matched automatically.')}</p>`;
    }
    async function refresh() {
      const response = await fetch('/api/cinema'); if (!response.ok) throw Error('Asset catalog unavailable');
      const current = await response.json();
      if (film && film.film_id !== current.film_id) {selected.clear();prefs.clear();explicit=true;}
      film = current;render();
      if (!selected.size && !prefs.size) {
        try {
          const saved = JSON.parse(localStorage.getItem('h3-scene-assets') || 'null');
          if (saved?.asset_film_id === film.film_id && Array.isArray(saved.asset_bindings)) {
            selected = new Map();
            prefs = new Map();
            for (const b of saved.asset_bindings) {
              if (typeof b.asset_id !== 'string') continue;
              if (b.view_pref) prefs.set(b.asset_id, b.view_pref);
              if (Array.isArray(b.files) && b.files.length) selected.set(b.asset_id, new Set(b.files.filter(f=>typeof f==='string')));
              else if (b.view_pref && b.view_pref !== 'manual') selected.set(b.asset_id, new Set());
            }
            explicit=true;render();
          }
        } catch {}
      }
    }
    host?.addEventListener('change', e => {
      if (e.target.dataset.pref) {
        const id = e.target.dataset.pref;
        prefs.set(id, e.target.value);
        if (e.target.value !== 'manual') selected.set(id, new Set());
        else if (!selected.has(id)) selected.set(id, new Set());
        explicit = true;
        remember();
        render();
        return;
      }
      const {owner,file} = e.target.dataset; if (!owner || !file) return;
      explicit=true;const files=selected.get(owner)||new Set();
      e.target.checked ? files.add(file) : files.delete(file);
      files.size ? selected.set(owner,files) : selected.delete(owner);
      prefs.set(owner, 'manual');
      remember();
    });
    host?.addEventListener('click', async e => {
      const action=e.target.dataset.action;if(!action)return;
      try {
        if(action==='refresh')await refresh();
        if(action==='auto'||action==='none'){selected.clear();prefs.clear();explicit=action==='none';remember();render();}
        if(action==='preview')await window.previewAssetReferences({...api.context(),...payload()});
      }catch(error){api.toast(error.message);}
    });
    refresh().catch(error=>api.toast(error.message));
    document.addEventListener('h3-lang', render);
    return {payload, refresh, render};
  };
})();
