#!/usr/bin/env python3
"""Genera i due pannelli 70x100 dell'Area Mercatale (PDF vettoriali per la stampa).

  Pannello 1 - Gli espositori: elenco per settore dei posteggi assegnati, dai dati
               pubblici della webapp (Firestore `pubblico/area-mercatale`).
  Pannello 2 - La piantina: mappa ridisegnata da data/mappa/area-mercatale-v2.svg.

Ricostruito il 18/12/2026 dai PDF originali del 24/09/2026 (stessa impaginazione,
stessi colori CMYK, stessi font, stessi livelli). Uso:

  node scripts/firebase/esporta-pannelli.mjs      # aggiorna data/pannelli/espositori-area-mercatale.json
  python3 scripts/pannelli/genera-pannelli.py     # scrive i PDF in docs/pannelli/

Dipendenze Python: reportlab, pdfrw (pip install -r scripts/pannelli/requirements.txt).
Formato: 700 x 1000 mm al vivo + 5 mm di abbondanza + 12 mm per i segni di taglio.
"""
import argparse
import itertools
import json
import re
from pathlib import Path

from pdfrw import PdfDict, PdfName, PdfReader, PdfString, PdfWriter
from pdfrw.buildxobj import pagexobj
from pdfrw.toreportlab import makerl
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import CMYKColor
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.pdfgen.canvas import FILL_NON_ZERO

QUI = Path(__file__).resolve().parent
ROOT = QUI.parent.parent
DATI_ESPOSITORI = ROOT / 'data/pannelli/espositori-area-mercatale.json'
DATI_ETICHETTE = ROOT / 'data/pannelli/etichette-mappa.json'
SVG_MAPPA = ROOT / 'data/mappa/area-mercatale-v2.svg'
USCITA = ROOT / 'docs/pannelli'
QR_URL = 'https://mercati.visitmaglie.com/app/'   # indirizzo aperto dal QR code (vuoto = segnaposto)

# ---------------------------------------------------------------- formato
W, H = 734 * mm, 1034 * mm          # 700x1000 + 2x17 mm (5 abbondanza + 12 segni di taglio)
ABB = 12 * mm                       # bordo della pagina -> abbondanza
TAGLIO = 17 * mm                    # bordo della pagina -> formato finito
MX = 42 * mm                        # margine del contenuto (25 mm dal formato finito)
CW = W - 2 * MX                     # larghezza utile: 650 mm

# ---------------------------------------------------------------- colori (CMYK come negli originali)
def cmyk(c, m, y, k):
    return CMYKColor(c, m, y, k)

SABBIA = cmyk(0, .02, .053, .039)         # #f5f0e8
SABBIA_SCURA = cmyk(0, .039, .138, .09)   # #e8dfc8
BORDO = cmyk(0, .074, .185, .153)         # #d8c8b0
TERRA = cmyk(0, .295, .574, .761)         # #3d2b1a
TERRA_TESTO = cmyk(0, .341, .682, .827)   # #2c1d0e
TERRA_MEDIO = cmyk(0, .252, .402, .58)    # #6b5040
TERRA_CHIARO = cmyk(0, .169, .273, .396)  # #9a8070
OCRA = cmyk(0, .33, .79, .216)            # #c8862a
OCRA_CHIARO = cmyk(0, .31, .703, .09)     # #e8a045
BIANCO = cmyk(0, 0, 0, 0)
NERO = cmyk(0, 0, 0, 1)
REGISTRO = cmyk(1, 1, 1, 1)
VERDE_AIUOLE = cmyk(.198, 0, .335, .227)  # #9ec583
ALTRE = cmyk(0, .026, .069, .09)
ALTRE_BORDO = cmyk(0, .04, .1, .216)

SETTORI = {  # nome sul pannello 1, colore del quadratino (pannello 1), colore in piantina (pannello 2), nome inglese
    'A': ('ABBIGLIAMENTO E BIANCHERIA', cmyk(0, .714, 0, .122), cmyk(0, .37, 0, .067), 'Clothing and household linen'),
    'B': ('ABBIGLIAMENTO USATO', cmyk(.6, .333, 0, 0), cmyk(.329, .184, 0, 0), 'Second-hand clothing'),
    'C': ('ALIMENTARI', cmyk(0, .396, .71, 0), cmyk(0, .22, .392, 0), 'Food'),
    'D': ('CALZATURE', cmyk(.769, .769, 0, 0), cmyk(.424, .424, 0, 0), 'Footwear'),
    'E': ('CASALINGHI, FERRAMENTA E FIORI', cmyk(.833, 0, .833, .2), cmyk(.414, 0, .414, .11), 'Housewares, hardware and flowers'),
}

# ---------------------------------------------------------------- font
FONT = {
    'xb': 'Montserrat-ExtraBold', 'md': 'Montserrat-Medium', 'rg': 'Montserrat-Regular',
    'pb': 'PlayfairDisplay-Bold', 'pbi': 'PlayfairDisplay-BoldItalic', 'pi': 'PlayfairDisplay-Italic',
    'bd': 'Montserrat-Bold', 'it': 'Montserrat-Italic',
}


def registra_font():
    for nome in FONT.values():
        pdfmetrics.registerFont(TTFont(nome, str(QUI / 'fonts' / f'{nome}.ttf')))


