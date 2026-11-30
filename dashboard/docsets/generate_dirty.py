#!/usr/bin/env python3
"""Generate docs-dirty-64: the worst documents a business actually receives.

Sixty-four pages built as an 8 x 8 matrix - eight document kinds, each rendered once
under each of eight damage profiles. The matrix is the point: it lets a run answer
"which model survives a fax" and "does the parser help on crumpled paper" separately,
rather than reporting one blurred average over a pile of bad scans.

Ground truth is decided while the page is still clean, then the page is destroyed. The
answer key therefore never drifts, no matter how unreadable the result - which is what
makes this a fair test rather than a guessing game.

Deterministic: one fixed-seed RNG drives data and damage, so regenerating reproduces the
set byte for byte.

Usage: python3 generate_dirty.py
Then:  python3 ocr_precompute.py      (bakes the OCR lane)
       python3 parse_precompute.py    (bakes the parser lane)
"""
import json
import os
import random

from PIL import Image, ImageDraw

import _damage as D
from _docgen import (APPLE, BOLD, CAVEAT, H, INK, LINE, MONO, MUT, SANS, SERIF, W,
                     hline, kv, page, question, stamp, table, text)

HERE = os.path.dirname(os.path.abspath(__file__))
R = random.Random(20260729)
PEN = (28, 48, 112)
OUT = "docs-dirty-64"

FIRST = ["Marta", "Deshawn", "Priya", "Colin", "Yuki", "Rosa", "Hank", "Ingrid",
         "Omar", "Nadia", "Tomas", "Beatrice", "Kwame", "Lena", "Rafael", "Sunita"]
LAST = ["Okonkwo", "Vasquez", "Lindqvist", "Barnes", "Nakamura", "Ferreira", "Hollis",
        "Petrov", "Adeyemi", "Castellano", "Whitfield", "Nasser", "Bergstrom", "Duval"]
CO = ["Northgate Supply", "Ravensworth Ltd", "Blue Harbor Freight", "Kestrel Mills",
      "Ardent Fabrication", "Corvid Logistics", "Thornbury Plant Hire", "Salt Creek Dairy",
      "Meridian Tooling", "Halyard Marine", "Pinewood Joinery", "Ironbark Haulage"]
STREET = ["Wharf Road", "Cedar Lane", "Kiln Street", "Foundry Way", "Market Hill",
          "Anvil Court", "Quarry Rise", "Tannery Row"]
UNITS = ["ea", "box", "pallet", "roll", "drum", "case", "m", "kg"]
PARTS = ["Hex bolt M12", "Gasket set", "Bearing 6204", "Hydraulic hose", "Filter cartridge",
         "Drive belt", "Coupling nut", "Seal kit", "Bushing 40mm", "Wire rope 8mm"]


def person():
    return f"{R.choice(FIRST)} {R.choice(LAST)}"


def a_date():
    return f"{R.randrange(1, 29):02d}/{R.randrange(1, 13):02d}/{R.randrange(21, 27)}"


def money(lo=40, hi=9000):
    return f"{R.randrange(lo, hi)}.{R.randrange(0, 100):02d}"


