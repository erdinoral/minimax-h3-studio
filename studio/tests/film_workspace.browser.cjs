// Run with PLAYWRIGHT_MODULE pointing to an installed Playwright package.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const path = require('node:path');
(async()=>{
  const browser=await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH || undefined});
  const page=await browser.newPage({viewport:{width:1500,height:1000}});
  const errors=[];page.on('pageerror',err=>errors.push(err.message));
  await page.setContent(`<style>${fs.readFileSync('studio/static/app.css','utf8')}\n${fs.readFileSync('studio/static/film-workspace.css','utf8')} body{overflow:auto}</style><div id="view-cinema"><div id="film-workspace"></div><div class="cinema-grid"></div></div>`);
  await page.addScriptTag({content:fs.readFileSync('studio/static/film-workspace.js','utf8')});
  await page.evaluate(()=>{
    const a=(id,kind='character')=>({id,name:id,kind,images:[{file:id+'.png',url:'data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect width="80" height="80" fill="#634939"/></svg>')}]});
    window.film={film_id:'test',title:'Emberborn',characters:[a('Emberborn'),{...a('Emberborn Armed'),identity_id:'Emberborn',appearance:'Zırhlı'}],creatures:[a('Ignarok','creature')],locations:[a('Ashen City','location')],shots:[{id:'s1',text:'Walk through the city',chapter:'Bölüm 1',mode:'t2v',bindings:[]},{id:'s2',text:'Face the dragon',chapter:'Bölüm 2',mode:'t2v',bindings:[]}]};
    window.saved=0;window.produced=[];
    window.workspace=createFilmWorkspace({get:()=>film,jobs:()=>[],save:async()=>{saved++;},saveStatus:()=> 'Kaydedildi',filter:()=>{},select:()=>{},toast:msg=>{throw Error(msg);},produce:async shots=>{produced=shots.map(s=>s.id);},importFilm:async()=>{}});
    workspace.render();
  });
  await page.locator('[data-asset="Emberborn Armed"]').check();
  assert.equal(await page.evaluate(()=>film.shots[0].bindings[0].snapshot.identity_reference.id),'Emberborn');
  await page.locator('[data-film="text"]').fill('A changed action');
  await page.locator('[data-film="scene"]').click();
  assert.equal(await page.evaluate(()=>film.shots[0].text),'A changed action');
  await page.locator('[data-chapter="Bölüm 2"]').click();
  await page.locator('[data-asset="Ignarok"]').check();
  await page.locator('[data-film="produce-chapter"]').click();
  assert.deepEqual(await page.evaluate(()=>produced),['s2']);
  assert.deepEqual(await page.evaluate(()=>film.shots[1].bindings.map(b=>b.asset_id)),['Ignarok']);
  await page.locator('[data-film="undo"]').click();
  assert.equal(await page.evaluate(()=>film.shots[1].bindings.length),0);
  await page.locator('[data-film="add"]').click();
  assert.equal(await page.evaluate(()=>film.shots.at(-1).chapter),'Bölüm 2');
  assert.equal(await page.locator('.film-layout').evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  if(process.env.FILM_SCREENSHOT) await page.screenshot({path:process.env.FILM_SCREENSHOT,fullPage:true});
  await page.setViewportSize({width:640,height:900});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=640),true);
  assert.deepEqual(errors,[]);
  await browser.close();console.log('Film workspace browser interactions passed.');
})().catch(err=>{console.error(err);process.exit(1);});
