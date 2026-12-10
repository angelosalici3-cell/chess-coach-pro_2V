"""Museum acquisitions per artist from museums' open collection data (CC0).

Usage: python3 museum_acquisitions.py museums_dir out.csv artists.csv [artists2.csv ...]
museums_dir holds the files as published by the museums on GitHub:
  moma_artworks.csv     MuseumofModernArt/collection  Artworks.csv  (DateAcquired, ConstituentID, BeginDate)
  whitney_artworks.csv  whitneymuseum/open-access     artworks.csv  (accession_number starts with the year)
  whitney_artists.csv   whitneymuseum/open-access     artists.csv   (begin_date)
  met_objects.csv       metmuseum/openaccess          MetObjects.csv (AccessionYear, Artist Display Name, Artist Begin Date)
  nga_objects.csv, nga_constituents.csv, nga_objects_constituents.csv
                        NationalGalleryOfArt/opendata data/*.csv (accessionnum starts with the year; role type "artist")
  cma_data.csv          ClevelandMuseumArt/openaccess data.csv (accession_number starts with the year;
                        creators like "Amy Arbus (American, b. 1954), photographer")
extra_*.csv files (museum_fetch.py: Art Institute of Chicago, National Museums of Art of Japan via Japan Search;
tfam_extra.py: Taipei Fine Arts Museum) add more museums in a common format.
If wikidata_collezioni.csv (wikidata_collections.py) sits next to out.csv, its dated museum acquisitions
(collection statements with a start time) are added too, except for the five museums above (already counted), nor for the museums in the extra files.
artists.csv: any CSV with slug, name and birthday (or birth_year) columns (artist_matrix_v7.csv, recuperati signals).

Matching: accent- and punctuation-free full name; when both sides have a birth year they must be within 1 year.
A name shared by several artists with no birth year to tell them apart is skipped.
Output per slug: acq_total, acq_5y (works acquired 2021 or later), acq_events_5y (distinct museum-year pairs since 2021), museums_5y, last_acq_year, acq_by_museum (e.g. MoMA:3;Whitney:1).
"""
import collections, csv, re, sys, unicodedata

csv.field_size_limit(10 ** 8)
MUS, OUT = sys.argv[1:3]
SINCE = 2021


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s).split())


def year(s):
    m = re.search(r"(1[89]\d\d|20[0-2]\d)", s or "")
    return int(m.group(1)) if m else None


idx = collections.defaultdict(list)  # name -> [(slug, birth)]
for path in sys.argv[3:]:
    for r in csv.DictReader(open(path, encoding="utf-8")):
        b = year(r.get("birthday") or r.get("birth_year") or "")
        if r.get("slug") and r.get("name") and all(s != r["slug"] for s, _ in idx[norm(r["name"])]):
            idx[norm(r["name"])].append((r["slug"], b))


SKIP = re.compile(r"^(unknown|anonymous|unidentified|various|artist unknown)")


def match(name, birth):
    if not norm(name) or SKIP.match(norm(name)):
        return None
    c = idx.get(norm(name)) or []
    if birth:
        c2 = [s for s, b in c if b is None or abs(b - birth) <= 1]
        exact = [s for s, b in c if b is not None and abs(b - birth) <= 1]
        c = exact if len(exact) == 1 else c2
    else:
        c = [s for s, _ in c]
    return c[0] if len(c) == 1 else None


acq = collections.defaultdict(list)  # slug -> [(museum, year)]
# MoMA: one row per work; several artists are comma-separated, with parallel BeginDate "(1941) (1950)"
for r in csv.DictReader(open(f"{MUS}/moma_artworks.csv", encoding="utf-8-sig")):
    y = year(r["DateAcquired"])
    names = [x.strip() for x in (r["Artist"] or "").split(",")]
    births = re.findall(r"\((\d{4})\)", r["BeginDate"] or "")
    for i, n in enumerate(names):
        s = match(n, int(births[i]) if i < len(births) and births[i] != "0000" else None)
        if s:
            acq[s].append(("MoMA", y))
wb = {r["id"]: year(r["begin_date"]) for r in csv.DictReader(open(f"{MUS}/whitney_artists.csv", encoding="utf-8"))}
for r in csv.DictReader(open(f"{MUS}/whitney_artworks.csv", encoding="utf-8")):
    y = year(r["accession_number"][:4])
    ids = [x.strip() for x in (r["artist_ids"] or "").split(",")]
    names = [x.strip() for x in (r["artists"] or "").split(",")] if len(ids) > 1 else [r["artists"]]
    for i, n in enumerate(names):
        s = match(n, wb.get(ids[i]) if i < len(ids) else None)
        if s:
            acq[s].append(("Whitney", y))
