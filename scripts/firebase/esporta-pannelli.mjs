// Esporta i dati per i pannelli 70x100 (scripts/pannelli/genera-pannelli.py) dagli stessi dati
// pubblici che usa la webapp: documento Firestore `pubblico/area-mercatale`.
// Scrive data/pannelli/espositori-area-mercatale.json con, per ogni posteggio, lo stato e il nome
// pubblico (stessa regola dell'app, nomePubblico in app-src/src/dati.js: riservato -> "Espositore",
// altrimenti alias o denominazione). Nessun id e nessun dato riservato: il repo è pubblico.
//
//   node scripts/firebase/esporta-pannelli.mjs
import { writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { db, ROOT } from './lib.mjs';

const MERCATO = 'area-mercatale';
const snap = await db.doc(`pubblico/${MERCATO}`).get();
if (!snap.exists) {
  console.error(`Documento pubblico/${MERCATO} non trovato.`);
  process.exit(1);
}
const pub = snap.data();
const espositori = pub.espositori || {};
const nomePubblico = (e) => (e ? (e.riservato ? 'Espositore' : (e.alias && e.alias.trim()) || e.denominazione || '') : '');
const posteggi = {};
for (const [id, p] of Object.entries(pub.posteggi || {}).sort(([a], [b]) => a.localeCompare(b, 'it', { numeric: true }))) {
  const assegnato = p.stato === 'assegnato' && p.espositoreId;
  posteggi[id] = assegnato ? { stato: 'assegnato', nome: nomePubblico(espositori[p.espositoreId]) || 'Espositore' } : { stato: p.stato || 'vacante' };
}
const oggi = new Date();
const dataLocale = `${oggi.getFullYear()}-${String(oggi.getMonth() + 1).padStart(2, '0')}-${String(oggi.getDate()).padStart(2, '0')}`;
const out = {
  _nota: 'Generato da scripts/firebase/esporta-pannelli.mjs da Firestore pubblico/' + MERCATO + '. Non modificare a mano.',
  mercato: MERCATO,
  esportato: dataLocale,
  posteggi,
};
mkdirSync(join(ROOT, 'data', 'pannelli'), { recursive: true });
const dest = join(ROOT, 'data', 'pannelli', 'espositori-area-mercatale.json');
writeFileSync(dest, JSON.stringify(out, null, 1) + '\n');
const assegnati = Object.values(posteggi).filter((p) => p.stato === 'assegnato').length;
console.log(`Scritto ${dest}: ${Object.keys(posteggi).length} posteggi (${assegnati} assegnati).`);
process.exit(0);
