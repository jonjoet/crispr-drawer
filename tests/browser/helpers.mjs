import fs from 'node:fs';
import assert from 'node:assert/strict';

export async function launchBrowser() {
  const moduleName = process.env.PLAYWRIGHT_MODULE || 'playwright-core';
  const {chromium} = await import(moduleName).catch(cause => {
    throw new Error(`Cannot load ${moduleName}. Install playwright-core or set PLAYWRIGHT_MODULE.`, {cause});
  });
  return chromium.launch({
    headless: true,
    executablePath: process.env.CHROMIUM_PATH || undefined,
  });
}

export async function launch() {
  const dir=process.env.RUN_DIR;
  assert(dir && fs.existsSync(`${dir}/RUN.txt`),'RUN_DIR with RUN.txt required');
  const browser=await launchBrowser();
  const context=await browser.newContext({viewport:{width:1650,height:1150},acceptDownloads:true});
  const page=await context.newPage(), logs=[];
  const watch=p=>{p.on('console',m=>logs.push({type:m.type(),text:m.text()}));p.on('pageerror',e=>logs.push({type:'pageerror',text:e.message}));};
  watch(page);
  return {dir,browser,context,page,logs,watch,async close(){
    fs.writeFileSync(`${dir}/console.json`,JSON.stringify(logs,null,2));await browser.close();
  }};
}

export async function select(page,label,value) {
  if (label==='Selected-table layout') await page.getByRole('tab',{name:'Review & export',exact:true}).click();
  if (['Completed guide result','Shared saved record'].includes(label)) {
    const combo=page.getByRole('combobox',{name:label,exact:true});
    if (!await combo.isVisible()) await page.getByText('Result sources and saved selections',{exact:true}).click();
  }
  if(label==='Completed guide result') {
    const input=page.getByLabel('Selection name',{exact:true});
    if(!await input.isVisible()) await page.getByText('Edit selection name and guide count',{exact:true}).click();
  }
  await page.getByRole('combobox',{name:label,exact:true}).click();
  await page.getByRole('option').filter({hasText:value}).click();
}
export async function state(page) {
  return page.locator('[data-draft]').evaluate(e=>JSON.parse(e.getAttribute('data-draft')));
}
export async function waitIds(page,ids) {
  await page.waitForFunction(ids=>{
    const e=document.querySelector('[data-draft]'); if(!e) return false;
    const got=JSON.parse(e.getAttribute('data-draft')).ids;
    return JSON.stringify([...got].sort())===JSON.stringify([...ids].sort());
  },ids);
}
export async function chart(page,fn,arg) {
  await page.locator('.picker-track').waitFor({state:'attached'});
  return page.evaluate(({fn,arg})=>{
    const node=document.querySelector('.picker-track');
    const c=getElement(Number(node.id.slice(1))).chart;
    return Function('c','arg',`return (${fn})(c,arg)`)(c,arg);
  },{fn:fn.toString(),arg});
}
export async function grid(page,fn,arg) {
  await page.locator('.picker-grid').waitFor({state:'attached'});
  return page.evaluate(({fn,arg})=>{
    const node=document.querySelector('.picker-grid');
    const api=getElement(Number(node.id.slice(1))).api;
    return Function('api','arg',`return (${fn})(api,arg)`)(api,arg);
  },{fn:fn.toString(),arg});
}
export async function target(page,id) {
  await page.getByRole('tab',{name:'Pick guides',exact:true}).click();
  const previous=await page.locator('.picker-grid').getAttribute('id');
  await page.getByRole('button',{name:new RegExp('^'+id+' ·')}).click();
  await page.waitForFunction(({id,previous})=>document.querySelector('.picker-grid') &&
    document.querySelector('.picker-grid').id!==previous &&
    getElement(Number(document.querySelector('.picker-grid').id.slice(1))).api.getDisplayedRowAtIndex(0)?.data.guide_id.startsWith(id+'/'),{id,previous});
}
export async function canvasClick(page,id,part='body') {
  const guide=await chart(page,(c,id)=>c.getOption().series.find(s=>s.id==='guides').data.find(d=>d.guide_id===id),id);
  assert(guide,'guide exists in loaded target');
  const [s,e,lane,ps,pe]=guide.value;
  await chart(page,(c,g)=>c.dispatchAction({type:'dataZoom',startValue:Math.max(0,g.value[0]-15),endValue:g.value[1]+15}),guide);
  await page.locator('.picker-track').scrollIntoViewIfNeeded();
  await page.waitForTimeout(100);
  const point=await chart(page,(c,p)=>c.convertToPixel({gridIndex:0},p),[part==='pam'?(ps+pe)/2:(ps===s?(pe+e)/2:(s+ps)/2),lane]);
  const rect=await page.locator('.picker-track').boundingBox();
  const started=performance.now();
  await page.mouse.click(rect.x+point[0],rect.y+point[1]);
  return started;
}
export async function checkbox(page,id) {
  await page.getByRole('tab',{name:'Pick guides',exact:true}).click();
  await grid(page,(api,id)=>api.ensureNodeVisible(api.getRowNode(id),'middle'),id);
  const cell=page.locator(`.ag-row[row-id="${id}"] .ag-cell[col-id="selected"]`);
  await cell.scrollIntoViewIfNeeded();
  await cell.locator('input[type=checkbox]').click();
}
export async function download(page,button,path) {
  if(button==='Download selected table ZIP') await page.getByRole('tab',{name:'Review & export',exact:true}).click();
  if(button.includes('constructs ZIP')) {
    await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
    if(button.includes('imported-table')) await page.getByRole('radio',{name:'Imported table',exact:true}).click();
    if(button.includes('saved-selection')) await page.getByRole('radio',{name:'Current saved selection',exact:true}).click();
    button='Build constructs ZIP';
  }
  const promise=page.waitForEvent('download');
  await page.getByRole('button',{name:button,exact:true}).click();
  const result=await promise;await result.saveAs(path);
  assert.equal(await result.failure(),null);
}
export async function upload(page,label,name,content) {
  if(['Scaffold FASTA','Selection table'].some(prefix=>label.startsWith(prefix))) {
    await page.getByRole('tab',{name:'Build constructs',exact:true}).click();
    if(label.startsWith('Selection table')) await page.getByRole('radio',{name:'Imported table',exact:true}).click();
  }
  await page.locator('.q-uploader').filter({hasText:label}).locator('input[type=file]').setInputFiles({name,mimeType:'text/plain',buffer:Buffer.from(content)});
}