def larg(testo, f, corpo, spazio=0):
    return pdfmetrics.stringWidth(testo, FONT[f], corpo) + spazio * max(len(testo) - 1, 0)


# ---------------------------------------------------------------- strumenti di disegno
class Pannello:
    def __init__(self, percorso, titolo, livelli):
        self.percorso = percorso
        self.livelli = livelli
        self.c = rl_canvas.Canvas(str(percorso), pagesize=(W, H), pageCompression=1, invariant=1,
                                  initialFontName=FONT['xb'], initialFontSize=12)
        self.c.setTitle(titolo)
        self.c.setAuthor('3seizero')
        self.c.setSubject('Area Mercatale di Maglie')
        self.c.setCreator('anonymous')
        self.c.setPageCompression(1)

    def livello(self, nome):
        self.c._code.append(f'/OC /oc{self.livelli.index(nome)} BDC')

    def fine_livello(self):
        self.c._code.append('EMC')

    def testo(self, x, y, s, f, corpo, colore, spazio=0):
        t = self.c.beginText()
        t.setTextOrigin(x, y)
        t.setCharSpace(spazio)
        t.setFillColor(colore)
        t.setFont(FONT[f], corpo, corpo * 1.2)
        t.textOut(s)
        self.c.drawText(t)

    def testo_dx(self, xdx, y, s, f, corpo, colore, spazio=0):
        self.testo(xdx - larg(s, f, corpo, spazio), y, s, f, corpo, colore, spazio)

    def testo_centro(self, xc, y, s, f, corpo, colore, spazio=0):
        self.testo(xc - larg(s, f, corpo, spazio) / 2, y, s, f, corpo, colore, spazio)

    def box(self, x, y, w, h, r, riemp=None, tratto=None, spessore=None):
        c = self.c
        if riemp is not None:
            c.setFillColor(riemp)
        if tratto is not None:
            c.setStrokeColor(tratto)
            c.setLineWidth(spessore)
        c.roundRect(x, y, w, h, r, stroke=1 if tratto is not None else 0, fill=1 if riemp is not None else 0)

    def linea(self, x1, y1, x2, y2, colore, spessore):
        self.c.setStrokeColor(colore)
        self.c.setLineWidth(spessore)
        self.c.line(x1, y1, x2, y2)

    def salva(self):
        self.c.showPage()
        self.c.save()
        aggiungi_livelli(self.percorso, self.livelli)


def aggiungi_livelli(percorso, livelli):
    """Registra i livelli (Optional Content) usati dai marcatori /OC nel contenuto della pagina."""
    pdf = PdfReader(str(percorso))
    ocgs = [PdfDict(Type=PdfName.OCG, Name=PdfString.encode(nome)) for nome in livelli]
    pdf.Root.OCProperties = PdfDict(OCGs=ocgs, D=PdfDict(Name=PdfString.encode('Livelli'), ON=ocgs, Order=ocgs))
    pagina = pdf.pages[0]
    pagina.Resources.Properties = PdfDict(**{f'oc{i}': o for i, o in enumerate(ocgs)})
    pagina.BleedBox = [ABB, ABB, W - ABB, H - ABB]
    pagina.TrimBox = [TAGLIO, TAGLIO, W - TAGLIO, H - TAGLIO]   # formato finito 700x1000 mm
    PdfWriter(str(percorso), trailer=pdf, compress=True).write()


# ---------------------------------------------------------------- parti comuni
def sfondo(p):
    p.livello('Sfondo')
    p.c.setFillColor(SABBIA)
    p.c.rect(ABB, ABB, W - 2 * ABB, H - 2 * ABB, stroke=0, fill=1)
    p.fine_livello()


def logo_mercati(c):
    """Marchio Area Mercatale: sole, tre tende e due pali."""
    c.setFillColor(OCRA_CHIARO)
    path = c.beginPath()
    path.moveTo(151.5478, 2777.403)
    path.curveTo(151.5478, 2804.321, 173.369, 2826.142, 200.2868, 2826.142)
    path.curveTo(227.2046, 2826.142, 249.0257, 2804.321, 249.0257, 2777.403)
    path.close()
    c.drawPath(path, stroke=0, fill=1, fillMode=FILL_NON_ZERO)
    for x0, col in ((119.0551, TERRA), (174.5634, OCRA), (230.0717, TERRA)):
        c.setFillColor(col)
        path = c.beginPath()
        path.moveTo(x0, 2767.249)
        path.lineTo(x0 + 51.4467, 2767.249)
        path.lineTo(x0 + 51.4467, 2748.972)
        path.curveTo(x0 + 51.4467, 2734.765, x0 + 39.93, 2723.248, x0 + 25.7234, 2723.248)
        path.curveTo(x0 + 11.5168, 2723.248, x0, 2734.765, x0, 2748.972)
        path.close()
        c.drawPath(path, stroke=0, fill=1, fillMode=FILL_NON_ZERO)
    for x in (127.1783, 273.3952):
        c.setLineCap(0)
        c.setStrokeColor(TERRA)
        c.setLineWidth(10.15395)
        path = c.beginPath()
        path.moveTo(x, 2736.787)
        path.lineTo(x, 2690.079)
        c.drawPath(path, stroke=1, fill=0)
    c.setLineCap(0)


