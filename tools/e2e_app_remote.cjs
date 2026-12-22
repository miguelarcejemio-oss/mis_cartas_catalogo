'use strict';
// Prueba extremo a extremo SIN RED REAL del sitio construido (site/) con el código real de la app (Chromium, harness de la app).
// Uso: node tools/e2e_app_remote.cjs <raiz_del_repo_de_la_app> <directorio_site>
// Escenarios: (1) la app añade N colecciones «remoto primero» y descarga sus fragmentos del sitio: 0 × 404, hash verificado, cartas = card_count;
// (2) el sitio publica una versión con una carta nueva: la actualización llega sin APK nueva y las marcas se conservan;
// (3) con el fragmento ausente (404) la app conserva la lista guardada (modo degradado) y no pierde marcas.
// NO sustituye a la prueba en un móvil Android real.
const fs=require('fs'),path=require('path'),crypto=require('crypto'),assert=require('assert');
const [APP,SITE]=[path.resolve(process.argv[2]),path.resolve(process.argv[3])];
const {open,UI}=require(path.join(APP,'tests','harness.cjs'));
const REMOTE='https://miguelarcejemio-oss.github.io/mis_cartas_catalogo/';
const bundled=JSON.parse(fs.readFileSync(path.join(UI,'catalog','public','index.json'),'utf8'));
const siteIdx=JSON.parse(fs.readFileSync(path.join(SITE,'catalog-index.json'),'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const N=Number(process.env.E2E_N||12);
const targets=siteIdx.collections.filter(c=>c.public_checklist_file&&!c.bundled_checklist&&c.card_count>2&&c.card_count<400).slice(0,N);
(async()=>{
 const h=await open(),p=h.page,st={index:JSON.parse(JSON.stringify(siteIdx)),extra:{},log:[],missing:new Set()};
 const hd={'access-control-allow-origin':'*'};
 await h.ctx.route(u=>String(u).startsWith(REMOTE),route=>{
  const rel=route.request().url().slice(REMOTE.length).split('?')[0];st.log.push(rel);
  if(rel==='catalog-index.json')return route.fulfill({contentType:'application/json',headers:hd,body:JSON.stringify(st.index)});
  if(st.extra[rel])return route.fulfill({contentType:'application/json',headers:hd,body:st.extra[rel]});
  const f=path.join(SITE,rel);
  if(!st.missing.has(rel)&&rel.startsWith('checklists/')&&fs.existsSync(f))return route.fulfill({contentType:'application/json',headers:hd,body:fs.readFileSync(f)});
  return route.fulfill({status:404,contentType:'text/plain',headers:hd,body:'Not found'});});
 const sync=async()=>{st.log.length=0;await p.evaluate(()=>performCatalogSync(false));await p.waitForTimeout(700);return st.log.filter(x=>x.startsWith('checklists/'));};
 const info=id=>p.evaluate(id=>{const c=DB.collections.find(x=>x.id===id);return c?{cards:c.cards.length,pending:!!c.publicUpdatePending,sha:c.public_checklist_sha256||''}:null;},id);
 const out={app:APP,collections:targets.length,notFound:0,wrongCount:0,hashMismatch:0};
 await sync();
 for(const t of targets){await p.evaluate(id=>addOnlineCollection(id),t.id);await p.waitForTimeout(500);
  const i=await info(t.id);
  if(!i)out.notFound++;else{if(i.cards!==t.card_count)out.wrongCount++;if(i.sha&&i.sha!==t.public_checklist_sha256)out.hashMismatch++;}}
 // (1) marcar la primera carta de cada colección
 for(const t of targets){const full=JSON.parse(fs.readFileSync(path.join(SITE,t.public_checklist_file),'utf8'));
  await p.evaluate(([id,c])=>setCardState(id,c,{qty:2}),[t.id,full.cards[0].id]);}
 // (2) el sitio publica una versión con una carta nueva en la primera colección
 const t0=targets[0],base=JSON.parse(fs.readFileSync(path.join(SITE,t0.public_checklist_file),'utf8'));
 const nc=JSON.parse(JSON.stringify(base.cards[base.cards.length-1]));nc.id=t0.id+'-e2e-nueva';nc.n=String(base.cards.length+1);nc.player='Jugador nuevo';
 const next={...base,cards:[...base.cards,nc],card_count:base.cards.length+1};const text=JSON.stringify(next);const dig=sha(Buffer.from(text));
 const rel='checklists/'+t0.id+'-'+dig.slice(0,16)+'.json';st.extra[rel]=text;
 const e=st.index.collections.find(c=>c.id===t0.id);e.public_checklist_file=rel;e.public_checklist_sha256=dig;e.card_count=next.card_count;
 const req2=await sync();out.update_requests=req2.length;out.update_state=await info(t0.id);
 out.update_marks_kept=await p.evaluate(([id,c])=>(state[id+'_'+c]||{}).qty===2,[t0.id,base.cards[0].id]);
 // (3) fragmento anunciado y ausente: conserva la lista guardada
 const t1=targets[1],b1=JSON.parse(fs.readFileSync(path.join(SITE,t1.public_checklist_file),'utf8'));
 const n1={...b1,cards:[...b1.cards,{...b1.cards[0],id:t1.id+'-e2e-x',n:'999'}],card_count:b1.cards.length+1};const tx1=JSON.stringify(n1),d1=sha(Buffer.from(tx1));
 const e1=st.index.collections.find(c=>c.id===t1.id);e1.public_checklist_file='checklists/'+t1.id+'-'+d1.slice(0,16)+'.json';e1.public_checklist_sha256=d1;e1.card_count=n1.card_count;
 await sync();out.degraded_state=await info(t1.id);out.degraded_marks_kept=await p.evaluate(([id,c])=>(state[id+'_'+c]||{}).qty===2,[t1.id,b1.cards[0].id]);
 out.errors=h.net&&h.net.errors;await h.close();console.log(JSON.stringify(out,null,1));
 assert.strictEqual(out.notFound,0);assert.strictEqual(out.wrongCount,0);assert.strictEqual(out.hashMismatch,0);
 assert.strictEqual(out.update_state.cards,next.card_count);assert.ok(out.update_marks_kept);
 assert.strictEqual(out.degraded_state.cards,b1.cards.length);assert.ok(out.degraded_marks_kept);
 console.log('E2E OK');
})().catch(e=>{console.error('E2E FALLO',e.message||e);process.exit(1)});
