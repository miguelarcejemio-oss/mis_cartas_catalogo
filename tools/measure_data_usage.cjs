'use strict';
// Mide los bytes que la app descarga (código real, Chromium, red simulada con el sitio construido) en:
//  A) primera apertura (perfil limpio)  B) segunda apertura sin cambios  C) el usuario añade colecciones  D) apertura posterior sin cambios
//  E) el sitio publica el catálogo candidato (corrección de texto en 2 fragmentos): coste de la actualización y marcas conservadas.
// Uso: node tools/measure_data_usage.cjs <raiz_del_repo_de_la_app> <sitio_antes> <sitio_despues>
// «gzip» estima lo que GitHub Pages enviaría comprimido (Content-Encoding: gzip). NO sustituye a una medición en el móvil real.
const fs=require('fs'),path=require('path'),zlib=require('zlib'),assert=require('assert');
const [APP,BEFORE,AFTER]=process.argv.slice(2,5).map(p=>path.resolve(p));
const crypto=require('crypto'),os=require('os');
const {open,UI}=require(path.join(APP,'tests','harness.cjs'));
const REMOTE='https://miguelarcejemio-oss.github.io/mis_cartas_catalogo/';
(async()=>{
 const h=await open(),p=h.page;let site=BEFORE;const log=[];let missing=new Set();
 const hd={'access-control-allow-origin':'*'};
 await h.ctx.route(u=>String(u).startsWith(REMOTE),route=>{
  const rel=route.request().url().slice(REMOTE.length).split('?')[0];
  const f=path.join(site,rel);
  if(!rel||!fs.existsSync(f)||missing.has(rel)){log.push({rel,raw:0,gz:0,status:404});return route.fulfill({status:404,headers:hd,body:'Not found'});}
  const body=fs.readFileSync(f);log.push({rel,raw:body.length,gz:zlib.gzipSync(body,{level:6}).length,status:200});
  return route.fulfill({contentType:'application/json',headers:hd,body});});
 const phase=async(name,fn)=>{log.length=0;await fn();await p.waitForTimeout(900);
  const by=l=>({requests:l.length,raw_kB:+(l.reduce((a,x)=>a+x.raw,0)/1024).toFixed(1),gzip_kB:+(l.reduce((a,x)=>a+x.gz,0)/1024).toFixed(1)});
  const sh=log.filter(x=>x.rel.startsWith('checklists/')),idx=log.filter(x=>x.rel==='catalog-index.json'),full=log.filter(x=>x.rel==='catalogo.json');
  return {phase:name,total:by(log),index:by(idx),fragments:by(sh),catalogo_json_completo:by(full),files:log.map(x=>x.rel).filter(x=>x!=='catalog-index.json').slice(0,20)};};
 const sync=()=>p.evaluate(()=>performCatalogSync(false));
 const out=[];
 out.push(await phase('A primera apertura (perfil limpio)',sync));
 out.push(await phase('B segunda apertura, sin cambios',sync));
 const idx0=JSON.parse(fs.readFileSync(path.join(AFTER,'catalog-index.json'),'utf8'));
 const remoteOnly=idx0.collections.find(e=>e.public_checklist_file&&!e.bundled_checklist&&/^bandai-one-piece-op/.test(e.id)&&e.card_count>40&&e.card_count<300);
 const ids=['panini-megacracks-2526','panini-megacracks-2021','pokemon-sv-151-2023','pokemon-tcgdex-smp',remoteOnly.id];
 out.push(await phase('C el usuario añade 5 colecciones',async()=>{for(const id of ids){await p.evaluate(id=>addOnlineCollection(id),id);await p.waitForTimeout(500);}}));
 const info=id=>p.evaluate(id=>{const c=DB.collections.find(x=>x.id===id);return c?{cards:c.cards.length,pending:(c.pendingCards||[]).length,v:c.checklistVersion,sha:(c.public_checklist_sha256||'').slice(0,12),pu:!!c.publicUpdatePending}:null;},id);
 const before={};for(const id of ids)before[id]=await info(id);
 // marcas del usuario en la carta corregida de cada colección y en otra cualquiera
 const markCard={'panini-megacracks-2526':'panini-megacracks-2526-314bis','panini-megacracks-2021':'panini-megacracks-2021-56e6ede2d68ea3b3d859'};
 for(const [id,c] of Object.entries(markCard))await p.evaluate(([id,c])=>setCardState(id,c,{qty:3}),[id,c]);
 out.push(await phase('D apertura posterior, sin cambios (con 5 colecciones añadidas)',sync));
 site=AFTER;
 out.push(await phase('E el sitio publica el catálogo candidato',sync));
 out.push(await phase('F apertura posterior a la actualización, sin cambios',sync));
 const after={};for(const id of ids)after[id]=await info(id);
 const res=await p.evaluate(()=>({n2526:(DB.collections.find(x=>x.id==='panini-megacracks-2526').cards.find(c=>c.id==='panini-megacracks-2526-314bis')||{}).player,
   n2021:(DB.collections.find(x=>x.id==='panini-megacracks-2021').cards.find(c=>c.id==='panini-megacracks-2021-56e6ede2d68ea3b3d859')||{}).player,
   q2526:(state['panini-megacracks-2526_panini-megacracks-2526-314bis']||{}).qty,q2021:(state['panini-megacracks-2021_panini-megacracks-2021-56e6ede2d68ea3b3d859']||{}).qty}));
 // G: actualización real de UNA colección «solo remota»: se copia el sitio candidato y se cambia un nombre en su fragmento
 const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'site-g-'));fs.cpSync(AFTER,tmp,{recursive:true});
 const ip=path.join(tmp,'catalog-index.json'),ix=JSON.parse(fs.readFileSync(ip,'utf8')),en=ix.collections.find(e=>e.id===remoteOnly.id);
 const sh=JSON.parse(fs.readFileSync(path.join(tmp,en.public_checklist_file),'utf8'));const orig=sh.cards[0].player;sh.cards[0].player=orig+' (corregido)';sh.checklistVersion=typeof sh.checklistVersion==='number'?sh.checklistVersion+1:sh.checklistVersion;
 const txt=JSON.stringify(sh)+'\n',hh=crypto.createHash('sha256').update(txt).digest('hex'),nf='checklists/'+remoteOnly.id+'-'+hh.slice(0,16)+'.json';
 fs.writeFileSync(path.join(tmp,nf),txt);en.public_checklist_file=nf;en.public_checklist_sha256=hh;fs.writeFileSync(ip,JSON.stringify(ix));
 await p.evaluate(([id,c])=>setCardState(id,c,{qty:2}),[remoteOnly.id,sh.cards[1].id]);
 site=tmp;out.push(await phase('G cambia el fragmento de UNA colección remota (la del usuario)',sync));
 out.push(await phase('H apertura posterior, sin cambios',sync));
 const g=await p.evaluate(([id,c])=>({first:DB.collections.find(x=>x.id===id).cards[0].player,q:(state[id+'_'+c]||{}).qty}),[remoteOnly.id,sh.cards[1].id]);
 const result={app:APP,note:'gzip = estimación de lo que enviaría GitHub Pages comprimido; no sustituye la medición en el móvil',phases:out,collections_before:before,collections_after:after,corrected_in_app:res,remote_only_update:{id:remoteOnly.id,first_card_after:g.first,mark_kept:g.q}};
 console.log(JSON.stringify(result,null,1));await h.close();
 const f=out.find(x=>x.phase.startsWith('G')),A=out[0],B=out[1];
 assert.ok(out.every(x=>x.catalogo_json_completo.requests===0),'nunca se descarga catalogo.json completo');
 assert.strictEqual(B.fragments.requests,0);assert.strictEqual(f.fragments.requests,1,'se descarga un único fragmento');
 assert.strictEqual(g.first,orig+' (corregido)');assert.strictEqual(g.q,2,'la marca del usuario se conserva');
 assert.strictEqual(res.q2526,3);assert.strictEqual(res.q2021,3,'marcas conservadas en las dos cartas corregidas');
 console.log('MEDICION OK');
})().catch(e=>{console.error('FALLO',e.message||e);process.exit(1)});