def intestazione(p, loghi):
    c = p.c
    p.livello('Intestazione')
    logo_mercati(c)
    p.testo(307.0302, 2755.276, 'AREA MERCATALE', 'xb', 48, TERRA, 5.8)
    p.testo(307.0302, 2695.748, 'MAGLIE', 'md', 38, OCRA, 16)
    for y, s in ((2773.417, 'Finanziato dalla Provincia di Lecce'),
                 (2747.906, 'nell\u2019ambito del Progetto Pilota'),
                 (2722.394, '\u201cSAL.E\u201d - SALento d\u2019amarE')):
        p.testo_dx(MX + CW, y, s, 'rg', 21, TERRA_MEDIO)
    scala = 50 * mm / 167.039993
    for nome, x in (('provincia', 1414.581), ('comune', 1252.241)):
        c.saveState()
        c.transform(scala, 0, 0, scala, x, 947 * mm)
        c.doForm(makerl(c, loghi[nome]))
        c.restoreState()
    p.linea(MX, 933 * mm, MX + CW, 933 * mm, OCRA, 0.8 * mm)
    p.fine_livello()


def titolo(p, prima, corsivo, dopo, inglese):
    x, y = MX, 893 * mm
    p.testo(x, y, prima, 'pb', 100, TERRA)
    x += larg(prima, 'pb', 100)
    p.testo(x, y, corsivo, 'pbi', 100, OCRA)
    x += larg(corsivo, 'pbi', 100)
    if dopo:
        p.testo(x, y, dopo, 'pb', 100, TERRA)
        x += larg(dopo, 'pb', 100)
    p.testo(x + 12 * mm, y, inglese, 'pi', 42, TERRA_MEDIO)


def piede(p, righe_it, righe_en):
    c = p.c
    p.livello('Piè di pagina')
    c.setFillColor(TERRA)
    c.rect(ABB, ABB, W - 2 * ABB, 101 * mm, stroke=0, fill=1)
    p.box(MX, 44 * mm, 60 * mm, 60 * mm, 2 * mm, riemp=BIANCO)
    if QR_URL:
        qr_code(c, QR_URL, MX + 7 * mm, 51 * mm, 46 * mm)   # 7 mm di bianco intorno (oltre 4 moduli)
    else:   # segnaposto originale
        c.setStrokeColor(TERRA_CHIARO)
        c.setLineWidth(0.4 * mm)
        c.setDash(2 * mm, 1.5 * mm)
        c.rect(MX + 4 * mm, 48 * mm, 52 * mm, 52 * mm, stroke=1, fill=0)
        c.setDash()
        p.testo_centro(MX + 30 * mm, 76 * mm, 'QR CODE', 'bd', 20, TERRA_CHIARO, 2)
        p.testo_centro(MX + 30 * mm, 67 * mm, '6 \u00d7 6 cm', 'rg', 18, TERRA_CHIARO)
    for i, s in enumerate(('Inquadra per aprire', 'la mappa live', 'sul telefono')):
        p.testo(110 * mm, 95 * mm - i * 10.5 * mm, s, 'rg', 26, SABBIA)
    for i, s in enumerate(('Scan to open the live map', 'on your phone')):   # inglese (21/12/2026)
        p.testo(110 * mm, 59 * mm - i * 10 * mm, s, 'it', 24, SABBIA_SCURA)
    dx = MX + CW
    for y, s in zip((253.6373, 222.683), righe_it):
        p.testo_dx(dx, y, s, 'rg', 26, BIANCO)
    for y, s in zip((183.2247, 152.2704), righe_en):
        p.testo_dx(dx, y, s, 'it', 26, SABBIA_SCURA)
    p.linea(MX, 39 * mm, dx, 39 * mm, TERRA_MEDIO, 0.3 * mm)
    p.testo(MX, 30 * mm, 'Area Mercatale di Maglie - Comune di Maglie \u00b7 Sportello Unico Attivit\u00e0 Produttive',
            'md', 20, SABBIA_SCURA)
    p.fine_livello()


def qr_code(c, url, x, y, lato):
    """QR code vettoriale (moduli pieni color terra), correzione d'errore M."""
    q = QrCodeWidget(url, barLevel='M', barBorder=0, barFillColor=TERRA, barStrokeColor=TERRA,
                     barStrokeWidth=0)
    x0, y0, x1, y1 = q.getBounds()
    d = Drawing(lato, lato, transform=[lato / (x1 - x0), 0, 0, lato / (y1 - y0), 0, 0])
    d.add(q)
    renderPDF.draw(d, c, x, y)


def segni_taglio(p, didascalia):
    c = p.c
    p.livello('Segni di taglio')
    c.setStrokeColor(REGISTRO)
    c.setLineWidth(0.1 * mm)
    a, b = 2 * mm, 11 * mm      # i segni vanno da 2 a 11 mm dal bordo della pagina
    t, tx, ty = TAGLIO, W - TAGLIO, H - TAGLIO
    for x1, y1, x2, y2 in ((b, ty, a, ty), (t, H - b, t, H - a), (b, t, a, t), (t, b, t, a),
                           (W - b, ty, W - a, ty), (tx, H - b, tx, H - a), (W - b, t, W - a, t), (tx, b, tx, a)):
        path = c.beginPath()
        path.moveTo(x1, y1)
        path.lineTo(x2, y2)
        c.drawPath(path, stroke=1, fill=0)
    p.testo(TAGLIO, 4 * mm, didascalia, 'rg', 9, REGISTRO)
    p.fine_livello()


