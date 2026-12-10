"""Wide auction watch: every living, market-active artist of the radar, filtered so the report stays short.

Usage: python3 auction_watch_wide.py [--budget 5000] [--offer-cap 8000] [--min-score 60] [--days 30] [--out data/radar/auction_watch/wide]

Watchlist (written to out/watchlist.csv):
  - the core picks (fiuto_picks.csv, the ten buy_list picks)       group "scelti"
  - the other buy_list candidates                                  group "candidati"
  - matrix artists that are living, eligible for the synthesis score,
    with >= 3 lots sold in 10 years and a 10-year median <= 10,000 USD  group "allargata"
  - extra lists given with --extra (CSV with slug,name), e.g. the recovered artists  group from the file name

For each artist (Artsy public GraphQL):
  1. open lots on Artsy and lots announced by auction houses -> "occasioni"
     kept when the work is unique (not a print, multiple, book or merchandise), the low estimate is <= budget EUR
     and the artist's synthesis score is >= min-score (core picks are always kept);
  2. past results of the last N days marked as bought in -> "invenduti"
     same filters with offer-cap instead of budget; suggested opening offer = 80% of the low estimate.
Writes out/occasioni.csv, out/invenduti.csv, out/seen.csv (keys already reported) and out/report.md.
"""
import argparse, csv, datetime as dt, os, re, time
import requests

GQL = "https://metaphysics-production.artsy.net/v2"
s = requests.Session(); s.headers.update({"Content-Type": "application/json", "User-Agent": "artsy-research-script/1.0"})
Q = """query($s:[String]!,$n:Int!){ artists(slugs:$s, size:$n){ slug name
 onArtsy: filterArtworksConnection(first:30, atAuction:true){ edges{ node{ slug title category medium dimensions{ cm } isEdition
   saleArtwork{ lotLabel estimate currency lowEstimate{ cents } currentBid{ display } } sale{ name startAt endAt isClosed partner{ name } } } } }
 upcoming: auctionResultsConnection(first:20, state: UPCOMING, sort: DATE_DESC){ edges{ node{ internalID title saleDate saleTitle
   organization location lotNumber currency estimate{ display low } dimensionText mediumText categoryText } } }
 past: auctionResultsConnection(first:15, state: PAST, sort: DATE_DESC){ edges{ node{ internalID title saleDate saleTitle
   organization location lotNumber currency boughtIn estimate{ display low } dimensionText mediumText categoryText } } } } }"""
# Approximate EUR value of one unit of each currency (December 2026); only used to apply the budget filters.
EUR = {"EUR": 1, "USD": 0.93, "GBP": 1.17, "CHF": 1.06, "HKD": 0.12, "JPY": 0.0062, "CNY": 0.13, "SGD": 0.69, "AUD": 0.61,
       "CAD": 0.67, "SEK": 0.087, "DKK": 0.134, "NOK": 0.085, "PLN": 0.23, "CZK": 0.04, "KRW": 0.00067, "TWD": 0.029,
       "INR": 0.011, "ZAR": 0.05, "BRL": 0.17, "MXN": 0.05, "NZD": 0.56, "AED": 0.25, "TRY": 0.027, "HUF": 0.0025}
NO_DECIMALS = {"JPY", "KRW", "HUF", "TWD"}  # Artsy gives these "low" values without cents
NOT_UNIQUE = re.compile(r"print|ephemera|merchandise|book|portfolio|poster|multiple", re.I)
EDITION = re.compile(r"\bedition\b|\bed\.\s*\d|\b\d+\s*/\s*\d+\b|screenprint|silkscreen|lithograph|giclee|giclée|offset|etching|serigraph|"
                     r"vinyl|resin toy|cast resin|louis vuitton|supreme|be@rbrick|bearbrick|skate ?deck|care card|morocco|bound in|press\]", re.I)
OLD_WORK = re.compile(r"\b(xv|xvi|xvii|xviii|xix)e\s+si[eè]cle|\b1[5-8]th century|\bmoghol|\bmughal|\bkangra|\bpahari|\brajasthan", re.I)  # misattributed antiques
UNIQUE_PHOTO = re.compile(r"unique|polaroid|photogram|daguerreotype|tintype|hand-painted|hand painted", re.I)
F = ["group", "score", "quadrant", "artist", "artist_slug", "auction_house", "sale", "date", "lot", "title", "category", "medium",
     "dimensions", "estimate", "low_eur", "current_bid", "suggested_offer_eur", "source", "url", "key"]


def gql(v):
    for attempt in range(7):
        try:
            r = s.post(GQL, json={"query": Q, "variables": v}, timeout=120)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            d = r.json()
            if d.get("data") is None:
                raise requests.HTTPError(str(d.get("errors"))[:300])
            return d["data"]["artists"] or []
        except (requests.RequestException, ValueError) as e:
            print(f"  retry {2 ** attempt}s {e!r}"[:200], flush=True); time.sleep(2 ** attempt)
    raise RuntimeError("Artsy did not answer")


