"""Museum collections holding works by each artist, from Wikidata (CC0), matched by Artsy artist ID (P2042).

Usage: python3 wikidata_collections.py out.csv artists.csv [artists2.csv ...]   (CSV with a slug column)
For every work whose creator (P170) carries the artist's Artsy ID, reads its collections (P195) and the
start time qualifier (P580), when given: that is the acquisition year. Only collections that are museums
(instance of a subclass of museum, Q33506) are kept. Resumable through out.csv.part (raw rows).
Output per slug: wd_museums (distinct museums), wd_museum_names, wd_acq (museum:year pairs with a start time).
"""
import csv, collections, os, sys, time
import requests

OUT = sys.argv[1]
EP = "https://query.wikidata.org/sparql"
H = {"Accept": "application/sparql-results+json", "User-Agent": "artsy-research-script/1.0"}


def sparql(q):
    for attempt in range(6):
        try:
            r = requests.post(EP, data={"query": q}, headers=H, timeout=180)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {r.status_code}")
            return r.json()["results"]["bindings"]
        except (requests.RequestException, ValueError) as e:
            print(f"  retry {5 * 2 ** attempt}s {e!r}"[:200], flush=True); time.sleep(5 * 2 ** attempt)
    raise RuntimeError("Wikidata did not answer")


slugs = []
for p in sys.argv[2:]:
    slugs += [r["slug"] for r in csv.DictReader(open(p, encoding="utf-8"))]
slugs = sorted(set(slugs))
part = OUT + ".part"
done = set()
if os.path.exists(part):
    done = {r["slug"] for r in csv.DictReader(open(part, encoding="utf-8"))}
    done |= set(open(part + ".done").read().split()) if os.path.exists(part + ".done") else set()
todo = [s for s in slugs if s not in done]
print(f"{len(todo)} artists to query", flush=True)
new = not os.path.exists(part)
fh = open(part, "a", newline="", encoding="utf-8"); w = csv.writer(fh)
if new:
    w.writerow(["slug", "coll", "label", "start"])
dfh = open(part + ".done", "a")
B = 150
for i in range(0, len(todo), B):
    chunk = todo[i:i + B]
    vals = " ".join('"' + s.replace('"', '') + '"' for s in chunk)
    q = f"""SELECT DISTINCT ?artsy ?w ?coll ?collLabel ?start WHERE {{ VALUES ?artsy {{ {vals} }}
      ?a wdt:P2042 ?artsy . ?w wdt:P170 ?a ; p:P195 ?st . ?st ps:P195 ?coll . OPTIONAL {{ ?st pq:P580 ?start }}
      OPTIONAL {{ ?coll rdfs:label ?collLabel FILTER(lang(?collLabel) = "en") }} }}"""
    for b in sparql(q):
        w.writerow([b["artsy"]["value"], b["coll"]["value"].rsplit("/", 1)[-1], (b.get("collLabel") or {}).get("value", ""),
                    (b.get("start") or {}).get("value", "")[:4]])
    dfh.write("\n".join(chunk) + "\n"); fh.flush(); dfh.flush()
    if i % 1500 == 0:
        print(f"  {i}/{len(todo)}", flush=True)
    time.sleep(1)
fh.close(); dfh.close()

rows = list(csv.DictReader(open(part, encoding="utf-8")))
colls = sorted({r["coll"] for r in rows})
museum = set()
for i in range(0, len(colls), 300):
    vals = " ".join("wd:" + c for c in colls[i:i + 300])
    for b in sparql(f"SELECT DISTINCT ?c WHERE {{ VALUES ?c {{ {vals} }} ?c wdt:P31/wdt:P279* wd:Q33506 }}"):
        museum.add(b["c"]["value"].rsplit("/", 1)[-1])
    time.sleep(1)
by = collections.defaultdict(lambda: {"names": {}, "acq": set()})
for r in rows:
    if r["coll"] not in museum:
        continue
    d = by[r["slug"]]; d["names"][r["coll"]] = r["label"] or r["coll"]
    if r["start"].isdigit():
        d["acq"].add((r["label"] or r["coll"], int(r["start"])))
with open(OUT, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["slug", "wd_museums", "wd_museum_names", "wd_acq"]); w.writeheader()
    for s, d in sorted(by.items()):
        w.writerow({"slug": s, "wd_museums": len(d["names"]), "wd_museum_names": "; ".join(sorted(d["names"].values())),
                    "wd_acq": ";".join(f"{m}:{y}" for m, y in sorted(d["acq"], key=lambda x: -x[1]))})
print(len(by), "artists with works in museum collections;", len(museum), "of", len(colls), "collections are museums")