def carica_loghi():
    d = QUI / 'loghi'
    return {'comune': pagexobj(PdfReader(str(d / 'ComuneMaglie.pdf')).pages[0]),
            'provincia': pagexobj(PdfReader(str(d / 'ProvLE.pdf')).pages[0])}


# ---------------------------------------------------------------- Pannello 1: gli espositori
COL_W = (CW - 2 * 9 * mm) / 3   # tre colonne con 9 mm di spazio
COL_Y0, COL_Y1 = 164.8 * mm, 884 * mm
PAD = 6 * mm
RIGA_MIN = 10.8 * mm            # altezza del riquadro codice per un posteggio
COD_PASSO = 10.2 * mm           # passo tra due codici nello stesso riquadro (posteggi doppi)
INTERLINEA = 8.8 * mm
TESTATA_EN = 5.6 * mm          # spazio in più sotto la testata di settore per il nome inglese


def chiave_posteggio(pid):
    sett, _, num = pid.partition('-')
    m = re.match(r'(\d+)(.*)', num)
    return (sett, int(m.group(1)) if m else 0, m.group(2) if m else num)


def righe_nome(nome, ncodici, larghezza, corpo=21):
    """A capo bilanciato: il numero di righe è quello minimo (o il numero di codici), le righe
    sono scelte in modo che la più lunga sia la più corta possibile."""
    n = len(simpleSplit(nome, FONT['rg'], corpo, larghezza))
    parole = nome.split()
    n = min(n, len(parole)) if parole else 1
    if n <= 1 and ncodici > 1 and len(parole) > 1:
        k = (len(parole) + 1) // 2      # nome corto su un posteggio doppio: metà parole per riga
        return [' '.join(parole[:k]), ' '.join(parole[k:])]
    if n <= 1:
        return [nome]
    migliore = None
    for tagli in itertools.combinations(range(1, len(parole)), n - 1):
        b = (0,) + tagli + (len(parole),)
        righe = [' '.join(parole[b[i]:b[i + 1]]) for i in range(n)]
        lung = max(larg(r, 'rg', corpo) for r in righe)
        if migliore is None or lung < migliore[0] - 1e-9:
            migliore = (lung, righe)
    return migliore[1]


def prepara_righe(dati):
    """Posteggi assegnati dei settori A-E con il nome pubblico (stesso nome mostrato dall'app)."""
    righe = {}
    for pid, info in dati['posteggi'].items():
        if info.get('stato') != 'assegnato':
            continue
        sett = pid.split('-')[0]
        if sett not in SETTORI:
            continue
        nome = (info.get('nome') or '').strip() or 'Espositore'
        righe.setdefault(sett, []).append((chiave_posteggio(pid), pid, nome))
    for sett in righe:
        righe[sett].sort()
    return righe


class _Nulla:
    """Sostituto del pannello per le prove di impaginazione: non disegna nulla."""
    def __getattr__(self, _):
        return lambda *a, **k: None


def elenco_espositori(p, righe, k):
    """Impagina l'elenco con fattore di compattezza k (1 = come l'originale). False se non entra."""
    colonne = [MX + i * (COL_W + 9 * mm) for i in range(3)]
    c_cod, c_nome = 30 * k, 21 * k
    riga_min, passo, interl, aria = RIGA_MIN * k, COD_PASSO * k, INTERLINEA * k, 1.6 * mm * k

    def colonna(i):   # il riquadro bianco si disegna quando la colonna viene usata
        x = colonne[i]
        p.box(x, COL_Y0, COL_W, COL_Y1 - COL_Y0, 5 * mm, riemp=BIANCO)
        p.box(x, COL_Y0, COL_W, COL_Y1 - COL_Y0, 5 * mm, tratto=BORDO, spessore=0.4 * mm)
        return x

    colonna(0)
    # riquadro del codice largo quanto la lettera e il numero piu' larghi (+ margini)
    codici_tutti = [cod for el in righe.values() for _, pid, _ in el for cod in pid.split('-', 1)[1].split('/')]
    cod_w = (4.4 * mm + 3 * mm + max(larg(s, 'xb', c_cod) for s in righe)
             + max(larg(cod, 'xb', c_cod) for cod in codici_tutti))
    nome_x = cod_w + 3 * mm
    nome_w = COL_W - 2 * PAD - nome_x
    limite = COL_Y0 + PAD - 0.8 * mm - 0.01   # tolleranza per gli arrotondamenti

    def misura(pid, nome):
        codici = pid.split('-', 1)[1].split('/')
        rn = righe_nome(nome, len(codici), nome_w, c_nome)
        box_h = riga_min + (len(codici) - 1) * passo
        return codici, rn, box_h, max(box_h, len(rn) * interl) + aria

    def testata(x, y, sett):
        nome, colore, _, inglese = SETTORI[sett]
        bx, by = x + PAD, y - 13 * mm
        p.box(bx, by, 13 * mm, 13 * mm, 2 * mm, riemp=colore)
        p.testo_centro(bx + 6.5 * mm, by + 2.6 * mm, sett, 'xb', 30, BIANCO)
        p.testo(bx + 17 * mm, by + 3.1 * mm, nome, 'bd', 26, TERRA, 1.1)
        p.testo(bx + 17 * mm, by - 5.4 * mm, inglese, 'pi', 24, TERRA_MEDIO)   # nome in inglese (21/12/2026)
        yl = by - 4 * mm - TESTATA_EN
        p.linea(x + PAD, yl, x + COL_W - PAD, yl, OCRA, 0.5 * mm)
        return yl - 2.2 * mm

    col = 0
    y = COL_Y1 - PAD
    for sett in SETTORI:
        if sett not in righe:
            continue
        elenco = righe[sett]
        primo = misura(elenco[0][1], elenco[0][2])[3]
        if y != COL_Y1 - PAD:
            y -= 5.8 * mm * k
            if y - 13 * mm - 6.2 * mm - TESTATA_EN - primo < limite:
                col, y = col + 1, COL_Y1 - PAD
                if col >= len(colonne):
                    return False
                colonna(col)
        x = colonne[col]
        y = testata(x, y, sett)
        for i, (_, pid, nome) in enumerate(elenco):
            codici, rn, box_h, h = misura(pid, nome)
            if y - h < limite:
                col += 1
                if col >= len(colonne):
                    return False
                x = colonna(col)
                y = testata(x, COL_Y1 - PAD, sett)
            centro = y - h / 2
            bx, by = x + PAD, centro - box_h / 2
            p.box(bx, by, cod_w, box_h, 2 * mm, riemp=SABBIA_SCURA)
            for j, cod in enumerate(codici):
                yb = by + 1.6 * mm * k + (len(codici) - 1 - j) * passo
                p.testo(bx + 2.2 * mm, yb, sett, 'xb', c_cod, TERRA)
                p.testo_dx(bx + cod_w - 2.2 * mm, yb, cod, 'xb', c_cod, TERRA)
            yn = centro + (len(rn) - 1) * interl / 2 - 3.4 * mm * k
            for j, r in enumerate(rn):
                if isinstance(p, Pannello) and larg(r, 'rg', c_nome) > nome_w + 0.5:
                    print(f'Attenzione: il nome di {pid} ("{r}") è più largo della colonna.')
                p.testo(bx + nome_x, yn - j * interl, r, 'rg', c_nome, TERRA_TESTO)
            y -= h
            ultimo_in_colonna = i + 1 < len(elenco) and y - misura(*elenco[i + 1][1:])[3] < limite
            if i + 1 < len(elenco) and not ultimo_in_colonna:
                p.linea(x + PAD, y, x + COL_W - PAD, y, BORDO, 0.25 * mm)
    return True


