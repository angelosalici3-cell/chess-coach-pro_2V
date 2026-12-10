"""Storico d'asta degli artisti presenti nella pagina "Radar aste settimanale".

Per ogni artista di occasioni/invenduti/latest scrive un lotto per riga con il
coefficiente d'artista (prezzo in euro / (base + altezza in cm)), solo opere
uniche bidimensionali (pitture e opere su carta) con entrambe le misure.
Uscita: data/radar/auction_watch/storico_artisti.csv
"""
import csv, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from auction_watch_wide import EUR, unique

ROOT = sys.argv[1] if len(sys.argv) > 1 else "data"
AW = os.path.join(ROOT, "radar", "auction_watch")
LOTS = ["history/lots.csv", "history/lotsB/lots.csv", "history/lotsC/lots.csv", "history/lotsD/lots.csv",
        "radar/recuperati/lots/lots.csv"]

names = {}
for f in ["wide/occasioni.csv", "wide/invenduti.csv", "latest.csv"]:
    p = os.path.join(AW, f)
    if os.path.exists(p):
        for r in csv.DictReader(open(p, encoding="utf-8")):
            names[r["artist_slug"]] = r["artist"]

def fl(x):
    try:
        v = float(x); return v if v > 0 else None
    except (TypeError, ValueError):
        return None

seen, out = set(), []
for f in LOTS:
    p = os.path.join(ROOT, f)
    if not os.path.exists(p):
        continue
    for r in csv.DictReader(open(p, encoding="utf-8")):
        s = r["slug"]
        if s not in names or r["category"] not in ("Painting", "Work on Paper"):
            continue
        if not unique(r["category"], r["medium"], r["title"]):
            continue
        k = (s, r["sale_date"], r["title"], r["organization"], r["dimension_text"])
        if k in seen:
            continue
        seen.add(k)
        h, w = fl(r["height"]), fl(r["width"])
        if not h or not w or h + w < 10:
            continue
        sold = r["bought_in"] != "1" and fl(r["cents_usd"])
        price = round(fl(r["cents_usd"]) / 100 * EUR["USD"]) if sold else None
        rate = EUR.get(r["currency"])
        lo = round(fl(r["est_low"]) / (1 if r["currency"] in ("JPY", "KRW", "HUF", "TWD") else 100) * rate) if rate and fl(r["est_low"]) else None
        if price is None and lo is None:
            continue
        out.append({
            "artist_slug": s, "artist": names[s], "sale_date": r["sale_date"], "title": r["title"],
            "category": r["category"], "base_cm": round(w, 1), "altezza_cm": round(h, 1),
            "venduto": "1" if sold else "0", "prezzo_eur": price if price is not None else "",
            "stima_bassa_eur": lo if lo is not None else "",
            "coefficiente": round(price / (h + w), 1) if price is not None else "",
            "coeff_stima": round(lo / (h + w), 1) if lo is not None else "",
            "casa": r["organization"],
        })

out.sort(key=lambda r: (r["artist_slug"], r["sale_date"]))
dst = os.path.join(AW, "storico_artisti.csv")
with open(dst, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(out[0]) if out else ["artist_slug"])
    w.writeheader(); w.writerows(out)
print(len(out), "lotti per", len({r["artist_slug"] for r in out}), "artisti su", len(names), "->", dst)
