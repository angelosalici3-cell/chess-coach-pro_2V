"""Taipei Fine Arts Museum yearly acquisition lists (data.taipei, one CSV per year: 臺北市立美術館YYYY典藏目錄)
-> extra_tfam.csv for museum_acquisitions.py. Artist names there are in Chinese, so they are matched to the
radar through the Chinese labels (zh, zh-hant, zh-tw, zh-hk) of the Wikidata items carrying the artist's Artsy ID.

Usage: python3 tfam_extra.py tfam_dir out.csv artists.csv [artists2.csv ...]
"""
import csv, glob, os, re, sys, time
import requests

D, OUT = sys.argv[1:3]
slugs, name = [], {}
for p in sys.argv[3:]:
    for r in csv.DictReader(open(p, encoding="utf-8")):
        slugs.append(r["slug"]); name[r["slug"]] = r["name"]
slugs = sorted(set(slugs))
zh = {}
for i in range(0, len(slugs), 300):
    vals = " ".join('"' + s.replace('"', '') + '"' for s in slugs[i:i + 300])
    q = f"""SELECT ?artsy ?l WHERE {{ VALUES ?artsy {{ {vals} }} ?a wdt:P2042 ?artsy ; rdfs:label ?l .
          FILTER(lang(?l) IN ("zh", "zh-hant", "zh-tw", "zh-hk", "zh-hans")) }}"""
    for attempt in range(5):
        try:
            r = requests.post("https://query.wikidata.org/sparql", data={"query": q}, timeout=180,
                              headers={"Accept": "application/sparql-results+json", "User-Agent": "artsy-research-script/1.0"})
            for b in r.json()["results"]["bindings"]:
                zh.setdefault(b["l"]["value"].strip(), set()).add(b["artsy"]["value"])
            break
        except (requests.RequestException, ValueError) as e:
            print("retry", e); time.sleep(5 * 2 ** attempt)
    time.sleep(1)
print(len(zh), "Chinese labels")
rows = []
for f in sorted(glob.glob(os.path.join(D, "*.csv"))):
    y = re.search(r"(20\d\d)", os.path.basename(f))
    if not y:
        continue
    for r in csv.DictReader(open(f, encoding="utf-8-sig")):
        n = (r.get("作者") or "").strip()
        hit = zh.get(n) or set()
        if len(hit) == 1:
            s = next(iter(hit))
            rows.append({"museum": "Taipei Fine Arts Museum", "name": name[s], "birth_year": "", "acq_year": y.group(1),
                         "title": (r.get("品名") or "")[:120], "object_id": r.get("分類號") or ""})
w = csv.DictWriter(open(OUT, "w", newline="", encoding="utf-8"), fieldnames=["museum", "name", "birth_year", "acq_year", "title", "object_id"])
w.writeheader(); w.writerows(rows)
print(len(rows), "TFAM acquisitions matched to radar artists")