def pannello_espositori(dati, loghi, percorso):
    righe = prepara_righe(dati)
    if not righe:
        raise SystemExit('Nessun posteggio assegnato nei dati: controllare l\'esportazione.')
    # compattezza: 1 = impaginazione originale; se non entra si stringe un poco alla volta (fino all'80%)
    k = next((k / 100 for k in range(100, 79, -1) if elenco_espositori(_Nulla(), righe, k / 100)), None)
    if k is None:
        raise SystemExit('Gli espositori non entrano in tre colonne nemmeno compattando: rivedere l\'impaginazione.')
    if k < 1:
        print(f'Elenco compattato al {k:.0%} per farlo entrare nelle tre colonne.')
    livelli = ['Sfondo', 'Intestazione', 'Contenuto', 'Piè di pagina', 'Segni di taglio']
    p = Pannello(percorso, 'Pannello 1 - Gli espositori', livelli)
    sfondo(p)
    intestazione(p, loghi)
    p.livello('Contenuto')
    titolo(p, 'Gli ', 'espositori', '', 'The exhibitors')
    elenco_espositori(p, righe, k)
    p.fine_livello()

    piede(p, ('Circa 260 posteggi in 6 settori merceologici.',
              'Cerca il tuo espositore ed utilizza l\'app per raggiungerlo con il codice del posteggio.'),
          ('About 260 stalls in 6 product sectors.',
           'Find your exhibitor and use the app to reach it with the stall code.'))
    segni_taglio(p, 'Pannello 1 - Gli espositori \u00b7 700 \u00d7 1000 mm + 5 mm abbondanza')
    p.salva()


# ---------------------------------------------------------------- Pannello 2: la piantina
MAPPA_X, MAPPA_Y = MX, 634.1977          # angolo in basso a sinistra della finestra della mappa
FIN_X0, FIN_Y0, FIN_LATO_X = 300, 150, 1568   # finestra nell'SVG: x da 300, y da 150, 1568 unità di larghezza (ruotata)
SCALA = CW / FIN_LATO_X
MAPPA_H = 1550 * SCALA


def T(x, y):
    """SVG -> pagina: la piantina è ruotata (il nord dell'SVG va a sinistra)."""
    return MAPPA_X + (y - FIN_Y0) * SCALA, MAPPA_Y + (x - FIN_X0) * SCALA


