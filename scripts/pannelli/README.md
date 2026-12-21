# Pannelli 70x100 dell'Area Mercatale

Rigenera i due PDF per la stampa (`docs/pannelli/Pannello-01-espositori.pdf` e `Pannello-02-piantina.pdf`),
identici a quelli del 24/09/2026 (copie in `docs/pannelli/originali-2026-09-24/`), con i dati aggiornati.
Dal 21/12/2026 con i testi anche in inglese (settori, legenda, didascalia del QR, "Sei qui", area bar) e il
segnaposto "Sei qui" all'angolo in basso a destra dell'area Bar & Area Eventi.

```bash
pip install -r scripts/pannelli/requirements.txt        # reportlab, pdfrw
node scripts/firebase/esporta-pannelli.mjs              # dati pubblici della webapp -> data/pannelli/espositori-area-mercatale.json
python3 scripts/pannelli/genera-pannelli.py             # scrive i PDF in docs/pannelli/
```

- **Pannello 1**: posteggi assegnati dei settori A-E con il nome pubblico dell'espositore, lo stesso dell'app
  (alias o denominazione; "Espositore" per chi ha chiesto la privacy), da Firestore `pubblico/area-mercatale`.
  Il JSON esportato contiene solo stato e nome per posteggio: nessun id, nessun dato riservato.
  Tre colonne, a capo automatico dei nomi, posteggi doppi (es. D-13/14) su due righe. Se i posteggi assegnati
  aumentano e non entrano più, l'elenco viene compattato in automatico (fino all'80%, con avviso).
- **Pannello 2**: piantina ridisegnata da `data/mappa/area-mercatale-v2.svg` (ruotata, nord a sinistra);
  posizione e corpo dei numeri in `data/pannelli/etichette-mappa.json` (un posteggio nuovo riceve un numero
  centrato calcolato).
- **QR code** in basso a sinistra (4,6 cm, oltre 4 moduli di bianco): apre `https://mercati.visitmaglie.com/app/` (costante `QR_URL`);
  `--senza-qr` rimette il riquadro tratteggiato.
- Formato 700x1000 mm + 5 mm di abbondanza + segni di taglio, colori CMYK, livelli PDF (Sfondo, Intestazione,
  Contenuto, Sei qui, Legenda, Piè di pagina, Segni di taglio). Il segnaposto "Sei qui" è nel suo livello.
- Font in `fonts/` (Montserrat, Playfair Display: licenza OFL), loghi istituzionali vettoriali in `loghi/`.
- I testi fissi (es. "Circa 260 posteggi in 6 settori") sono nello script.
