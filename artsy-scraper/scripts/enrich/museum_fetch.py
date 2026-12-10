"""Download recent museum acquisitions from museums' public APIs into a common format.

Usage: python3 museum_fetch.py <source> out.csv [--since 2015]
Sources:
  aic   Art Institute of Chicago public API (CC0): artworks with fiscal_year >= since (fiscal year of acquisition),
        artist birth year from the agents endpoint.
  smk   SMK, Statens Museum for Kunst, Copenhagen (open API, CC0): works with an acquisition date >= since.
  jps   Japan Search (jpsearch.go.jp), database "syozo": the National Museums of Art of Japan (MOMAT Tokyo,
        Kyoto, Osaka, Western Art, Crafts, ...). Fields used: 6 museum (English), 10 artist (English, "NAME, Given (1929 - )"),
        18 birth year, 34 acquisition year, 36 acquisition method (English). One keyword query per artist name
        (--artists CSV files); all hits are kept, matching is done by museum_acquisitions.py.
Output columns: museum, name, birth_year, acq_year, title, object_id
Read by museum_acquisitions.py (files named extra_*.csv in the museums directory).
"""
import argparse, csv, re, time
import requests

s = requests.Session()
s.headers.update({"User-Agent": "artsy-research-script/1.0", "AIC-User-Agent": "artsy-research-script/1.0"})


def get(url, method="GET", **kw):
    for attempt in range(6):
        try:
            r = s.request(method, url, timeout=120, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {r.status_code}")
            return r.json()
        except (requests.RequestException, ValueError) as e:
            print(f"  retry {3 * 2 ** attempt}s {e!r}"[:200], flush=True); time.sleep(3 * 2 ** attempt)
    raise RuntimeError(f"no answer from {url}")


def year(v):
    m = re.search(r"(1[5-9]\d\d|20[0-2]\d)", str(v or ""))
    return int(m.group(1)) if m else None


def aic(since):
    rows, ids = [], set()
    for lo, hi in [(y, y) for y in range(since, 2027)]:  # one fiscal year per query keeps each under the 10,000 cap
        page = 1
        while True:
            d = get("https://api.artic.edu/api/v1/artworks/search", method="POST",
                    json={"query": {"range": {"fiscal_year": {"gte": lo, "lte": hi}}},
                          "fields": ["id", "title", "artist_id", "artist_title", "fiscal_year"], "limit": 100, "page": page})
            for x in d.get("data") or []:
                if x.get("artist_id"):
                    rows.append(x); ids.add(x["artist_id"])
            tp = (d.get("pagination") or {}).get("total_pages") or 0
            if page >= tp or page * 100 >= 10000:
                break
            page += 1; time.sleep(1)
        print(f"  AIC {lo}: {len(rows)} works so far", flush=True)
    birth = {}
    ids = sorted(ids)
    for i in range(0, len(ids), 100):
        d = get("https://api.artic.edu/api/v1/agents", params={"ids": ",".join(map(str, ids[i:i + 100])), "fields": "id,title,birth_date", "limit": 100})
        for a in d.get("data") or []:
            birth[a["id"]] = (a.get("title"), year(a.get("birth_date")))
        time.sleep(1)
    out = []
    for x in rows:
        n, b = birth.get(x["artist_id"], (x.get("artist_title"), None))
        out.append({"museum": "Art Institute of Chicago", "name": n or x.get("artist_title") or "", "birth_year": b or "",
                    "acq_year": x.get("fiscal_year") or "", "title": (x.get("title") or "")[:120], "object_id": x["id"]})
    return out


def smk(since):
    out, offset, rows = [], 0, 2000
    flt = f"[acquisition_date:{since}-01-01T00:00:00.000Z;2027-01-01T00:00:00.000Z]"
    while True:
        d = get("https://api.smk.dk/api/v1/art/search/", params={"keys": "*", "offset": offset, "rows": rows, "range": flt,
                                                               "fields": "object_number,titles,production,acquisition_date"})
        items = d.get("items") or []
        for it in items:
            y = year(it.get("acquisition_date"))
            for p in it.get("production") or []:
                n = p.get("creator") or ""
                if not n:
                    continue
                out.append({"museum": "SMK Copenhagen", "name": n, "birth_year": year(p.get("creator_date_of_birth")) or "",
                            "acq_year": y or "", "title": ((it.get("titles") or [{}])[0].get("title") or "")[:120],
                            "object_id": it.get("object_number")})
        offset += rows
        print(f"  SMK {offset}/{d.get('found')}", flush=True)
        if not items or offset >= (d.get("found") or 0):
            break
        time.sleep(1)
    return out


def jps(since, artists=None):
    """One keyword search per artist (the API pages only through the first ~1,500 hits of a query)."""
    out, names = [], []
    for path in artists or []:
        names += [r["name"] for r in csv.DictReader(open(path, encoding="utf-8")) if r.get("name")]
    names = sorted(set(names))
    for k, nm in enumerate(names):
        d = get("https://jpsearch.go.jp/api/item/search/jps-cross", params={"f-db": "syozo", "size": 100, "keyword": nm})
        for it in d.get("list") or []:
            raw = it.get("syozo-10-s") or it.get("syozo-9-s") or ""
            en = re.sub(r"\s*\(.*$", "", raw).strip()
            if "," in en:  # "KUSAMA, Yayoi" -> "Yayoi Kusama"
                last, first = [x.strip() for x in en.split(",", 1)]
                en = f"{first} {last.title()}"
            y = year(it.get("syozo-34-s"))
            out.append({"museum": it.get("syozo-6-s") or it.get("syozo-5-s") or "", "name": en,
                        "birth_year": year(it.get("syozo-18-s")) or year(raw) or "", "acq_year": y or "",
                        "title": ((it.get("syozo-21-s") or it.get("syozo-20-s") or "") + (f" [{it.get('syozo-36-s')}]" if it.get("syozo-36-s") else ""))[:120],
                        "object_id": it.get("id")})
        if k % 250 == 0:
            print(f"  JPS {k}/{len(names)} artists, {len(out)} records", flush=True)
        time.sleep(0.5)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source", choices=["aic", "smk", "jps"])
    ap.add_argument("out")
    ap.add_argument("--since", type=int, default=2015)
    ap.add_argument("--artists", action="append", default=[], help="jps: CSV files with a name column")
    a = ap.parse_args()
    rows = jps(a.since, a.artists) if a.source == "jps" else {"aic": aic, "smk": smk}[a.source](a.since)
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["museum", "name", "birth_year", "acq_year", "title", "object_id"]); w.writeheader(); w.writerows(rows)
    print(len(rows), "rows")
