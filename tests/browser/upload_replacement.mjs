// Pause a real HTTP replacement before parsing completes; old A must never be submittable.
import fs from 'node:fs';
import http from 'node:http';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {launch,upload} from './helpers.mjs';
const t=await launch(),{page,dir}=t,report=[];
const base=process.env.SITE_URL, controls=process.env.UPLOAD_REVIEW_CONTROLS;
assert(base&&controls);
page.on('dialog',d=>d.accept());
const calls=()=>fs.existsSync(controls+'/consumed.jsonl')?fs.readFileSync(controls+'/consumed.jsonl','utf8').trim().split('\n').filter(Boolean).map(JSON.parse):[];
const hash=data=>createHash('sha256').update(data).digest('hex');
function request(url,name,initial){
 const boundary='review-replacement-boundary';
 const head=Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="file"; filename="${name}"\r\nContent-Type: text/plain\r\n\r\n`);
 const tail=Buffer.from(`\r\n--${boundary}--\r\n`);
 let req,responded=false;
 const done=new Promise((resolve,reject)=>{
  req=http.request(new URL(url,base),{method:'POST',headers:{'Content-Type':`multipart/form-data; boundary=${boundary}`}},res=>{
   responded=true;res.resume();res.on('end',()=>resolve(res.statusCode));
  });
  req.on('error',error=>{if(req.destroyed&&!responded)resolve('interrupted');else if(!responded)reject(error);});
  req.write(head);req.write(initial);
 });
 return {done,finish(extra=Buffer.alloc(0)){req.end(Buffer.concat([extra,tail]));},abort(){req.destroy();}};
}
async function fresh(kind){
 await page.goto(base+'/genomes');
 await page.getByRole('button',{name:'Refresh inventory',exact:true}).waitFor();
 await page.getByRole('textbox',{name:'Genome ID',exact:true}).fill('replacement-'+kind);
 await page.getByRole('textbox',{name:'Display name',exact:true}).fill('Replacement '+kind);
 await upload(page,'Genome FASTA','old.fa','>chr\nAAAA\n');
 await page.getByText('old.fa · 10 bytes',{exact:true}).waitFor();
 return page.locator('.q-uploader').filter({hasText:'Genome FASTA'}).evaluate(el=>getElement(Number(el.id.slice(1))).$props.url);
}
let active;
try{
 for(const kind of ['finish','abort','oversize','release','empty']){
  const url=await fresh(kind),before=calls().length;
  const prefix=Buffer.from('>chr\nCCCC');
  active=request(url,`replacement-${kind}.fa`,prefix);
  await page.waitForTimeout(300);
  const button=page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true});
  const blocked=await button.isDisabled();
  await button.evaluate(el=>el.click()); // Actual submit attempt, including on the old buggy form.
  await page.waitForTimeout(250);
  const observed={kind,blocked,callsWhileTransfer:calls().slice(before)};report.push(observed);
  assert.equal(observed.callsWhileTransfer.length,0,'old upload A was consumed while B transferred');
  assert(blocked,'transfer must reserve form before its body/snapshot completes');
  // A rejected concurrent request must not release the first request's reservation.
  const concurrent=request(url,'late.fa',Buffer.from('>chr\nTTTT\n'));concurrent.finish();
  assert.equal(await concurrent.done,403);assert(await button.isDisabled());
  if(kind==='finish'){
   active.finish(Buffer.from('CCCC\n\r\n--review-replacement-boundary\r\nContent-Disposition: form-data; name="other"; filename="extra.fa"\r\nContent-Type: text/plain\r\n\r\n>chr\nTTTT\n'));
   assert.equal(await active.done,200);active=null;
   for(let i=0;i<100&&!fs.existsSync(controls+'/snapshot-reached');i++)await page.waitForTimeout(25);
   assert(fs.existsSync(controls+'/snapshot-reached'));
   assert(await button.isDisabled(),'HTTP success cannot release a pending background snapshot');
   fs.writeFileSync(controls+'/snapshot-release','release');
   await page.getByText('replacement-finish.fa · 14 bytes',{exact:true}).waitFor();
   await button.click();await page.getByText('Published ready genome replacement-finish',{exact:true}).waitFor();
   assert.deepEqual(calls().slice(before),[{id:'replacement-finish',sha256:hash(Buffer.from('>chr\nCCCCCCCC\n'))}]);
   await page.waitForFunction(()=>document.querySelectorAll('.q-uploader__file').length===0);
  }else if(kind==='release'){
   await page.goto(base+'/');active.finish(Buffer.from('CCCC\n'));await active.done;active=null;
   await page.goto(base+'/genomes');await page.getByRole('button',{name:'Refresh inventory',exact:true}).waitFor();
   assert.equal(calls().length,before);
   assert.equal(await page.getByText('replacement-release.fa ·',{exact:false}).count(),0);
  }else{
   if(kind==='abort'){active.abort();await active.done;}
   if(kind==='oversize'){active.finish(Buffer.alloc(1_100_000+65_537,65));assert.equal(await active.done,413);}
   if(kind==='empty'){
    active.abort();await active.done;
    await page.waitForFunction(()=>!document.querySelector('button[disabled].bg-primary'));
    const response=await page.request.post(new URL(url,base).href,{headers:{'Content-Type':'multipart/form-data; boundary=empty'},data:'--empty--\r\n'});
    assert.equal(response.status(),200);
   }
   active=null;
   await page.waitForFunction(()=>!document.querySelector('button[disabled].bg-primary'));
   await button.click();await page.getByText('Choose a genome FASTA first',{exact:true}).waitFor();
   assert.equal(calls().length,before,'failed transfer cannot restore old A');
   await upload(page,'Genome FASTA','recovered.fa','>chr\nGGGG\n');
   await page.getByText('recovered.fa · 10 bytes',{exact:true}).waitFor();
   await button.click();await page.getByText('Published ready genome replacement-'+kind,{exact:true}).waitFor();
   assert.deepEqual(calls().slice(before),[{id:'replacement-'+kind,sha256:hash(Buffer.from('>chr\nGGGG\n'))}]);
  }
  observed.passed=true;
 }
 assert(!t.logs.some(e=>e.type==='pageerror'));
}finally{
 active?.abort();fs.writeFileSync(dir+'/upload-replacement.json',JSON.stringify(report,null,2));
 await page.screenshot({path:dir+'/last-page.png',fullPage:true});await t.close();
}
