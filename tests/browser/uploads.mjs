// Real HTTP upload boundary: chunked framing, no trusted Content-Length, parser cleanup.
import fs from 'node:fs';
import http from 'node:http';
import assert from 'node:assert/strict';
import {launch} from './helpers.mjs';
const t=await launch(),{page,context,dir}=t;
const base=process.env.SITE_URL || 'http://127.0.0.1:8514';
const outcomes=[];
async function endpoint(p,label) {
  await p.goto(base+'/genomes');
  const node=p.locator('.q-uploader').filter({hasText:label});await node.waitFor();
  return node.evaluate(el=>getElement(Number(el.id.slice(1))).$props.url);
}
async function send(url,bytes,{interrupt=false,overhead=0,contentLength=false}={}) {
  const boundary='p3-upload-boundary';
  const head=Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="file"; filename="http.fa"\r\nContent-Type: text/plain\r\n${'X'.repeat(overhead)}\r\n`);
  const tail=Buffer.from(`\r\n--${boundary}--\r\n`);
  return new Promise((resolve,reject)=>{
    const req=http.request(new URL(url,base),{method:'POST',headers:{'Content-Type':`multipart/form-data; boundary=${boundary}`,
      ...(contentLength?{'Content-Length':head.length+bytes+tail.length}:{})}},res=>{
      const chunks=[];res.on('data',c=>chunks.push(c));res.on('end',()=>resolve({status:res.statusCode,body:Buffer.concat(chunks).toString()}));
    });
    req.on('error',e=>{if(interrupt)resolve({interrupted:true});else reject(e);});
    req.write(head);
    let sent=0;
    const chunk=Buffer.alloc(256*1024,65);
    function write() {
      while(sent<bytes) {
        const part=chunk.subarray(0,Math.min(chunk.length,bytes-sent));sent+=part.length;
        if(interrupt && sent>=bytes){req.destroy();return;}
        if(!req.write(part)){req.once('drain',write);return;}
      }
      req.end(tail);
    }
    write();
  });
}
try {
  const url=await endpoint(page,'Genome FASTA');
  assert(url.startsWith('/_nicegui/client/'));
  // Accepted size exceeds the entire /tmp tmpfs; no genome publication is requested.
  const large=await send(url,70*1024*1024);outcomes.push({case:'accepted >64MiB, chunked',...large});
  assert.equal(large.status,200);
  await page.getByText('http.fa · 73,400,320 bytes',{exact:true}).waitFor({timeout:30000});
  // A second tab owns a distinct route/snapshot and remains responsive.
  const other=await context.newPage();other.on('dialog',d=>d.accept());
  const otherUrl=await endpoint(other,'Genome FASTA');assert.notEqual(url,otherUrl);
  const concurrent=await Promise.all([send(url,2000000),send(otherUrl,3000000)]);
  assert(concurrent.every(r=>r.status===200));outcomes.push({case:'concurrent tabs',responses:concurrent});
  await page.getByText('http.fa · 2,000,000 bytes',{exact:true}).waitFor();
  await other.getByText('http.fa · 3,000,000 bytes',{exact:true}).waitFor();
  // Genome request body includes at most 64KiB multipart overhead beyond its file limit.
  const excess=await send(otherUrl,100000000+65537);outcomes.push({case:'oversize chunked',...excess});
  assert.equal(excess.status,413);
  // A smaller per-workflow route gets its own smaller transport bound.
  page.on('dialog',d=>d.accept());await page.goto(base+'/guides');
  const target=page.locator('.q-uploader').filter({hasText:'Target FASTA'});await target.waitFor();
  const targetUrl=await target.evaluate(el=>getElement(Number(el.id.slice(1))).$props.url);
  const tooBig=await send(targetUrl,2000000+65537,{contentLength:true});outcomes.push({case:'target size with Content-Length',...tooBig});
  assert.equal(tooBig.status,413);
  const stopped=await send(otherUrl,2000000,{interrupt:true});outcomes.push({case:'interrupted parser transfer',...stopped});
  await page.waitForTimeout(500);
  const health=await context.request.get(base+'/healthz');assert(health.ok());
  await other.close();
  fs.writeFileSync(dir+'/uploads.json',JSON.stringify(outcomes,null,2));
} finally {await t.close();}
