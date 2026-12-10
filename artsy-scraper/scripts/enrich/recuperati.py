"""Recovered artists: living artists left out of the radar by the Artsy-follower gate (< 100 follows)
but with a market (>= 5 auction results) and a gallery career (>= 3 partner shows).

Usage: python3 recuperati.py signals.csv lots.csv artist_matrix_v7.csv out_dir

The full synthesis score needs data these artists lack (followers, Wikipedia, timeline), so they get a
reduced score built from what the matrix also has, then calibrated on the matrix:
  rec   = percentile of Artsy expert_score (museum collections, biennials, institutional shows, reviews)
  value = 50 + (rec - price percentile) / 2      recognition ahead of price
  solid = mean of sell-through (10 years) and 50 x price/mid-estimate (last 3 years), capped at 100
  reduced = 0.45 rec + 0.30 value + 0.25 solid
The same reduced score is computed for the matrix artists eligible for the synthesis score, and each
recovered artist's reduced score is mapped to the synthesis score with the same rank (quantile mapping):
`score_equiv` can then be read on the synthesis scale (e.g. the watch threshold of 60).
Outputs: out_dir/recuperati.csv (all, with museum acquisitions from data/radar/musei/acquisizioni.csv when present),
         out_dir/recuperati_watch.csv (slug,name,score for the wide auction watch: born 1940 or later, >= 3 lots, median <= 10,000 USD),
         out_dir/calibration.json
"""
import bisect, collections, csv, json, os, statistics, sys

SIG, LOTS, MATRIX, OUT = sys.argv[1:5]
YEAR = 2026
num = lambda x: float(x) if x not in ("", None) else None
M = [r for r in csv.DictReader(open(MATRIX, encoding="utf-8"))]
exp_ref = sorted(float(r["expert_score"] or 0) for r in M)
price_ref = sorted(float(r["median_usd_10y"]) for r in M if r["median_usd_10y"] and int(r["lots_sold_10y"] or 0) >= 3)
pct = lambda ref, v: 100 * bisect.bisect_left(ref, v) / len(ref) if v is not None else None
# expert percentile: ties at 0 get the mid-rank, like a percentile rank
def pct_mid(ref, v):
    lo, hi = bisect.bisect_left(ref, v), bisect.bisect_right(ref, v)
    return 100 * (lo + hi) / 2 / len(ref)


def reduced(e_pct, p_pct, st, pe):
    if e_pct is None or st is None:
        return None
    value = 50 + (e_pct - p_pct) / 2 if p_pct is not None else None
    solid = min(100, st) * .5 + min(100, 50 * pe) * .5 if pe is not None else min(100, st)
    parts = {"rec": (e_pct, .45), "value": (value, .30), "solid": (solid, .25)}
    have = [(v, w) for v, w in parts.values() if v is not None]
    return sum(v * w for v, w in have) / sum(w for _, w in have)


# calibration on the matrix
cal = []
for r in M:
    if r["eligible_synthesis"] != "1":
        continue
    rs = reduced(pct_mid(exp_ref, float(r["expert_score"] or 0)), pct(price_ref, num(r["median_usd_10y"])),
                 num(r["sell_through_10y"]), num(r["price_to_estimate_last3y"]))
    if rs is not None:
        cal.append((rs, float(r["score_synthesis"])))
red_ref = sorted(x for x, _ in cal); syn_ref = sorted(y for _, y in cal)


def rank(x):
    o = sorted(range(len(x)), key=lambda i: x[i]); r = [0] * len(x)
    for k, i in enumerate(o):
        r[i] = k
    return r


