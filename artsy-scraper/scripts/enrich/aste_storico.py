"""Aggiunge (o sostituisce) la riga di oggi in data/radar/auction_watch/storico.csv
a partire dai file prodotti da auction_watch.py e auction_watch_wide.py."""
import csv, datetime, os, re, sys

base = sys.argv[1] if len(sys.argv) > 1 else "data/radar/auction_watch"
today = datetime.date.today().isoformat()

def rows(p):
    p = os.path.join(base, p)
    return list(csv.DictReader(open(p, encoding="utf-8"))) if os.path.exists(p) else []

rep = open(os.path.join(base, "report.md"), encoding="utf-8").read() if os.path.exists(os.path.join(base, "report.md")) else ""
m = re.search(r"Artisti controllati: (\d+)", rep)
core = rows("latest.csv")
occ, inv = rows("wide/occasioni.csv"), rows("wide/invenduti.csv")
row = {
    "checked": today,
    "artisti_core": m.group(1) if m else "",
    "lotti_core": len(core),
    "nuovi_core": sum(1 for r in core if r.get("first_seen") == today),
    "artisti_ampia": len(rows("wide/watchlist.csv")),
    "occasioni": len(occ),
    "invenduti": len(inv),
    "nuovi_ampia": sum(1 for r in occ + inv if r.get("new") == "1"),
}
out = os.path.join(base, "storico.csv")
old = [r for r in rows("storico.csv") if r["checked"] != today]
with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(row))
    w.writeheader(); w.writerows(old + [row])
print(row)