def path_svg(d):
    tok = re.findall(r'[MmLlHhVvZz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?', d)
    if re.search(r'[CcSsQqTtAa]', d):
        raise ValueError('Tracciato SVG con curve: non gestito')
    sub, cur, x, y, sx, sy, cmd, i = [], [], 0.0, 0.0, 0.0, 0.0, None, 0

    def num():
        nonlocal i
        i += 1
        return float(tok[i - 1])
    while i < len(tok):
        if re.fullmatch('[A-Za-z]', tok[i]):
            cmd = tok[i]
            i += 1
        if cmd in 'Zz':
            if cur:
                sub.append(cur)
                cur = []
            x, y = sx, sy
            continue
        if cmd in 'Mm':
            dx, dy = num(), num()
            x, y = (dx, dy) if cmd == 'M' else (x + dx, y + dy)
            if cur:
                sub.append(cur)
            cur, sx, sy = [(x, y)], x, y
            cmd = 'L' if cmd == 'M' else 'l'
        elif cmd == 'L':
            x, y = num(), num()
            cur.append((x, y))
        elif cmd == 'l':
            x, y = x + num(), y + num()
            cur.append((x, y))
        elif cmd == 'H':
            x = num()
            cur.append((x, y))
        elif cmd == 'h':
            x += num()
            cur.append((x, y))
        elif cmd == 'V':
            y = num()
            cur.append((x, y))
        elif cmd == 'v':
            y += num()
            cur.append((x, y))
    if cur:
        sub.append(cur)
    return sub


def punti(s):
    v = [float(n) for n in s.split()]
    return list(zip(v[0::2], v[1::2]))


def disegna_poligoni(c, sottotracciati, riemp, tratto=None, spessore=None):
    path = c.beginPath()
    for pts in sottotracciati:
        path.moveTo(*T(*pts[0]))
        for q in pts[1:] + ([pts[0]] if pts[-1] != pts[0] else []):   # ritorno esplicito al primo punto
            path.lineTo(*T(*q))
        path.close()
    c.setFillColor(riemp)
    if tratto is not None:
        c.setStrokeColor(tratto)
        c.setLineWidth(spessore)
    c.drawPath(path, stroke=1 if tratto is not None else 0, fill=1, fillMode=FILL_NON_ZERO)


def gruppo(svg, gid):
    m = re.search(r'<g id="' + re.escape(gid) + r'"[^>]*>(.*?)</g>', svg, re.S)
    return m.group(1)


def centro_poligono(pts):
    a = cx = cy = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        cr = x0 * y1 - x1 * y0
        a, cx, cy = a + cr, cx + (x0 + x1) * cr, cy + (y0 + y1) * cr
    return cx / (3 * a), cy / (3 * a)


