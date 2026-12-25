(() => {
  const host=document.getElementById('model-storage');
  if (!host) return;
  let files=[];
  const text=key=>window.t(key);
  const fill=(key,map)=>window.tf(key,map);
  const size=bytes=>bytes>=1024**3 ? (bytes/1024**3).toFixed(1)+' GB' : (bytes/1024**2).toFixed(1)+' MB';
  function render() {
    const expanded=new Set([...host.querySelectorAll("details[open][data-folder]")].map(el=>el.dataset.folder));
    host.replaceChildren();
    const title=document.createElement('h3');title.textContent=text('settings.storage.title');host.append(title);
    const hint=document.createElement('p');hint.className='muted';hint.textContent=text('settings.storage.hint');host.append(hint);
    const refresh=document.createElement('button');refresh.type='button';refresh.className='btn-secondary';refresh.textContent=text('settings.storage.refresh');refresh.onclick=load;host.append(refresh);
    const list=document.createElement('div');list.style.cssText='max-height:340px;overflow:auto;margin-top:12px';host.append(list);
    let folder=''; let groupItems;
    files.sort((a,b)=>a.folder.localeCompare(b.folder) || a.file.localeCompare(b.file));
    files.forEach(file=>{
      if(folder!==file.folder){folder=file.folder;const group=document.createElement('details');group.className='lora-category model-storage-group';group.dataset.folder=folder;group.open=expanded.has(folder);const heading=document.createElement('summary');heading.textContent=folder==='loras'?'LoRA':folder;groupItems=document.createElement('div');groupItems.className='lora-category-items';group.append(heading,groupItems);list.append(group);}
      const row=document.createElement('div');row.style.cssText='display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--border, #555)';
      const label=document.createElement('span');label.style.cssText='flex:1;min-width:0;overflow-wrap:anywhere';label.textContent=file.file+' · '+size(file.bytes);row.append(label);
      const badge=document.createElement('span');
      const partial=file.file.endsWith('.part');
      badge.className='model-state ' + (file.selected?'selected':partial?'':'installed');
      badge.textContent=file.selected?text('settings.downloads.active'):partial?text('settings.storage.partial'):text('settings.downloads.installed');
      label.append(badge);
      const del=document.createElement('button');del.type='button';del.className='btn-ghost';del.disabled=file.protected;del.textContent=file.protected?text('settings.downloads.protected'):text('settings.downloads.delete');
      del.onclick=async()=>{
        if(!window.confirm(fill('settings.storage.confirm',{name:file.file,size:size(file.bytes)})))return;
        del.disabled=true;
        try {
          const r=await fetch('/api/models/storage/delete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({folder:file.folder,file:file.file})});
          const data=await r.json();
          const code=data.detail?.code;
          if(!r.ok)throw Error(code && text(code)!==code ? text(code) : String(data.detail || 'Error'));
          window.dispatchEvent(new Event('h3-model-files-changed'));await load();
        } catch(error){window.alert(error.message);del.disabled=false;}
      };
      row.append(del);groupItems.append(row);
    });
  }
  async function load(){
    try{const r=await fetch('/api/models/storage',{cache:'no-store'});if(!r.ok)throw Error(String(r.status));files=(await r.json()).files || [];render();}
    catch(error){host.textContent=fill('settings.storage.unavailable',{detail:error.message});}
  }
  new MutationObserver(()=>render()).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
  window.addEventListener('h3-model-files-changed',load);
  window.addEventListener('h3-model-selection-changed',load);
  load();
})();
