// Actual process restart loses volatile operation/upload state and never resumes a worker.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {launch,upload} from './helpers.mjs';
const t=await launch(),{page,context,dir}=t;
const base=process.env.SITE_URL,controls=process.env.RESTART_CONTROLS,container=process.env.TEST_CONTAINER;
assert(base&&controls&&container);
page.on('dialog',d=>d.accept());
try {
  await page.goto(base+'/genomes');
  await upload(page,'Genome FASTA','restart.fa','>chr\nACGTACGT\n');await page.getByText('restart.fa ·').waitFor();
  await page.getByRole('textbox',{name:'Genome ID',exact:true}).fill('restart');
  await page.getByRole('textbox',{name:'Display name',exact:true}).fill('Restart aborted test');
  await page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).click();
  for(let i=0;i<200&&!fs.existsSync(controls+'/started-restart.json');i++)await page.waitForTimeout(25);
  const started=JSON.parse(fs.readFileSync(controls+'/started-restart.json'));
  const mtime=fs.statSync(controls+'/started-restart.json').mtimeMs;
  // Expire this owned fixture before restart: the new process must sweep its orphan snapshot.
  execFileSync('docker',['exec',container,'python3','-c',
    "import pathlib,json,sys;p=pathlib.Path(sys.argv[1]).parent/'lease.json';v=json.loads(p.read_text());v['expires']=0;p.write_text(json.dumps(v))",started.fasta]);
  execFileSync('docker',['restart','-t','1',container]);
  for(let i=0;i<200;i++){
    try{if((await context.request.get(base+'/healthz',{timeout:500})).ok())break;}catch{}
    await page.waitForTimeout(50);
  }
  await page.goto(base+'/genomes');await page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).waitFor();
  assert(await page.getByRole('button',{name:'Prepare and publish uploaded genome',exact:true}).isEnabled());
  assert.equal(await page.getByText('No file uploaded',{exact:true}).count(),2);
  await page.getByText('Reload test',{exact:true}).waitFor();await page.getByText('Disconnect test',{exact:true}).waitFor();
  assert(!fs.existsSync(controls+'/finished-restart'));
  assert.equal(fs.statSync(controls+'/started-restart.json').mtimeMs,mtime);
  execFileSync('docker',['exec',container,'python3','-c',"import pathlib,sys;assert not pathlib.Path(sys.argv[1]).exists()",started.fasta]);
  fs.writeFileSync(dir+'/restart.json',JSON.stringify({passed:true,volatileLockReset:true,noResubmit:true,orphanExpired:true,publishedGenomesRetained:true}));
} finally {await t.close();}