def pannello_piantina(loghi, percorso):
    livelli = ['Sfondo', 'Intestazione', 'Contenuto', 'Sei qui (spostabile)', 'Legenda', 'Piè di pagina',
               'Segni di taglio']
    p = Pannello(percorso, 'Pannello 2 - La piantina', livelli)
    c = p.c
    svg = SVG_MAPPA.read_text(encoding='utf-8')
    etichette = json.loads(DATI_ETICHETTE.read_text(encoding='utf-8'))['etichette']
    sfondo(p)
    intestazione(p, loghi)
    p.livello('Contenuto')
    titolo(p, 'La ', 'piantina', ' del mercato', 'Market map')

    # fondo della mappa, ritagliato sulla finestra
    c.saveState()
    clip = c.beginPath()
    clip.rect(MAPPA_X, MAPPA_Y, CW, MAPPA_H)
    c.clipPath(clip, stroke=0, fill=0)
    for d in re.findall(r'd="([^"]+)"', gruppo(svg, 'Area_Mercato')):
        disegna_poligoni(c, path_svg(d), BIANCO)
    for d in re.findall(r'd="([^"]+)"', gruppo(svg, 'Aree_Parcheggio')):
        disegna_poligoni(c, path_svg(d), SABBIA_SCURA, TERRA_CHIARO, 0.25 * mm)
    for d in re.findall(r'd="([^"]+)"', gruppo(svg, 'Aiuole')):
        disegna_poligoni(c, path_svg(d), VERDE_AIUOLE)
    bar = punti(re.search(r'points="([^"]+)"', gruppo(svg, 'Area_Bar__x2F__Eventi')).group(1))
    disegna_poligoni(c, [bar[:-1]], OCRA_CHIARO)  # il poligono SVG ripete già il primo punto
    for d in re.findall(r'd="([^"]+)"', gruppo(svg, 'Strada_di_accesso')):
        disegna_poligoni(c, path_svg(d), TERRA)
    c.restoreState()

    # area bar ed eventi
    bx = [T(*q) for q in bar[:-1]]
    xc = (min(q[0] for q in bx) + max(q[0] for q in bx)) / 2
    yc = (min(q[1] for q in bx) + max(q[1] for q in bx)) / 2
    p.testo_centro(xc + 0.53, yc + 20, 'BAR &', 'xb', 26, TERRA, 2)   # 21/12/2026: alzato per la riga inglese
    p.testo_centro(xc + 0.53, yc - 11, 'AREA EVENTI', 'xb', 26, TERRA, 2)
    p.testo_centro(xc + 0.53, yc - 38, 'Bar & event area', 'pi', 28, TERRA)

    # parcheggi
    for x, y in ((576.84, 1323.555), (882.5968, 1624.921), (1184.2, 1930.441)):
        p.box(x, y, 14 * mm, 14 * mm, 2.5 * mm, riemp=TERRA_MEDIO)
        p.testo_centro(x + 7 * mm, y + 2.4 * mm, 'P', 'xb', 36, BIANCO)

    # posteggi, nello stesso ordine dell'SVG
    corpo_post = svg[svg.find('<g id="Postazioni">'):svg.find('<g id="Etichette">')]
    for m in re.finditer(r'<(polygon|circle) id="([^"]+)"([^>]*)/>', corpo_post):
        tag, pid, attr = m.groups()
        pid = pid.replace('_x2F_', '/')   # Illustrator codifica la barra negli id
        sett = pid.split('-')[0]
        altre = sett not in SETTORI
        riemp = ALTRE if altre else SETTORI[sett][2]
        tratto = ALTRE_BORDO if altre else TERRA_MEDIO
        if tag == 'circle':
            cx = float(re.search(r'cx="([^"]+)"', attr).group(1))
            cy = float(re.search(r'cy="([^"]+)"', attr).group(1))
            r = float(re.search(r' r="([^"]+)"', attr).group(1))
            c.setFillColor(riemp)
            c.setStrokeColor(tratto)
            c.setLineWidth(0.25 * mm)
            c.circle(*T(cx, cy), r * SCALA, stroke=1, fill=1)
            continue
        pts = punti(re.search(r'points="([^"]+)"', attr).group(1))
        path = c.beginPath()
        path.moveTo(*T(*pts[0]))
        for q in pts[1:]:
            path.lineTo(*T(*q))
        path.close()
        c.setFillColor(riemp)
        c.setStrokeColor(tratto)
        c.setLineWidth(0.25 * mm)
        c.drawPath(path, stroke=1, fill=1, fillMode=FILL_NON_ZERO)
        if altre:
            continue
        et = etichette.get(pid)
        if et is None:   # posteggio nuovo: numero al centro, corpo ridotto se non entra
            num = pid.split('-', 1)[1]
            largo = (max(q[1] for q in pts) - min(q[1] for q in pts)) * SCALA   # orizzontale sulla pagina
            alto = (max(q[0] for q in pts) - min(q[0] for q in pts)) * SCALA
            corpo = 16
            while corpo > 10 and (larg(num, 'bd', corpo) > largo - 5 or corpo * 0.72 > alto - 4):
                corpo -= 0.5
            xs, ys = T(*centro_poligono(pts[:-1]))
            p.testo_centro(xs, ys - corpo * 0.36, num, 'bd', corpo, NERO)
            continue
        for r in et['righe']:
            xs, ys = T(r['x'], r['y'])
            p.testo_centro(xs, ys, r['testo'], 'bd', et['corpo'], NERO)

    # rosa dei venti (il nord è a sinistra)
    c.saveState()
    c.transform(0, 1, -1, 0, 295.3166, 2332.183)
    c.setStrokeColor(TERRA_CHIARO)
    c.setLineWidth(0.5 * mm)
    c.circle(0, 0, 20 * mm, stroke=1, fill=0)
    c.setLineWidth(0.35 * mm)
    for x1, y1, x2, y2 in ((-24, 0, -16, 0), (16, 0, 24, 0), (0, -24, 0, -16)):
        c.line(x1 * mm, y1 * mm, x2 * mm, y2 * mm)
    for col, s in ((OCRA, 1), (SABBIA_SCURA, -1)):
        c.setFillColor(col)
        path = c.beginPath()
        path.moveTo(0, s * 17 * mm)
        path.lineTo(-6 * mm, 0)
        path.lineTo(6 * mm, 0)
        path.close()
        c.drawPath(path, stroke=0, fill=1)
    c.restoreState()
    p.testo(210.7484, 2320.278, 'N', 'xb', 34, TERRA)
    p.fine_livello()

    # "Sei qui": segnaposto con la punta in (px, py), da spostare nel livello dedicato
    p.livello('Sei qui (spostabile)')
    px, py = 1346.0, 1018.0   # 21/12/2026: angolo in basso a destra dell'area bar (prima 1449.761, 998.3786)
    u = 0.7 * mm   # 21/12/2026: spillo ridotto al 70% per non coprire la scritta AREA EVENTI
    c.setFillColor(OCRA)
    c.setStrokeColor(BIANCO)
    c.setLineWidth(0.6 * mm)
    path = c.beginPath()
    path.moveTo(px, py)
    path.curveTo(px - 3 * u, py + 6 * u, px - 7.5 * u, py + 10 * u, px - 7.5 * u, py + 16 * u)
    path.curveTo(px - 7.5 * u, py + 21 * u, px - 4 * u, py + 24.5 * u, px, py + 24.5 * u)
    path.curveTo(px + 4 * u, py + 24.5 * u, px + 7.5 * u, py + 21 * u, px + 7.5 * u, py + 16 * u)
    path.curveTo(px + 7.5 * u, py + 10 * u, px + 3 * u, py + 6 * u, px, py)
    path.close()
    c.drawPath(path, stroke=1, fill=1)
    c.setFillColor(BIANCO)
    c.circle(px, py + 16 * u, 3 * u, stroke=0, fill=1)
    # etichetta su due righe, italiano e inglese; il bordo alto resta sotto il posteggio C-6
    w = max(larg('SEI QUI', 'xb', 26, 3), larg('You are here', 'it', 20)) + 10 * mm
    ey = py - 10 * mm
    p.box(px + 7 * mm, ey, w, 19 * mm, 5 * mm, riemp=TERRA)
    p.testo(px + 12 * mm, ey + 9.6 * mm, 'SEI QUI', 'xb', 26, BIANCO, 3)
    p.testo(px + 12 * mm, ey + 3.4 * mm, 'You are here', 'it', 20, SABBIA_SCURA)
    p.fine_livello()

    # legenda
    p.livello('Legenda')
    p.box(MX, 121 * mm, 475 * mm, 76 * mm, 5 * mm, riemp=BIANCO)
    p.box(MX, 121 * mm, 475 * mm, 76 * mm, 5 * mm, tratto=BORDO, spessore=0.4 * mm)
    p.testo(51 * mm, 184 * mm, 'LEGENDA', 'xb', 26, OCRA, 4)
    p.testo(51 * mm + larg('LEGENDA', 'xb', 26, 4) + 5 * mm, 184 * mm, 'Key', 'pi', 30, TERRA_MEDIO)
    voci = [
        (144.5669, 0, 'A', SETTORI['A'][2], TERRA_MEDIO, 'Abbigliamento e biancheria', SETTORI['A'][3]),
        (144.5669, 1, 'B', SETTORI['B'][2], TERRA_MEDIO, 'Abbigliamento usato', SETTORI['B'][3]),
        (144.5669, 2, 'C', SETTORI['C'][2], TERRA_MEDIO, 'Alimentari', SETTORI['C'][3]),
        (628.3663, 0, 'D', SETTORI['D'][2], TERRA_MEDIO, 'Calzature', SETTORI['D'][3]),
        (628.3663, 1, 'E', SETTORI['E'][2], TERRA_MEDIO, 'Casalinghi, ferramenta e fiori', SETTORI['E'][3]),
        (628.3663, 2, None, ALTRE, ALTRE_BORDO, 'Altre Attivit\u00e0', 'Other activities'),
        (1120.304, 0, None, SABBIA_SCURA, TERRA_MEDIO, 'Parcheggio', 'Parking'),
        (1120.304, 1, None, VERDE_AIUOLE, TERRA_MEDIO, 'Aiuole', 'Flower beds'),
        (1120.304, 2, None, OCRA_CHIARO, TERRA_MEDIO, 'Bar & Area Eventi', 'Bar & event area'),
    ]
    for x, riga, cod, riemp, tratto, testo, inglese in voci:
        y = 168 * mm - riga * 18.5 * mm   # righe più distanziate per la seconda riga in inglese
        p.box(x, y, 11 * mm, 11 * mm, 1.5 * mm, riemp=riemp, tratto=tratto, spessore=0.3 * mm)
        tx = x + 15 * mm
        if cod:
            pre = f'{cod} \u00b7 '
            p.testo(tx, y + 5.5 * mm, pre, 'xb', 24, TERRA)
            tx += larg(pre, 'xb', 24)
        p.testo(tx, y + 5.5 * mm, testo, 'rg', 24, TERRA_TESTO)
        p.testo(tx, y - 2.4 * mm, inglese, 'it', 18, TERRA_MEDIO)   # inglese (21/12/2026)
    p.box(526 * mm, 121 * mm, 166 * mm, 76 * mm, 5 * mm, riemp=TERRA)
    p.testo(535 * mm, 184 * mm, 'COME SI LEGGE', 'xb', 26, OCRA_CHIARO, 4)
    p.testo(535 * mm + larg('COME SI LEGGE', 'xb', 26, 4) + 5 * mm, 184 * mm, 'How to read', 'pi', 26, SABBIA_SCURA)
    p.box(535 * mm, 153 * mm, 36 * mm, 14 * mm, 2 * mm, riemp=SABBIA_SCURA)
    p.testo_centro(553 * mm, 156.5 * mm, 'A 30', 'xb', 32, TERRA)
    p.testo(578 * mm, 164 * mm, 'settore A,', 'rg', 26, BIANCO)
    p.testo(578 * mm, 154 * mm, 'posteggio 30', 'rg', 26, BIANCO)
    p.testo(578 * mm, 141 * mm, 'sector A,', 'it', 22, SABBIA_SCURA)
    p.testo(578 * mm, 132 * mm, 'stall 30', 'it', 22, SABBIA_SCURA)
    p.fine_livello()

    piede(p, ('Ogni posteggio ha un codice: settore e numero.',
              'Usa l\'app per farti portare a piedi fino al posteggio.'),
          ('Every stall has a code: sector and number.',
           'Use the app to be guided on foot to the stall.'))
    segni_taglio(p, 'Pannello 2 - La piantina (ruotata) \u00b7 700 \u00d7 1000 mm + 5 mm abbondanza')
    p.salva()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--uscita', default=str(USCITA), help='cartella dei PDF (default docs/pannelli)')
    ap.add_argument('--dati', default=str(DATI_ESPOSITORI), help='JSON esportato da esporta-pannelli.mjs')
    ap.add_argument('--senza-qr', action='store_true', help='riquadro tratteggiato al posto del QR code')
    a = ap.parse_args()
    global QR_URL
    if a.senza_qr:
        QR_URL = ''
    registra_font()
    loghi = carica_loghi()
    out = Path(a.uscita)
    out.mkdir(parents=True, exist_ok=True)
    dati = json.loads(Path(a.dati).read_text(encoding='utf-8'))
    pannello_espositori(dati, loghi, out / 'Pannello-01-espositori.pdf')
    pannello_piantina(loghi, out / 'Pannello-02-piantina.pdf')
    n = sum(len(v) for v in prepara_righe(dati).values())
    print(f'Pannelli scritti in {out} ({n} posteggi assegnati, dati del {dati.get("esportato", "?")}).')


if __name__ == '__main__':
    main()
