// Ejecuta las funciones REALES de contadores de la app (owned/count/collectionCards, migrateChecklistState).
// Uso: node app_counters_runner.js <directorio_de_la_app>   (JSON por stdin: {collections, state, verified})
// Devuelve, por colección, count() y owned() y el estado tras migrar alias. No toca datos personales.
const fs = require('fs'), path = require('path');
const dir = process.argv[2];
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
global.window = { MIS_CARTAS_MEGACRACKS_VERIFIED: input.verified || [] };
new Function('window', fs.readFileSync(path.join(dir, 'checklist-policy.js'), 'utf8'))(global.window);
const app = fs.readFileSync(path.join(dir, 'app.js'), 'utf8');
function between(a, b) { const i = app.indexOf(a), j = app.indexOf(b, i + 1); if (i < 0 || j < 0) throw new Error('app.js no contiene ' + a + ' / ' + b); return app.slice(i, j); }
function line(a) { const i = app.indexOf(a); if (i < 0) throw new Error('app.js no contiene ' + a); return app.slice(i, app.indexOf('\n', i)); }
const src = [
  'const MEGACRACKS_VERIFIED=window.MIS_CARTAS_MEGACRACKS_VERIFIED||[];',
  line('function normalizeCatalogText'),
  line('function canonicalSection'),
  between('const legacyAliasCache', 'function setCardState'),
  between('function savedLegacyCards', 'function totalValue'),
  between('function migrateChecklistState', 'function resolveChecklistReview'),
].join('\n');
if (input.op === 'admit') {
  // Pares {old,new}: ¿admite la app (código real) sustituir la lista guardada por la nueva?
  const policy = global.window.ChecklistPolicy;
  const adm = between('function validCatalogCollections', 'function normalizeCatalogPayload') + between('function canReplaceChecklist', 'function migrateChecklistState');
  const canReplace = new Function('window', adm + ';return canReplaceChecklist;')(global.window);
  const results = input.pairs.map(p => ({ id: p.old.id, compatible: policy.compatible(p.old, p.new), canReplace: canReplace(p.old, p.new) }));
  process.stdout.write(JSON.stringify({ results }));
  process.exit(0);
}
const DB = { collections: input.collections };
const state = input.state;
const api = new Function('DB', 'state', 'save', 'window',
  src + ';return {count,owned,collectionCards,migrateChecklistState};')(DB, state, () => true, global.window);
const out = { before: {}, after: {}, state: null };
for (const c of DB.collections) out.before[c.id] = { count: api.count(c), owned: api.owned(c), cards: api.collectionCards(c).length };
if (input.migrate) {
  api.migrateChecklistState();
  for (const c of DB.collections) out.after[c.id] = { count: api.count(c), owned: api.owned(c), cards: api.collectionCards(c).length };
  out.state = state;
}
process.stdout.write(JSON.stringify(out));