ra, rb = rank([x for x, _ in cal]), rank([y for _, y in cal])
n = len(cal); ma, mb = statistics.mean(ra), statistics.mean(rb)
rho = sum((a - ma) * (b - mb) for a, b in zip(ra, rb)) / (statistics.pstdev(ra) * statistics.pstdev(rb) * n)
equiv = lambda v: syn_ref[min(len(syn_ref) - 1, bisect.bisect_left(red_ref, v) * len(syn_ref) // len(red_ref))]

# lots of the recovered artists
L = collections.defaultdict(list)
for r in csv.DictReader(open(LOTS, encoding="utf-8")):
    L[r["slug"]].append(r)
out = []
for r in csv.DictReader(open(SIG, encoding="utf-8")):
    lots = [x for x in L.get(r["slug"], []) if x["sale_date"][:4].isdigit() and int(x["sale_date"][:4]) >= YEAR - 10]
    sold = [x for x in lots if x["bought_in"] not in ("True", "true", "1") and x["cents_usd"] and float(x["cents_usd"]) > 0]
    unsold = [x for x in lots if x["bought_in"] in ("True", "true", "1")]
    offered = len(sold) + len(unsold)
    st = round(100 * len(sold) / offered, 1) if offered >= 5 else None
    ratios = [float(x["cents"]) / ((float(x["est_low"]) + float(x["est_high"])) / 2) for x in sold
              if int(x["sale_date"][:4]) >= YEAR - 3 and x["cents"] and x["est_low"] and x["est_high"] and float(x["est_low"]) > 0]
    pe = round(statistics.median(ratios), 2) if len(ratios) >= 2 else None
    med = round(statistics.median(float(x["cents_usd"]) / 100 for x in sold)) if sold else None
    uniq3 = [x for x in sold if int(x["sale_date"][:4]) >= YEAR - 3 and x["category"] in ("Painting", "Work on Paper", "Sculpture")]
    e = float(r["expert_score"] or 0)
    rs = reduced(pct_mid(exp_ref, e), pct(price_ref, med) if len(sold) >= 3 else None, st, pe) if len(sold) >= 3 else None
    by = r["birthday"][:4]
    out.append({"slug": r["slug"], "name": r["name"], "nationality": r["nationality"], "birth_year": by,
                "age": YEAR - int(by) if by.isdigit() else "", "artsy_followers": r["follows"], "partner_shows": r["partner_shows"],
                "auction_results": r["auction_results"], "expert_score": int(e),
                "museum_collections": r["collected"], "biennials": r["biennial"], "solo_shows_institutions": r["solo_show"],
                "lots_sold_10y": len(sold), "sell_through_10y": st if st is not None else "", "price_to_estimate_last3y": pe if pe is not None else "",
                "median_usd_10y": med or "", "unique_sold_3y": len(uniq3),
                "unique_under_5k_usd_3y": sum(1 for x in uniq3 if float(x["cents_usd"]) / 100 <= 5400),
                "score_reduced": round(rs, 1) if rs is not None else "", "score_equiv": round(equiv(rs), 1) if rs is not None else "",
                "profile_url": r["profile_url"]})
_mus = os.path.join(os.path.dirname(os.path.abspath(MATRIX)), "musei", "acquisizioni.csv")
MUS = {r["slug"]: r for r in csv.DictReader(open(_mus, encoding="utf-8"))} if os.path.exists(_mus) else {}
for x in out:
    m = MUS.get(x["slug"]) or {}
    x["museum_acq_5y"] = m.get("acq_5y", ""); x["museum_acq_by"] = m.get("acq_by_museum", "")
out.sort(key=lambda x: -(x["score_equiv"] or 0))
os.makedirs(OUT, exist_ok=True)
w = csv.DictWriter(open(os.path.join(OUT, "recuperati.csv"), "w", newline="", encoding="utf-8"), fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
# watch: known birth year from 1940 on (Artsy often lacks death dates, so older or undated artists may be dead)
watch = [x for x in out if x["score_equiv"] != "" and x["lots_sold_10y"] >= 3 and (x["median_usd_10y"] or 1e12) <= 10000
         and str(x["birth_year"]).isdigit() and int(x["birth_year"]) >= 1940]
w = csv.DictWriter(open(os.path.join(OUT, "recuperati_watch.csv"), "w", newline="", encoding="utf-8"), fieldnames=["slug", "name", "score"])
w.writeheader(); w.writerows({"slug": x["slug"], "name": x["name"], "score": x["score_equiv"]} for x in watch)
summary = {"recovered_input": len(out), "with_score": sum(1 for x in out if x["score_equiv"] != ""),
           "watch": len(watch), "watch_score_ge_60": sum(1 for x in watch if x["score_equiv"] >= 60),
           "calibration_artists": n, "spearman_reduced_vs_synthesis": round(rho, 3)}
json.dump(summary, open(os.path.join(OUT, "calibration.json"), "w"), indent=1)
print(summary)
