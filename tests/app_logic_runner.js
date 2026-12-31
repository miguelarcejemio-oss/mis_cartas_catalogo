// Ejecuta la lógica REAL de la app (no un modelo) para las pruebas de tests/test_catalog_app_logic.py.
// Uso: node app_logic_runner.js <directorio_con_checklist-policy.js_y_app.js>  (JSON por stdin)
// Ese código NO está en este repositorio: es el de la app, aportado por quien tenga el proyecto.
const fs = require('fs'), path = require('path');
const dir = process.argv[2];
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
global.window = {};
new Function('window', fs.readFileSync(path.join(dir, 'checklist-policy.js'), 'utf8'))(global.window);
const policy = global.window.ChecklistPolicy;
const app = fs.readFileSync(path.join(dir, 'app.js'), 'utf8');
function between(a, b) { const i = app.indexOf(a), j = app.indexOf(b); if (i < 0 || j < 0) throw new Error('app.js no contiene ' + a); return app.slice(i, j); }
let out;
if (input.op === 'compatible') {
  out = { result: policy.compatible(input.old, input.new) };
} else if (input.op === 'canReplace') {
  const src = between('function validCatalogCollections', 'function normalizeCatalogPayload') + between('function canReplaceChecklist', 'function migrateChecklistState');
  const fn = new Function('window', src + ';return canReplaceChecklist;')(global.window);
  out = { result: fn(input.old, input.new) };
} else if (input.op === 'migrate') {
  const src = between('function migrateChecklistState', 'function resolveChecklistReview');
  const state = input.state, DB = { collections: input.collections };
  new Function('DB', 'state', 'save', src + ';migrateChecklistState();')(DB, state, () => {});
  out = { state };
} else throw new Error('op desconocida');
process.stdout.write(JSON.stringify(out));