def low_eur(cur, low):
    if not cur or low in (None, "") or cur not in EUR:
        return None
    v = float(low) if cur in NO_DECIMALS else float(low) / 100
    return round(v * EUR[cur])


def unique(category, medium, title=""):
    text = f"{medium or ''} {title or ''}"
    if NOT_UNIQUE.search(category or "") or EDITION.search(text) or OLD_WORK.search(text):
        return False
    if (category or "").lower().startswith("photo"):  # photographs are editions unless the medium says otherwise
        return bool(UNIQUE_PHOTO.search(text))
    return True


def watchlist(root, extras):
    num = lambda x: float(x) if x not in ("", None) else None
    M = {r["slug"]: r for r in csv.DictReader(open(os.path.join(root, "data/radar/artist_matrix_v7.csv"), encoding="utf-8"))}
    W = {}
    def add(slug, name, group):
        if slug in W:
            return
        m = M.get(slug, {})
        W[slug] = {"slug": slug, "name": name or m.get("name", slug), "group": group,
                   "score": m.get("score_synthesis", ""), "quadrant": m.get("quadrant", "")}
    for r in csv.DictReader(open(os.path.join(root, "data/radar/fiuto/fiuto_picks.csv"), encoding="utf-8")):
        add(r["slug"], r["name"], "scelti")
    buy = list(csv.DictReader(open(os.path.join(root, "data/radar/buy_list.csv"), encoding="utf-8")))
    for r in buy:
        if r.get("pick_tier"):
            add(r["slug"], r["name"], "scelti")
    for r in buy:
        add(r["slug"], r["name"], "candidati")
    for r in M.values():
        if (r["living"] in ("True", "1") and r["eligible_synthesis"] == "1" and (num(r["lots_sold_10y"]) or 0) >= 3
                and (num(r["median_usd_10y"]) or 1e12) <= 10000):
            add(r["slug"], r["name"], "allargata")
    for path in extras:
        group = os.path.splitext(os.path.basename(path))[0]
        for r in csv.DictReader(open(path, encoding="utf-8")):
            add(r["slug"], r.get("name"), group)
            if r.get("score") and not W[r["slug"]]["score"]:
                W[r["slug"]]["score"] = r["score"]
    return W


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.normpath(os.path.join(here, "..", ".."))
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=float, default=5000)
    ap.add_argument("--offer-cap", type=float, default=8000)
    ap.add_argument("--min-score", type=float, default=60)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--extra", action="append", default=[])
    ap.add_argument("--out", default=os.path.join(root, "data/radar/auction_watch/wide"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    W = watchlist(root, a.extra)
    with open(os.path.join(a.out, "watchlist.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["slug", "name", "group", "score", "quadrant"]); w.writeheader(); w.writerows(W.values())
    today = dt.date.today(); since = (today - dt.timedelta(days=a.days)).isoformat()

    def keep(art, lo, cap):
        sc = float(art["score"] or 0)
        return art["group"] == "scelti" or (sc >= a.min_score and lo is not None and lo <= cap)

    occ, inv = [], []
    slugs = sorted(W)
    for i in range(0, len(slugs), 5):
        for art in gql({"s": slugs[i:i + 5], "n": len(slugs[i:i + 5])}):
            if not art:
                continue
            meta = W.get(art["slug"]) or {"group": "", "score": "", "quadrant": ""}
            base = {"group": meta["group"], "score": meta["score"], "quadrant": meta["quadrant"], "artist": art["name"], "artist_slug": art["slug"]}
            for e in ((art.get("onArtsy") or {}).get("edges") or []):
                n = e.get("node") or {}; sa = n.get("saleArtwork") or {}; sale = n.get("sale") or {}
                if sale.get("isClosed") or n.get("isEdition") or not unique(n.get("category"), n.get("medium"), n.get("title")):
                    continue
                le = sa.get("lowEstimate") or {}
                lo = low_eur(sa.get("currency"), le.get("cents"))
                if not keep(meta, lo, a.budget):
                    continue
                occ.append(dict(base, key="artsy:" + n["slug"], source="asta su Artsy", auction_house=(sale.get("partner") or {}).get("name") or "",
                                sale=sale.get("name") or "", date=(sale.get("endAt") or sale.get("startAt") or "")[:10], lot=sa.get("lotLabel") or "",
                                title=n.get("title") or "", category=n.get("category") or "", medium=(n.get("medium") or "")[:100],
                                dimensions=(n.get("dimensions") or {}).get("cm") or "", estimate=sa.get("estimate") or "", low_eur=lo or "",
                                current_bid=(sa.get("currentBid") or {}).get("display") or "", suggested_offer_eur="",
                                url=f"https://www.artsy.net/artwork/{n['slug']}"))
            for kind, conn in (("upcoming", art.get("upcoming")), ("past", art.get("past"))):
                for e in ((conn or {}).get("edges") or []):
                    n = e.get("node") or {}
                    d = (n.get("saleDate") or "")[:10]
                    if kind == "past" and (not n.get("boughtIn") or d < since):
                        continue
                    if not unique(n.get("categoryText"), n.get("mediumText"), n.get("title")):
                        continue
                    lo = low_eur(n.get("currency"), (n.get("estimate") or {}).get("low"))
                    if not keep(meta, lo, a.budget if kind == "upcoming" else a.offer_cap):
                        continue
                    row = dict(base, key="house:" + (n.get("internalID") or ""), source="asta annunciata" if kind == "upcoming" else "invenduto",
                               auction_house=" ".join(x for x in (n.get("organization"), n.get("location")) if x), sale=n.get("saleTitle") or "",
                               date=d, lot=n.get("lotNumber") or "", title=n.get("title") or "", category=n.get("categoryText") or "",
                               medium=(n.get("mediumText") or "")[:100], dimensions=n.get("dimensionText") or "",
                               estimate=(n.get("estimate") or {}).get("display") or "", low_eur=lo or "", current_bid="",
                               suggested_offer_eur=round(lo * 0.8, -1) if (kind == "past" and lo) else "",
                               url=f"https://www.artsy.net/artist/{art['slug']}/auction-results")
                    (occ if kind == "upcoming" else inv).append(row)
        time.sleep(0.3)
        if i % 250 == 0:
            print(f"  {i}/{len(slugs)}", flush=True)
    for r in occ + inv:
        for k, v in r.items():
            r[k] = " ".join(str(v).split())
    occ = [r for r in occ if not r["date"] or r["date"] >= today.isoformat()]
    order = {"scelti": 0, "candidati": 1}
    occ.sort(key=lambda r: (r["date"] or "9999", order.get(r["group"], 2), -float(r["score"] or 0)))
    inv.sort(key=lambda r: (r["date"]), reverse=True)
    seen_p = os.path.join(a.out, "seen.csv")
    seen = {r["key"]: r["first_seen"] for r in csv.DictReader(open(seen_p, encoding="utf-8"))} if os.path.exists(seen_p) else {}
    t = today.isoformat()
    for name, rows in (("occasioni.csv", occ), ("invenduti.csv", inv)):
        with open(os.path.join(a.out, name), "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=F + ["new", "first_seen", "checked"]); w.writeheader()
            w.writerows(dict(r, new="1" if r["key"] not in seen else "", first_seen=seen.get(r["key"], t), checked=t) for r in rows)
    new = [r for r in occ + inv if r["key"] not in seen]
    with open(seen_p, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["key", "first_seen"])
        if not seen:
            w.writeheader()
        for r in new:
            w.writerow({"key": r["key"], "first_seen": t})
    groups = {}
    for x in W.values():
        groups[x["group"]] = groups.get(x["group"], 0) + 1
    line = lambda r: (f"- {'**NUOVO** ' if r['key'] not in seen else ''}**{r['artist']}** ({r['group']}, punteggio {r['score'] or 'n.d.'}), «{r['title']}» ({r['category'] or 'n.d.'})"
                      f" · {r['auction_house']}, {r['sale']} · {r['date'] or 'data n.d.'} · lotto {r['lot'] or '–'} · stima {r['estimate'] or 'n.d.'}"
                      + (f" · offerta attuale {r['current_bid']}" if r['current_bid'] else "")
                      + (f" · offerta di partenza suggerita circa {r['suggested_offer_eur']} €" if r['suggested_offer_eur'] else "") + f" · {r['url']}")
    md = [f"# Controllo aste allargato del {t}", "",
          f"Artisti controllati: {len(W)} ({', '.join(f'{g} {n}' for g, n in groups.items())}).",
          f"Filtri: opere uniche, stima minima fino a {a.budget:,.0f} € (invenduti fino a {a.offer_cap:,.0f} €), punteggio di sintesi almeno {a.min_score:g}; gli artisti scelti sono sempre inclusi.",
          f"Occasioni in arrivo: {len(occ)}. Invenduti degli ultimi {a.days} giorni: {len(inv)}. Nuovi rispetto ai controlli precedenti: {len(new)}.", "",
          "## Occasioni in arrivo", ""] + ([line(r) for r in occ] or ["Nessuna."]) + ["",
          "## Invenduti (trattabili dopo l'asta)", "",
          "Si contatta il dipartimento della casa d'asta indicando vendita e lotto; il prezzo finale paga comunque la commissione dell'acquirente.", ""] + \
         ([line(r) for r in inv] or ["Nessuno."])
    open(os.path.join(a.out, "report.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
