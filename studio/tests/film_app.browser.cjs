// Full HTML/app integration using an isolated mock HTTP service; never calls the live studio.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const http=require('node:http'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
  let film={film_id:'fixture',title:'Emberborn test',shots:[{id:'s1',text:'Original action',chapter:'Part 1',mode:'t2v',bindings:[]}],characters:[],creatures:[],locations:[],audio:{mode:'film'},setup:{},duration:5,quality:'736',steps:18};
  let writes=0;
  const service=http.createServer((req,res)=>{let raw='';req.on('data',c=>raw+=c);req.on('end',()=>{
    const url=new URL(req.url,'http://localhost'), route=url.pathname;
    if(route.startsWith('/api/')){
      res.setHeader('Content-Type','application/json');
      let data={};
      if(route==='/api/cinema'){if(req.method==='PUT'){film=JSON.parse(raw);writes++;}data=film;}
      else if(route==='/api/cinema/films'){if(req.method==='POST')data={film_id:'new-fixture',shots:[],characters:[],creatures:[],locations:[]};else data={active:film.film_id,films:[{id:film.film_id,title:film.title}]};}
      else if(route==='/api/jobs')data={jobs:[]};
      else if(route==='/api/gallery')data={items:[]};
      else if(route==='/api/cinema/preview')data={shots:[]};
      else if(route==='/api/health')data={ok:true,comfy:true};
      res.end(JSON.stringify(data));return;
    }
    const file=route==='/'?'studio/static/index.html':'studio'+route;
    if(!fs.existsSync(file)){res.statusCode=404;res.end();return;}
    res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(file));
  });});
  await new Promise(r=>service.listen(0,'127.0.0.1',r));
  const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined});
  try{
    const page=await browser.newPage({viewport:{width:1600,height:1050}}), errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.goto(`http://127.0.0.1:${service.address().port}`);
    await page.locator('#ws-director').click();
    await page.locator('#film-workspace-fold').evaluate(el => { el.open = true; });
    await page.locator('#film-workspace [data-film="text"]').waitFor({state:'visible'});
    await page.locator('#film-workspace [data-film="text"]').fill('Updated through inspector');
    await page.locator('#film-workspace [data-film="scene"]').click();
    await page.waitForFunction(()=>document.querySelector('#cinema-shots textarea')?.value==='Updated through inspector');
    assert.equal(film.shots[0].text,'Updated through inspector');
    await page.locator('[data-film="add"]').click();
    await page.waitForFunction(()=>document.querySelectorAll('.film-shot-strip button').length===2);
    assert.equal(film.shots.length,2);
    assert.ok(writes>0);
    assert.deepEqual(errors,[]);
    if(process.env.FILM_APP_SCREENSHOT)await page.screenshot({path:process.env.FILM_APP_SCREENSHOT,fullPage:true});
    console.log('Full studio app integration passed: inspector edits and new shots persisted.');
  }finally{await browser.close();await new Promise(r=>service.close(r));}
})().catch(e=>{console.error(e);process.exit(1);});
