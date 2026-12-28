(() => {
  const host=document.getElementById('model-downloads');
  if (!host) return;
  const loraHost = document.getElementById('lora-downloads');
  let state=null; let timer=0; let installedIds=null;
  const text=key=>window.t(key);
  const fill=(key,map)=>window.tf(key,map);
  const own=(item,field)=>{
    const turkish=item[field+'_tr'], english=item[field+'_en'];
    return window.h3Lang?.()==='tr' ? (turkish||english||'') : (english||turkish||'');
  };
  const size=bytes=>!bytes ? '' : bytes>=1000**3 ? (bytes/1000**3).toFixed(1)+' GB' : (bytes/1000**2).toFixed(1)+' MB';
  const groups=['base','optional','upscale','lora'];
  const el=(tag,props={},...children)=>{const node=Object.assign(document.createElement(tag),props);node.append(...children);return node;};

  async function post(url,body){
    const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
    const data=await r.json().catch(()=>({}));
    const code=data.detail?.code==='lora.civitaiKey' ? 'lora.civitaiRequired' : data.detail?.code;
    if(!r.ok)throw Error(code && window.t(code)!==code ? window.t(code) : String(data.detail?.code || data.detail || r.status));
    return data;
  }
  async function run(action){
    try{await action();}catch(error){window.alert(error.message);}
    await load();
  }
  function status(item){
    if(item.active)return item.phase==='verifying'?text('settings.downloads.verifying'):fill('settings.downloads.progress',{n:item.progress});
    if(item.queued)return text('settings.downloads.queued');
    if(item.installed)return '';
    if(item.error)return fill('settings.downloads.error',{detail:item.error});
    if(item.needs_key)return text('settings.downloads.needKey');
    return text('settings.downloads.missing');
  }
  function row(item){
    const label=el('div',{style:'flex:1;min-width:0;overflow-wrap:anywhere'},
      el('strong',{textContent:own(item,'label')}),
      el('div',{className:'muted',style:'font-size:12px',textContent:[size(item.bytes),own(item,'note'),status(item)].filter(Boolean).join(' · ')}));
    if(item.installed) label.append(el('span',{className:'model-state installed',textContent:text('settings.downloads.installed')}));
    if(item.selected) label.append(el('span',{className:'model-state selected',textContent:text('settings.downloads.active')}));
    if(item.error && !item.installed && !item.active)label.lastChild.style.color='var(--danger, #e66)';
    const button=el('button',{type:'button'});
    if(item.installed){
      button.className='btn-ghost';button.textContent=item.selected?text('settings.downloads.protected'):text('settings.downloads.delete');button.disabled=state.busy || item.selected;
      button.onclick=()=>{
        const name=own(item,'label');
        if(!window.confirm(fill('settings.downloads.confirmDelete',{name,size:size(item.bytes)})))return;
        button.disabled=true;run(()=>post('/api/models/downloads/delete',{id:item.id}));
      };
    } else if (item.needs_key) {
      button.className='btn-secondary';button.textContent=text('settings.downloads.keyRequired');button.disabled=true;
    } else {
      button.className='btn-secondary';button.textContent=item.active||item.queued?'…':text('settings.downloads.install');
      button.disabled=item.active||item.queued;
      button.onclick=()=>{button.disabled=true;run(()=>post('/api/models/downloads/install',{ids:[item.id]}));};
    }
    return el('div',{className:'model-download-row',style:'display:flex;align-items:center;gap:12px;padding:8px 0;border-bottom:1px solid var(--border, #555)'},label,button);
  }
  function render(){
    if(!state)return;
    const expanded=new Set([...host.querySelectorAll('details[open][data-group]')].map(node=>node.dataset.group));
    const first=!host.querySelector('details[data-group]');
    host.replaceChildren();
    host.append(el('h3',{className:'llm-settings-title',textContent:text('settings.downloads.title')}));
    host.append(el('p',{className:'muted mode-hint',textContent:text('settings.downloads.hint')}));
    const actions=el('div',{style:'display:flex;gap:8px;flex-wrap:wrap;align-items:center'});
    const all=el('button',{type:'button',className:'btn-secondary',disabled:state.busy||!state.missing,
      textContent:state.missing?fill('settings.downloads.installAll',{n:state.missing,size:size(state.missing_bytes)}):text('settings.downloads.allInstalled')});
    all.onclick=()=>{
      const msg=fill('settings.downloads.confirmAll',{n:state.missing,size:size(state.missing_bytes),free:size(state.free_bytes)});
      if(window.confirm(msg)){all.disabled=true;run(()=>post('/api/models/downloads/install',{all:true}));}
    };
    actions.append(all);
    if(state.busy){
      const stop=el('button',{type:'button',className:'btn-ghost',textContent:text('settings.downloads.stop')});
      stop.onclick=()=>{stop.disabled=true;run(()=>post('/api/models/downloads/cancel'));};
      actions.append(stop);
    }
    actions.append(el('span',{className:'muted',style:'font-size:12px',textContent:fill('settings.downloads.free',{size:size(state.free_bytes)})}));
    host.append(actions);
    const list=el('div',{style:'margin-top:10px'});
    const loraExpanded = loraHost?.querySelector('details')?.open;
    groups.forEach(id=>{
      const items=state.items.filter(item=>item.group===id);
      if(!items.length)return;
      const ready=items.filter(item=>item.installed).length;
      const group=el('details',{className:'lora-category',open:id==='lora' && loraHost ? !!loraExpanded : first?id==='base':expanded.has(id)},
        el('summary',{textContent:`${text('settings.downloads.group.'+id)} · ${ready}/${items.length}`}),
        el('div',{className:'lora-category-items'},...items.map(row)));
      group.dataset.group=id;
      if (id === 'lora' && loraHost) loraHost.replaceChildren(group);
      else list.append(group);
    });
    host.append(list);
  }
  async function load(){
    clearTimeout(timer);
    try{
      const r=await fetch('/api/models/downloads',{cache:'no-store'});if(!r.ok)throw Error(String(r.status));
      state=await r.json();
      const ids=state.items.filter(item=>item.installed).map(item=>item.id).sort().join('|');
      if(installedIds!==null && ids!==installedIds)window.dispatchEvent(new Event('h3-model-files-changed'));
      installedIds=ids;
      render();
      if(state.busy)timer=setTimeout(load,2000);
    }catch(error){host.textContent=fill('settings.downloads.unavailable',{detail:error.message});}
  }
  new MutationObserver(()=>render()).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
  window.addEventListener('h3-model-files-changed',()=>{if(!state?.busy)load();});
  window.addEventListener('h3-model-selection-changed',load);
  load();
})();