def handwrite(d, xy, s, size=34, fill=PEN, wobble=2.2):
    """Handwriting that wanders: each glyph nudged off the baseline."""
    f = R.choice((CAVEAT, APPLE))(size)
    x, y = xy
    for ch in s:
        d.text((x, y + R.uniform(-wobble, wobble)), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + R.uniform(-0.6, 1.1)
    return x


# --------------------------------------------------------------- document archetypes
# Each returns (image, label, fields). Fields are exact ground truth, decided here.

def doc_handnote(i):
    img, d = page((251, 249, 242))
    for gy in range(150, H - 40, 44):               # ruled paper
        d.line([(50, gy), (W - 40, gy)], fill=(198, 214, 232), width=2)
    d.line([(112, 60), (112, H - 40)], fill=(228, 162, 162), width=2)
    who, when = person(), a_date()
    job = f"WO-{R.randrange(1000, 9999)}"
    hrs = f"{R.randrange(1, 12)}.{R.choice('05')}"
    handwrite(d, (140, 96), "Site notes", 46)
    handwrite(d, (140, 172), f"Job {job}", 38)
    handwrite(d, (140, 216), f"Date {when}", 34)
    handwrite(d, (140, 260), f"Engineer: {who}", 34)
    handwrite(d, (140, 320), "Replaced the seal on pump 2,", 32)
    handwrite(d, (140, 364), "bearing was dry. Ordered a", 32)
    handwrite(d, (140, 408), "spare from stores.", 32)
    handwrite(d, (140, 470), f"Hours on site: {hrs}", 34)
    handwrite(d, (140, 530), f"Parts used: {R.choice(PARTS)}", 32)
    return img, "Handwritten site note", {
        "JOB NUMBER": job, "DATE": when, "ENGINEER": who, "HOURS ON SITE": hrs}


def doc_faxorder(i):
    img, d = page()
    text(d, (60, 54), "PURCHASE ORDER", SERIF(40))
    hline(d, 60, W - 60, 108)
    po = f"PO{R.randrange(100000, 999999)}"
    sup, when = R.choice(CO), a_date()
    kv(d, 60, 300, 140, "Purchase order", po, SANS(20), BOLD(22))
    kv(d, 60, 300, 180, "Supplier", sup, SANS(20), BOLD(22))
    kv(d, 60, 300, 220, "Required by", when, SANS(20), BOLD(22))
    rows, total = [], 0.0
    for _ in range(R.randrange(3, 6)):
        q = R.randrange(1, 40)
        pr = R.randrange(4, 300) + R.random()
        total += q * pr
        rows.append((R.choice(PARTS), str(q), R.choice(UNITS), f"{pr:.2f}"))
    table(d, 60, 290, ("Item", "Qty", "Unit", "Price"), (380, 90, 110, 160), rows)
    tot = f"{total:,.2f}"
    text(d, (60, 300 + 44 * (len(rows) + 1) + 30), f"ORDER TOTAL   {tot}", BOLD(26))
    return img, "Faxed purchase order", {
        "PURCHASE ORDER": po, "SUPPLIER": sup, "REQUIRED BY": when, "ORDER TOTAL": tot}


def doc_receipt(i):
    img, d = page((250, 249, 245))
    x0 = 250
    text(d, (x0, 70), R.choice(CO).upper(), BOLD(26))
    text(d, (x0, 106), R.choice(STREET), SANS(18), fill=MUT)
    ref = f"{R.randrange(10000, 99999)}"
    when = a_date()
    text(d, (x0, 150), f"TERMINAL 0{R.randrange(1,9)}   {when}", MONO(18))
    text(d, (x0, 176), f"REF {ref}", MONO(18))
    hline(d, x0, x0 + 400, 200)
    y, total = 216, 0.0
    for _ in range(R.randrange(3, 7)):
        p = R.randrange(2, 90) + R.random()
        total += p
        text(d, (x0, y), R.choice(PARTS)[:18], MONO(18))
        text(d, (x0 + 330, y), f"{p:6.2f}", MONO(18))
        y += 30
    hline(d, x0, x0 + 400, y + 6)
    tot = f"{total:.2f}"
    text(d, (x0, y + 20), "TOTAL", MONO(22))
    text(d, (x0 + 300, y + 20), tot, BOLD(22))
    card = f"****{R.randrange(1000,9999)}"
    text(d, (x0, y + 60), f"CARD {card}", MONO(18))
    return img, "Till receipt", {
        "REF": ref, "DATE": when, "TOTAL": tot, "CARD": card}


def doc_medform(i):
    img, d = page()
    text(d, (60, 50), "PATIENT INTAKE", SERIF(36))
    hline(d, 60, W - 60, 100)
    who, when = person(), a_date()
    nhs = f"{R.randrange(100,999)} {R.randrange(100,999)} {R.randrange(1000,9999)}"
    for y, lab in ((140, "Name"), (200, "Date"), (260, "Record number")):
        text(d, (60, y), lab, SANS(20), fill=MUT)
        d.rectangle([260, y - 8, W - 70, y + 40], outline=LINE, width=2)
    handwrite(d, (275, y - 320 + 8), who, 34)
    handwrite(d, (275, 200), when, 34)
    handwrite(d, (275, 260), nhs, 34)
    text(d, (60, 340), "Symptoms reported", SANS(20), fill=MUT)
    boxes = ["Fever", "Cough", "Fatigue", "Headache", "Nausea"]
    checked = R.choice(boxes)
    yy = 380
    for b in boxes:
        d.rectangle([64, yy, 92, yy + 28], outline=INK, width=2)
        if b == checked:                              # a hand-drawn tick, not a glyph
            d.line([(69, yy + 15), (77, yy + 23)], fill=PEN, width=4)
            d.line([(77, yy + 23), (89, yy + 5)], fill=PEN, width=4)
        text(d, (110, yy + 2), b, SANS(21))
        yy += 44
    return img, "Patient intake form", {
        "NAME": who, "DATE": when, "RECORD NUMBER": nhs, "SYMPTOM TICKED": checked}


def doc_shipping(i):
    img, d = page()
    d.rectangle([50, 50, W - 50, 300], outline=INK, width=4)
    text(d, (70, 70), "SHIPPING LABEL", BOLD(30))
    trk = f"1Z{R.randrange(100,999)}{R.randrange(1000,9999)}{R.randrange(10,99)}"
    to = person()
    dest = f"{R.randrange(1,300)} {R.choice(STREET)}"
    wt = f"{R.randrange(1,80)}.{R.randrange(0,10)}"
    text(d, (70, 130), "TO:", SANS(20), fill=MUT)
    text(d, (130, 126), to, BOLD(26))
    text(d, (130, 164), dest, SANS(22))
    text(d, (70, 236), f"WEIGHT {wt} kg", SANS(22))
    text(d, (420, 236), f"TRACKING {trk}", MONO(20))
    bx = 70                                            # a barcode, unreadable as text
    for _ in range(70):
        bw = R.choice((3, 3, 5, 8))
        d.rectangle([bx, 340, bx + bw, 470], fill=INK)
        bx += bw + R.choice((3, 4, 6))
    text(d, (70, 486), trk, MONO(24))
    return img, "Shipping label", {
        "TRACKING": trk, "TO": to, "WEIGHT": wt, "DESTINATION": dest}


def doc_meterlog(i):
    img, d = page((250, 250, 246))
    text(d, (60, 50), "METER READINGS", SERIF(34))
    site = f"SITE-{R.randrange(10,99)}"
    text(d, (60, 100), f"Site {site}", SANS(22))
    cols = ("Date", "Meter", "Reading", "By")
    d.rectangle([60, 150, W - 60, 190], fill=(238, 241, 244), outline=LINE, width=2)
    for x, c in zip((70, 260, 460, 680), cols):
        text(d, (x, 158), c, BOLD(20))
    y = 190
    last = None
    for k in range(R.randrange(4, 7)):
        rd = f"{R.randrange(10000, 99999)}"
        dt = a_date()
        who = R.choice(FIRST)
        d.rectangle([60, y, W - 60, y + 46], outline=LINE, width=2)
        handwrite(d, (72, y + 6), dt, 28)
        handwrite(d, (262, y + 6), f"M-{R.randrange(1,9)}", 28)
        handwrite(d, (462, y + 6), rd, 30)
        handwrite(d, (682, y + 6), who, 28)
        last = (dt, rd, who)
        y += 46
    return img, "Handwritten meter log", {
        "SITE": site, "LAST READING": last[1], "LAST READING DATE": last[0],
        "LAST READ BY": last[2]}


def doc_invoice(i):
    img, d = page()
    co = R.choice(CO)
    text(d, (60, 50), co, SERIF(36))
    text(d, (60, 100), f"{R.randrange(1,300)} {R.choice(STREET)}", SANS(19), fill=MUT)
    inv = f"INV-{R.randrange(10000,99999)}"
    when, due = a_date(), a_date()
    kv(d, 560, 700, 60, "Invoice", inv, SANS(19), BOLD(21))
    kv(d, 560, 700, 96, "Issued", when, SANS(19), BOLD(21))
    kv(d, 560, 700, 132, "Due", due, SANS(19), BOLD(21))
    rows, sub = [], 0.0
    for _ in range(R.randrange(3, 6)):
        q = R.randrange(1, 25)
        pr = R.randrange(5, 400) + R.random()
        sub += q * pr
        rows.append((R.choice(PARTS), str(q), f"{pr:.2f}", f"{q*pr:,.2f}"))
    table(d, 60, 200, ("Description", "Qty", "Rate", "Amount"), (400, 90, 130, 160), rows)
    vat = sub * 0.2
    tot = f"{sub+vat:,.2f}"
    yy = 200 + 44 * (len(rows) + 1) + 24
    text(d, (560, yy), "Subtotal", SANS(20)); text(d, (760, yy), f"{sub:,.2f}", SANS(20))
    text(d, (560, yy + 34), "VAT 20%", SANS(20)); text(d, (760, yy + 34), f"{vat:,.2f}", SANS(20))
    text(d, (560, yy + 74), "TOTAL DUE", BOLD(24)); text(d, (750, yy + 74), tot, BOLD(24))
    if R.random() < 0.5:
        stamp(img, "PAID", (150, yy + 20), size=70, angle=R.randrange(8, 22))
    return img, "Supplier invoice", {
        "INVOICE": inv, "ISSUED": when, "DUE": due, "TOTAL DUE": tot}


def doc_memo(i):
    img, d = page()
    text(d, (60, 50), "INTERNAL MEMO", SERIF(34))
    hline(d, 60, W - 60, 96)
    frm, to = person(), person()
    when = a_date()
    subj = R.choice(["Shutdown window", "Stock count variance", "Site access change",
                     "Overtime approval", "Supplier price increase"])
    kv(d, 60, 220, 130, "From", frm, SANS(20), BOLD(22))
    kv(d, 60, 220, 174, "To", to, SANS(20), BOLD(22))
    kv(d, 60, 220, 218, "Date", when, SANS(20), BOLD(22))
    kv(d, 60, 220, 262, "Subject", subj, SANS(20), BOLD(22))
    hline(d, 60, W - 60, 300)
    body = ["Please note the change described above takes effect from the date shown.",
            "Team leads should confirm receipt with the operations desk before Friday.",
            "Any exceptions must be raised in writing and approved by the site manager."]
    yy = 330
    for line in body:
        text(d, (60, yy), line, SANS(21))
        yy += 38
    handwrite(d, (60, yy + 40), f"- {frm.split()[0]}", 36)
    return img, "Internal memo", {
        "FROM": frm, "TO": to, "DATE": when, "SUBJECT": subj}


ARCHETYPES = [doc_handnote, doc_faxorder, doc_receipt, doc_medform,
              doc_shipping, doc_meterlog, doc_invoice, doc_memo]

# The eight ways a page arrives ruined. Names are what the manifest reports, so a run
# can be read per damage type as well as per model.
PROFILES = [
    ("fax",        lambda im: D.faxify(im, R)),
    ("crumpled",   lambda im: D.crumple(im, R, R.randrange(6, 10))),
    ("photocopy",  lambda im: D.photocopy(im, R, R.randrange(3, 5))),
    ("low-res",    lambda im: D.jpeg_rot(D.lowres(im, R), R)),
    ("water",      lambda im: D.water_damage(im, R)),
    ("torn",       lambda im: D.torn(im, R)),
    ("dim photo",  lambda im: D.dim_photo(im, R)),
    ("bleed",      None),   # needs a second page; handled in main
]

INTRO = ("This is a damaged document: it may be a fax, a photocopy of a photocopy, "
         "crumpled, water-stained, torn, badly lit or handwritten.")


def main():
    outdir = os.path.join(HERE, OUT)
    os.makedirs(outdir, exist_ok=True)
    rows, n = [], 0
    for arch in ARCHETYPES:
        for pname, fx in PROFILES:
            n += 1
            img, label, fields = arch(n)
            if fx is None:                     # bleed-through needs a reverse side
                back, _, _ = R.choice(ARCHETYPES)(n)
                img = D.bleedthrough(img, back, R, R.uniform(0.16, 0.26))
                img = D.photocopy(img, R, 1)
            else:
                img = fx(img)
            name = f"page-{n:02d}.png"
            img.save(os.path.join(outdir, name), optimize=True)
            rows.append({"file": name, "label": f"{label} ({pname})",
                         "damage": pname,
                         "question": question(INTRO, fields), "fields": fields})
            print(f"  {name}  {label:24} {pname:10} {len(fields)} fields")
    manifest = {
        "id": OUT, "name": "Dirty documents (64)",
        "desc": "Sixty-four ruined pages: faxes, third-generation photocopies, crumpled "
                "paper, water damage, tears, phone photos in bad light and handwriting. "
                "Eight document kinds under eight damage types, so OCR, parser and page "
                "image can be compared per kind of damage.",
        "type": "doc", "suggest": 512, "order": 9, "rows": rows,
    }
    with open(os.path.join(outdir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"done: {len(rows)} pages, {sum(len(r['fields']) for r in rows)} graded fields")


if __name__ == "__main__":
    main()
