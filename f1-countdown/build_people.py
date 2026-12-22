#!/usr/bin/env python3
"""Build people.json: driver photos + team logos as LINKS ONLY (no images are stored in this repo).

Sources
  * Jolpica  (api.jolpi.ca)            current driver standings -> driverId, Wikipedia title, constructor
  * OpenF1   (api.openf1.org)          who is on the 2026 grid, headshot_url (media.formula1.com), team
  * Wikimedia Commons / en.wikipedia   lead image per driver (or a hand-picked override), licence + credit
  * Apple Vision (crop_faces.swift)    square head-and-shoulders crop, as fractions of the thumbnail

Usage:  python3 build_people.py [--workdir DIR]       (needs macOS + `swift`, and Pillow only for QA sheet)
Downloads/crops/QA images go to the workdir (default: ../../research-media next to the scratchpad).
Requests are throttled and send a generic User-Agent.
"""
import hashlib, html, json, os, re, subprocess, sys, time, urllib.parse, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("PEOPLE_WORKDIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".work", "people"))
IMG = os.path.join(WORK, "img")
UA = {"User-Agent": "P1tl8n3-research/1.0"}
THROTTLE = 1.6
os.makedirs(IMG, exist_ok=True)

# ---- hand picks ---------------------------------------------------------------------------
# Commons filename to use instead of the Wikipedia lead image (lead was old, tiny, in a car/helmet, or missing).
WIKI_OVERRIDES = {
    "russell":        "Podium celebration at the 2026 Australian Grand Prix (028A8767) cropped.jpg",
    "norris":         "2026 Chinese GP - Lando Norris (cropped).jpg",
    "alonso":         "2026 Chinese GP - Fernando Alonso.jpg",
    "hulkenberg":     "2026 Chinese GP - Nico Hulkenberg.jpg",
    "leclerc":        "Charles Leclerc at the Melbourne Walk during the 2026 Australian Grand Prix (028A8638) (cropped).jpg",
    "max_verstappen": "Max Verstappen at the Red Bull Fan Zone – Crown Riverwalk, Melbourne (028A7659) - cropped.jpg",
}
# No usable recent portrait on Commons (lead is 2017-2022, tiny, or only helmeted in-car shots): leave out.
WIKI_OMIT = {"gasly", "perez", "rafael_camara", "ryo_hirakawa"}

# Team logos. src = commons|en. file = filename on that wiki. (Commons = public domain/CC0; en = non-free fair use)
TEAM_LOGOS = {
    "mercedes":     ("Mercedes-AMG Petronas F1 Team logo (2026).svg", "Mercedes-AMG Petronas"),
    "ferrari":      ("Scuderia Ferrari HP logo 24.svg", "Scuderia Ferrari"),
    "red_bull":     ("Red Bull Racing Logo 2026.svg", "Red Bull Racing"),
    "mclaren":      ("McLaren Speedmark.svg", "McLaren"),
    "rb":           ("VCARB F1 logo.svg", "Racing Bulls"),
    "alpine":       ("BWT Alpine F1 Team Logo.png", "Alpine"),
    "haas":         ("TGR Haas F1 Team Logo (2026).svg", "Haas"),
    "audi":         ("Audif1.com logo17 (cropped).svg", "Audi"),
    "williams":     ("Atlassian Williams F1 Team logo.svg", "Williams"),
    "aston_martin": ("Aston Martin Aramco 2024 logo.png", "Aston Martin"),
    "cadillac":     ("Cadillac Formula 1 Team logo.png", "Cadillac"),
}
# formula1.com's own team logos (white, current season), by constructorId -> the slug in its image paths.
F1_TEAM_SLUG = {"mercedes": "mercedes", "ferrari": "ferrari", "red_bull": "redbullracing", "mclaren": "mclaren",
                "rb": "racingbulls", "alpine": "alpine", "haas": "haasf1team", "audi": "audi", "williams": "williams",
                "aston_martin": "astonmartin", "cadillac": "cadillac"}
OPENF1_TEAM = {"McLaren": "mclaren", "Red Bull Racing": "red_bull", "Audi": "audi", "Alpine": "alpine",
               "Cadillac": "cadillac", "Mercedes": "mercedes", "Aston Martin": "aston_martin",
               "Ferrari": "ferrari", "Williams": "williams", "Racing Bulls": "rb", "Haas F1 Team": "haas"}

# ---- http ---------------------------------------------------------------------------------
_last = [0.0]
def fetch(url, tries=6):
    for i in range(tries):
        wait = THROTTLE - (time.time() - _last[0])
        if wait > 0: time.sleep(wait)
        _last[0] = time.time()
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            ra = e.headers.get("Retry-After")
            time.sleep(float(ra) if ra and ra.isdigit() else 20 * (i + 1))
        except Exception:
            time.sleep(10)
    return None

def jget(url):
    b = fetch(url)
    return json.loads(b) if b else None

def cache(url, name):
    p = os.path.join(IMG, name)
    if not (os.path.exists(p) and os.path.getsize(p) > 0):
        b = fetch(url)
        if not b: return None
        open(p, "wb").write(b)
    return p

def clean(u):  # drop tracking query + normalise thumb host
    u = u.split("?")[0]
    return u.replace("://thumb.wikimedia.org/", "://upload.wikimedia.org/")

def thumb_url(fn, width):
    fn = fn.replace(" ", "_"); h = hashlib.md5(fn.encode()).hexdigest(); q = urllib.parse.quote(fn)
    return f"https://upload.wikimedia.org/wikipedia/commons/thumb/{h[0]}/{h[:2]}/{q}/{width}px-{q}"

# ---- grid ---------------------------------------------------------------------------------
def load_grid():
    st = jget("https://api.jolpi.ca/ergast/f1/current/driverstandings.json")["MRData"]["StandingsTable"]["StandingsLists"][0]
    ses = jget("https://api.openf1.org/v1/sessions?year=2026&session_name=Race")[-1]["session_key"]
    of1 = {d["driver_number"]: d for d in jget(f"https://api.openf1.org/v1/drivers?session_key={ses}")}
    grid = {}
    for s in st["DriverStandings"]:
        d = s["Driver"]; num = int(d["permanentNumber"])
        o = of1.get(num)
        team = OPENF1_TEAM.get(o["team_name"]) if o else s["Constructors"][0]["constructorId"]
        headshot = o.get("headshot_url") if o else None
        if not o:  # not in the final race: take the newest OpenF1 record for that number
            hist = jget(f"https://api.openf1.org/v1/drivers?driver_number={num}") or []
            hist = [h for h in hist if h.get("headshot_url")]
            headshot = hist[-1]["headshot_url"] if hist else None
        if headshot: headshot = headshot.replace("/1col/", "/3col/")  # 1col is only 93px; 3col is 319px
        grid[d["driverId"]] = dict(name=f'{d["givenName"]} {d["familyName"]}', title=urllib.parse.unquote(d["url"].split("/")[-1]),
                                   team=team, active=bool(o), headshot=headshot)
    return grid

# ---- wiki photo metadata --------------------------------------------------------------------
def lead_images(titles):
    out = {}
    for i in range(0, len(titles), 40):
        r = jget("https://en.wikipedia.org/w/api.php?action=query&format=json&prop=pageimages&piprop=name&redirects=1&titles="
                 + urllib.parse.quote("|".join(titles[i:i + 40])))
        norm = {}
        for n in r["query"].get("normalized", []): norm[n["to"]] = n["from"]
        redir = {x["to"]: x["from"] for x in r["query"].get("redirects", [])}
        for p in r["query"]["pages"].values():
            src = redir.get(p["title"], p["title"]); src = norm.get(src, src)
            out[src.replace(" ", "_")] = p.get("pageimage")
    return out

def commons_info(files):
    out = {}
    files = list(files)
    for i in range(0, len(files), 40):
        r = jget("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo&iiprop=extmetadata|size|url&titles="
                 + urllib.parse.quote("|".join("File:" + f for f in files[i:i + 40])))
        for p in r["query"]["pages"].values():
            if "imageinfo" in p: out[p["title"][5:].replace(" ", "_")] = p["imageinfo"][0]
    return out

def meta(ii):
    m = ii["extmetadata"]; v = lambda k: (m.get(k) or {}).get("value", "")
    credit = html.unescape(re.sub(r"<[^>]+>", "", v("Artist"))).strip()
    d = re.search(r"(\d{4}-\d{2})", v("DateTimeOriginal")) or re.search(r"(\d{4}-\d{2})", v("DateTime"))
    return dict(credit=credit, licence=v("LicenseShortName"), licenceUrl=v("LicenseUrl") or None,
                date=d.group(1) if d else None, page=ii["descriptionurl"])

# ---- crops via Swift/Vision -------------------------------------------------------------------
def crops(paths):
    if not paths: return {}
    return json.loads(subprocess.check_output(["swift", os.path.join(HERE, "crop_faces.swift")] + paths))

def main():
    grid = load_grid()
    print(len(grid), "drivers in standings;", sum(g["active"] for g in grid.values()), "on the final-race grid")
    leads = lead_images([g["title"] for g in grid.values()])
    chosen = {}
    for did, g in grid.items():
        if did in WIKI_OMIT: continue
        fn = WIKI_OVERRIDES.get(did) or leads.get(g["title"].replace(" ", "_"))
        if fn: chosen[did] = fn.replace(" ", "_")
    info = commons_info(set(chosen.values()))

    jobs = {}  # driverId -> dict(path, meta, url)
    for did, fn in chosen.items():
        ii = info.get(fn)
        if not ii: print("no Commons info for", did, fn); continue
        W, H = ii["width"], ii["height"]
        want = 500 if H >= W else 960
        url = thumb_url(fn, want) if W > want else clean(ii["url"])
        ext = os.path.splitext(fn)[1].lower() or ".jpg"
        p = cache(url, f"wiki_{did}{ext}")
        if not p: print("download failed", did, url); continue
        jobs[did] = dict(path=p, url=url, **meta(ii))
    wiki_crops = crops([j["path"] for j in jobs.values()])

    f1_paths = {}
    for did, g in grid.items():
        if g["headshot"]:
            p = cache(g["headshot"], f"f1_{did}.png")
            if p: f1_paths[did] = p
    f1_crops = crops(list(f1_paths.values()))

    drivers = {}
    for did, g in grid.items():
        e = {"name": g["name"], "team": g["team"], "active": g["active"]}
        j = jobs.get(did)
        if j:
            c = wiki_crops[j["path"]].get("crop")
            if c: e["wiki"] = dict(img=j["url"], crop=[round(x, 4) for x in c], credit=j["credit"], licence=j["licence"],
                                   licenceUrl=j["licenceUrl"], page=j["page"], date=j["date"])
            else: print("NO FACE (wiki dropped):", did)
        if did in f1_paths:
            c = f1_crops[f1_paths[did]].get("crop")
            if c: e["f1"] = dict(img=g["headshot"], crop=[round(x, 4) for x in c])
            else: print("NO FACE (f1 dropped):", did)
        if "wiki" in e or "f1" in e: drivers[did] = e

    # ---- teams
    teams = {}
    byrepo = {"commons": "https://commons.wikimedia.org/w/api.php", "en": "https://en.wikipedia.org/w/api.php"}
    for tid, (fn, name) in TEAM_LOGOS.items():
        r = jget(byrepo["en"] + "?action=query&format=json&prop=imageinfo&iiprop=extmetadata|size|url&iiurlwidth=500&titles="
                 + urllib.parse.quote("File:" + fn))
        p = list(r["query"]["pages"].values())[0]
        if "imageinfo" not in p: print("logo missing", tid, fn); continue
        ii = p["imageinfo"][0]; m = meta(ii)
        nonfree = (ii["extmetadata"].get("NonFree") or {}).get("value") == "true" or p.get("imagerepository") == "local"
        url = clean(ii.get("thumburl") or ii["url"])
        path = cache(url, f"logo_{tid}.png")
        if not path: print("logo download failed", tid); continue
        teams[tid] = {"name": name, "logo": {
            "img": url, "credit": "Team / trademark owner (via Wikipedia)" if nonfree else (m["credit"] or "Wikimedia Commons"),
            "licence": "Non-free (fair use, en.wikipedia)" if nonfree else m["licence"], "page": m["page"],
            "dark": logo_is_dark(path)}}

    add_f1_logos(teams)
    out = {"note": ("Links only; the app downloads each image from its original host and caches it. "
                    "wiki.* = Wikimedia Commons photos (credit/licence/page given; CC BY-SA needs attribution + share-alike, crop = derivative). "
                    "f1.* = formula1.com headshots via OpenF1 (F1 copyright, private use). "
                    "crop = [x,y,w,h] fractions of the downloaded image, top-left origin, square in pixels. "
                    "teams.*.logo: Commons public-domain/CC0 where possible, else en.wikipedia non-free (fair use) - private use only. "
                    "teams.*.f1: the team's current full-colour logo from formula1.com (the team's copyright, private use). "
                    "dark=true means a mostly dark logo: show it on a light chip. 'active' = on the final 2026 race grid."),
           "generated": time.strftime("%Y-%m-%d"), "drivers": drivers, "teams": teams}
    json.dump(out, open(os.path.join(HERE, "people.json"), "w"), ensure_ascii=False, indent=2)
    print("wrote people.json:", len(drivers), "drivers,", len(teams), "teams")
    contact_sheet(out)

# near-black marks (checked by eye on #121214): need a light chip on dark backgrounds
# Teams whose formula1.com colour logo is black: on the app's dark carbon they take F1's white version instead,
# as formula1.com itself shows them on dark (checked by eye).
F1_LOGO_WHITE_ON_DARK = {"mercedes", "audi", "aston_martin", "cadillac"}

def f1_team_logos():
    """formula1.com's full-colour team logos (2026<slug>logo.webp; the *logowhite files are the teams-page white ones), as 256 px PNGs: {constructorId: url}."""
    page = fetch("https://www.formula1.com/en/teams").decode("utf-8", "replace")
    found = {}
    for m in re.finditer(r"https://media\.formula1\.com/image/upload/[^\"'\s]*?/(v\d+)/common/f1/(\d{4})/([a-z0-9]+)/\2\3logo(?:white)?\.webp", page):
        version, year, slug = m.groups()
        if slug not in found or year > found[slug][1]:
            found[slug] = (version, year)
    out = {}
    for tid, slug in F1_TEAM_SLUG.items():
        if slug not in found: print("no formula1.com logo for", tid); continue
        version, year = found[slug]
        kind = "logowhite" if tid in F1_LOGO_WHITE_ON_DARK else "logo"
        url = f"https://media.formula1.com/image/upload/c_fit,w_256,h_256/f_png/q_auto/{version}/common/f1/{year}/{slug}/{year}{slug}{kind}.webp"
        if cache(url, f"f1logo_{tid}.png"): out[tid] = url
        else: print("formula1.com logo download failed", tid)
    return out

def add_f1_logos(teams):
    for tid, url in f1_team_logos().items():
        team = teams.setdefault(tid, {"name": TEAM_LOGOS.get(tid, (None, tid))[1]})
        team["f1"] = {"img": url, "credit": "the team, via formula1.com", "licence": "© the team (private use)",
                      "page": "https://www.formula1.com/en/teams", "dark": False}

def logo_is_dark(path):
    from PIL import Image
    im = Image.open(path).convert("RGBA"); px = im.getdata()
    num = den = 0.0
    for r, g, b, a in px:
        if a > 40:
            num += a * (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255; den += a
    return bool(den and num / den < 0.5)

def contact_sheet(out):
    from PIL import Image, ImageDraw, ImageFont
    S = 110; cell_w, cell_h = 250, 170
    ds = list(out["drivers"].items()); cols = 4
    rows = (len(ds) + cols - 1) // cols
    ts = list(out["teams"].items()); trows = (len(ts) + 3) // 4
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h + trows * 110 + 40), (11, 11, 13))
    d = ImageDraw.Draw(sheet)
    try: font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 15)
    except Exception: font = ImageFont.load_default()
    def avatar(path, crop):
        im = Image.open(path).convert("RGBA"); W, H = im.size
        x, y, w, h = crop
        a = im.crop((int(x * W), int(y * H), int((x + w) * W), int((y + h) * H))).resize((S, S))
        bg = Image.new("RGBA", (S, S), (40, 40, 46, 255)); bg.alpha_composite(a)
        mask = Image.new("L", (S, S), 0); ImageDraw.Draw(mask).ellipse((0, 0, S - 1, S - 1), fill=255)
        bg.putalpha(mask); return bg
    for i, (did, e) in enumerate(ds):
        cx, cy = (i % cols) * cell_w, (i // cols) * cell_h
        for k, key in enumerate(("wiki", "f1")):
            if key in e:
                pth = os.path.join(IMG, f"{'wiki' if key == 'wiki' else 'f1'}_{did}")
                cand = [os.path.join(IMG, f) for f in os.listdir(IMG) if f.startswith(("wiki_" if key == "wiki" else "f1_") + did + ".")]
                if cand: sheet.paste(avatar(cand[0], e[key]["crop"]), (cx + 8 + k * (S + 6), cy + 8), avatar(cand[0], e[key]["crop"]))
        d.text((cx + 8, cy + S + 14), f'{e["name"]} ({e["team"]})', fill=(235, 235, 235), font=font)
        d.text((cx + 8, cy + S + 34), ("wiki " if "wiki" in e else "-    ") + ("f1" if "f1" in e else "-"), fill=(150, 150, 160), font=font)
    y0 = rows * cell_h + 20
    for i, (tid, t) in enumerate(ts):
        x, y = (i % 4) * cell_w + 8, y0 + (i // 4) * 110
        p = os.path.join(IMG, f"logo_{tid}.png"); im = Image.open(p).convert("RGBA"); im.thumbnail((200, 70))
        if t["logo"]["dark"]:
            chip = Image.new("RGBA", (im.width + 16, im.height + 16), (235, 235, 235, 255)); chip.alpha_composite(im, (8, 8)); im = chip
        sheet.paste(im, (x, y), im); d.text((x, y + 80), f'{tid}{" [dark]" if t["logo"]["dark"] else ""}', fill=(150, 150, 160), font=font)
    sheet.save(os.path.join(WORK, "people-contact-sheet.png"))
    print("contact sheet written")

def f1_logos_only():
    """`python3 build_people.py --f1-logos`: add or refresh formula1.com's team logos in people.json, nothing else."""
    path = os.path.join(HERE, "people.json")
    data = json.load(open(path))
    add_f1_logos(data["teams"])
    note = data.get("note", "")
    extra = ("teams.*.f1: the team's current full-colour logo from formula1.com, or its white one where the colour logo "
             "is black (Mercedes, Audi, Aston Martin, Cadillac) (the team's copyright, private use). ")
    note = note.replace(extra.replace("full-colour", "white"), "")
    if extra not in note: note = note.replace("dark=true", extra + "dark=true", 1)
    data["note"] = note
    json.dump(data, open(path, "w"), ensure_ascii=False, indent=2)
    print("added formula1.com logos for", sum("f1" in t for t in data["teams"].values()), "teams")

if __name__ == "__main__":
    if "--f1-logos" in sys.argv: f1_logos_only()
    else: main()