for r in csv.DictReader(open(f"{MUS}/met_objects.csv", encoding="utf-8-sig")):
    if r["Department"] not in ("Modern and Contemporary Art", "Photographs", "Drawings and Prints"):
        continue
    y = year(r["AccessionYear"])
    names = (r["Artist Display Name"] or "").split("|"); births = (r["Artist Begin Date"] or "").split("|")
    for i, n in enumerate(names):
        s = match(n, year(births[i]) if i < len(births) else None)
        if s:
            acq[s].append(("Met", y))
# National Gallery of Art, Washington
nga_c = {r["constituentid"]: (r["forwarddisplayname"], year(r["beginyear"])) for r in csv.DictReader(open(f"{MUS}/nga_constituents.csv", encoding="utf-8"))}
nga_y = {r["objectid"]: year(r["accessionnum"][:4]) for r in csv.DictReader(open(f"{MUS}/nga_objects.csv", encoding="utf-8"))}
for r in csv.DictReader(open(f"{MUS}/nga_objects_constituents.csv", encoding="utf-8")):
    if r["roletype"] != "artist" or r["constituentid"] not in nga_c:
        continue
    n, b = nga_c[r["constituentid"]]
    s = match(n, b)
    if s:
        acq[s].append(("NGA Washington", nga_y.get(r["objectid"])))
# Cleveland Museum of Art
for r in csv.DictReader(open(f"{MUS}/cma_data.csv", encoding="utf-8-sig")):
    y = year(r["accession_number"][:4])
    for c in re.split(r";\s*|\n", r["creators"] or ""):
        m = re.match(r"\s*([^(]+?)\s*\(([^)]*)\)", c)
        if not m:
            continue
        b = re.search(r"(?:b\.\s*|^|\s)(1[89]\d\d|20[0-2]\d)", m.group(2))
        s = match(m.group(1), int(b.group(1)) if b else None)
        if s:
            acq[s].append(("Cleveland", y))
# extra_*.csv from museum_fetch.py / tfam_extra.py: museum, name, birth_year, acq_year, title, object_id
import glob, os
seen_obj = set()
for f in sorted(glob.glob(f"{MUS}/extra_*.csv")):
    for r in csv.DictReader(open(f, encoding="utf-8")):
        key = (r["museum"], r["object_id"], r["name"])
        if key in seen_obj:  # the same work can come back from several keyword searches
            continue
        seen_obj.add(key)
        s = match(r["name"], int(r["birth_year"]) if str(r["birth_year"]).isdigit() else None)
        if s:
            acq[s].append((r["museum"].replace(",", " "), int(r["acq_year"]) if str(r["acq_year"]).isdigit() else None))
# Wikidata: dated acquisitions by other museums worldwide
_wd = os.path.join(os.path.dirname(os.path.abspath(OUT)), "wikidata_collezioni.csv")
SEEN = re.compile(r"museum of modern art|whitney|metropolitan museum|national gallery of art|cleveland museum|art institute of chicago|"
                  r"national museum of (modern |western )?art|national crafts museum|taipei fine arts", re.I)
if os.path.exists(_wd):
    for r in csv.DictReader(open(_wd, encoding="utf-8")):
        for x in filter(None, (r["wd_acq"] or "").split(";")):
            m, _, y = x.rpartition(":")
            if m and y.isdigit() and not SEEN.search(m):
                acq[r["slug"]].append((m.replace(",", " "), int(y)))
rows = []
for s, L in acq.items():
    recent = [m for m, y in L if y and y >= SINCE]
    c = collections.Counter(m for m, _ in L)
    events = {(m, y) for m, y in L if y and y >= SINCE}  # one gift of 100 photos counts once
    rows.append({"slug": s, "acq_total": len(L), "acq_5y": len(recent), "acq_events_5y": len(events), "museums_5y": len(set(recent)),
                 "last_acq_year": max((y for _, y in L if y), default=""),
                 "acq_by_museum": ";".join(f"{m}:{n}" for m, n in c.most_common())})
rows.sort(key=lambda r: (-r["acq_5y"], -r["acq_total"]))
w = csv.DictWriter(open(OUT, "w", newline="", encoding="utf-8"), fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(len(rows), "artists with acquisitions;", sum(1 for r in rows if r["acq_5y"]), "acquired since", SINCE)
