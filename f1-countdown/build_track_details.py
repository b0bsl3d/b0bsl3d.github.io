#!/usr/bin/env python3
"""Circuit details for tracks.json: sector splits, corners and their names, straight-mode or DRS zones, overtake
points, a pole lap trace and circuit facts.

Two steps, so the slow downloads happen once and the build can be rerun offline:

  fetch  downloads whatever is missing into a cache folder: bacinger/f1-circuits, MultiViewer v1 circuit data,
         OpenF1 qualifying (results, drivers, and a few fast laps per circuit including the top three
         qualifiers': positions, speed, gear, throttle, brake, DRS), Jolpica race winners and first races, and
         the FIA circuit-map PDFs named in the FIA file. About one request every two seconds.
  build  works from the cache only. It builds the outlines like build_tracks.py (with map bounds "b"), then for
         each circuit below reorders the outline (vertex 0 at the control line, vertices in the direction of
         travel), adds "d" (with corner names from corner_names.yaml and facts from circuit_facts.yaml) and
         writes tracks.json. With --qa it also draws one check picture per circuit.

  python3 build_track_details.py fetch --cache CACHE --fia fia_2026.yaml
  python3 build_track_details.py build --cache CACHE --fia fia_2026.yaml --out tracks.json [--qa QA_DIR]

Needs numpy, pyyaml, pypdf and pypdfium2 (pypdfium2 renders the FIA map to read where each straight-mode zone is
drawn to end; without it zone ends fall back to braking points); --qa also needs matplotlib.
See README.md for the "d" fields and the sources.
"""
import argparse, json, math, os, re, statistics, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

import numpy as np
import yaml

sys.dont_write_bytecode = True   # don't leave __pycache__ in the site folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_tracks  # noqa: E402

# Circuits that get details: Jolpica circuitId -> (bacinger id, F1 circuit key as used by OpenF1 and MultiViewer,
# season of the OpenF1 qualifying laps to use or None). The union of Jolpica's 2026 schedule and the app's 2027
# calendar (Fallback.swift). Bahrain and Jeddah use 2025 laps (their 2026 races were cancelled); Portimão and
# Istanbul have no OpenF1 data (it starts in 2023).
CIRCUITS = {
    "albert_park": ("au-1953", 10, 2026), "shanghai": ("cn-2004", 49, 2026), "suzuka": ("jp-1962", 46, 2026),
    "bahrain": ("bh-2002", 63, 2025), "jeddah": ("sa-2021", 149, 2025), "miami": ("us-2022", 151, 2026),
    "villeneuve": ("ca-1978", 23, 2026), "monaco": ("mc-1929", 22, 2026), "catalunya": ("es-1991", 15, 2026),
    "red_bull_ring": ("at-1969", 19, 2026), "silverstone": ("gb-1948", 2, 2026), "spa": ("be-1925", 7, 2026),
    "hungaroring": ("hu-1986", 4, 2026), "zandvoort": ("nl-1948", 55, 2026), "monza": ("it-1922", 39, 2026),
    "madring": ("es-2026", 153, 2026), "baku": ("az-2016", 144, 2026), "sepang": ("my-1999", 12, 2026),
    "marina_bay": ("sg-2008", 61, 2026), "americas": ("us-2012", 9, 2026), "rodriguez": ("mx-1962", 65, 2026),
    "interlagos": ("br-1940", 14, 2026), "vegas": ("us-2023", 152, 2026), "losail": ("qa-2004", 150, 2026),
    "yas_marina": ("ae-2009", 70, 2026), "portimao": ("pt-2008", 147, None), "istanbul": ("tr-2005", 59, None),
}
# Season whose race gives the lap count where 2026 has none (cancelled, or not on the 2026 calendar)
FACTS_FALLBACK_YEARS = {"bahrain": 2025, "jeddah": 2025, "portimao": 2021, "istanbul": 2021}
LAPS_PER_CIRCUIT = 4          # fastest qualifying lap of this many drivers
LAP_SAMPLES = 240             # samples of the pole lap in d.lap
M = 111_320.0                 # metres per degree of latitude
UA = "f1-countdown-track-builder/1.0"
PAUSE = 2.1                   # seconds between requests (OpenF1 allows 30 a minute without a key)
QUALIFIER = {"entry": -40.0, "exit": 40.0, "apex": 0.0, "mid": 0.0}   # metres from a corner's marker


# ---------------------------------------------------------------- downloads

def get(url, path, binary=False):
    """Download url to path unless the cache already has it (or a .missing marker). Returns the path or None."""
    if os.path.exists(path):
        return path
    if os.path.exists(path + ".missing"):
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code in (404, 403):
                open(path + ".missing", "w").write(f"{e.code} {url}\n")
                print(f"  {e.code} {url}", file=sys.stderr)
                time.sleep(PAUSE)
                return None
            if e.code == 429 or e.code >= 500:
                time.sleep(20 * (attempt + 1)); continue
            raise
        except urllib.error.URLError:
            time.sleep(10 * (attempt + 1))
    else:
        raise RuntimeError("giving up on " + url)
    with open(path, "wb") as fh:
        fh.write(data)
    print("  got", os.path.relpath(path), file=sys.stderr)
    time.sleep(PAUSE)
    return path

def openf1(endpoint, query, path):
    q = "&".join(f"{k}={urllib.parse.quote(str(v), safe='')}" if not k.endswith(("<=", ">="))
                 else f"{urllib.parse.quote(k, safe='')}{urllib.parse.quote(str(v), safe='')}"
                 for k, v in query.items())
    return get(f"https://api.openf1.org/v1/{endpoint}?{q}", path)

def ts(s):
    return datetime.fromisoformat(s).timestamp()

def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")

def pick_laps(laps, n=LAPS_PER_CIRCUIT):
    """The fastest complete lap of each driver, the n fastest drivers."""
    ok = [l for l in laps if l.get("lap_duration") and l.get("duration_sector_1") and l.get("duration_sector_2")
          and l.get("duration_sector_3") and not l.get("is_pit_out_lap") and l.get("date_start")]
    best = {}
    for l in sorted(ok, key=lambda l: l["lap_duration"]):
        best.setdefault(l["driver_number"], l)
    return sorted(best.values(), key=lambda l: l["lap_duration"])[:n]

def pole_lap(cache, year, key, position=1):
    """The pole position lap (or position 2, 3...): {"lap": OpenF1 lap, "code": "RUS", "time": 72.578, "note": ...}.

    Pole is position 1 of the qualifying result; its lap is the one whose time equals the official Q3 (or last) time, so a
    faster lap that was deleted is skipped. If no lap matches, the driver's fastest lap is used and the note says so."""
    d = openf1_paths(cache, year, key)
    try:
        res = json.load(open(os.path.join(d, "session_result.json")))
        laps = json.load(open(os.path.join(d, "laps.json")))
    except (OSError, ValueError):
        return None
    first = [r for r in res if r.get("position") == position]
    if not first:
        return None
    r = first[0]
    times = [t for t in (r.get("duration") or []) if t] if isinstance(r.get("duration"), list) else [r.get("duration")]
    if not times:
        return None
    official = times[-1]
    mine = [l for l in laps if l["driver_number"] == r["driver_number"] and l.get("lap_duration") and l.get("date_start")]
    match = [l for l in mine if abs(l["lap_duration"] - official) < 0.0015]
    note = ""
    if match:
        lap = match[0]
        faster = [l for l in mine if l["lap_duration"] < official - 0.0015]
        if faster:
            note = f"faster lap {min(l['lap_duration'] for l in faster):.3f} not counted"
    else:
        lap = min(mine, key=lambda l: l["lap_duration"]) if mine else None
        note = "no lap matches the official pole time"
    if not lap:
        return None
    code = str(r["driver_number"])
    try:
        for dr in json.load(open(os.path.join(d, "drivers.json"))):
            if dr.get("driver_number") == r["driver_number"] and dr.get("name_acronym"):
                code = dr["name_acronym"]
    except (OSError, ValueError):
        pass
    return {"lap": lap, "code": code, "time": official, "note": note, "position": position}

def openf1_paths(cache, year, key):
    return os.path.join(cache, "openf1", f"{year}-{key}")

def fetch(args):
    cache, fia = args.cache, load_fia(args.fia)
    print("bacinger/f1-circuits", file=sys.stderr)
    for f in ("f1-circuits.geojson", "f1-locations.geojson"):
        get(f"https://raw.githubusercontent.com/bacinger/f1-circuits/master/{f}", os.path.join(cache, "bacinger", f))
    for cid, (tid, key, year) in CIRCUITS.items():
        if args.only and cid not in args.only.split(","):
            continue
        print(cid, file=sys.stderr)
        get(f"https://api.multiviewer.app/api/v1/circuits/{key}/{fia.get('season', 2026)}",
            os.path.join(cache, "multiviewer", f"{key}.json"))
        ev = fia["events"].get(cid)
        if ev:
            get(ev["map"], os.path.join(cache, "fia", os.path.basename(urllib.parse.urlparse(ev["map"]).path)))
        if not year:
            continue
        d = openf1_paths(cache, year, key)
        sp = openf1("sessions", {"circuit_key": key, "year": year, "session_name": "Qualifying"}, os.path.join(d, "sessions.json"))
        sessions = [s for s in json.load(open(sp)) if not s.get("is_cancelled")] if sp else []
        if not sessions:
            print("  no qualifying session", file=sys.stderr); continue
        sk = sessions[-1]["session_key"]
        lp = openf1("laps", {"session_key": sk}, os.path.join(d, "laps.json"))
        openf1("session_result", {"session_key": sk}, os.path.join(d, "session_result.json"))
        openf1("drivers", {"session_key": sk}, os.path.join(d, "drivers.json"))
        wanted = pick_laps(json.load(open(lp)))
        for position in (1, 2, 3):   # pole, plus fallbacks in case its telemetry has a hole
            pole = pole_lap(cache, year, key, position)
            if pole and all(l["lap_number"] != pole["lap"]["lap_number"] or l["driver_number"] != pole["lap"]["driver_number"] for l in wanted):
                wanted.append(pole["lap"])
        for lap in wanted:
            t0 = ts(lap["date_start"]); t1 = t0 + lap["lap_duration"]
            win = {"session_key": sk, "driver_number": lap["driver_number"],
                   "date>=": iso(t0 - 3), "date<=": iso(t1 + 3)}
            tag = f"{lap['driver_number']}_{lap['lap_number']}"
            openf1("location", win, os.path.join(d, f"location_{tag}.json"))
            openf1("car_data", win, os.path.join(d, f"car_{tag}.json"))
    # Jolpica: race winners (laps run) and each circuit's first championship race
    years = sorted({y for _, _, y in CIRCUITS.values() if y} | set(FACTS_FALLBACK_YEARS.values()))
    for y in years:
        get(f"https://api.jolpi.ca/ergast/f1/{y}/results/1/?format=json&limit=100", os.path.join(cache, "jolpica", f"winners_{y}.json"))
    for cid in CIRCUITS:
        if args.only and cid not in args.only.split(","):
            continue
        get(f"https://api.jolpi.ca/ergast/f1/circuits/{cid}/races/?format=json&limit=1", os.path.join(cache, "jolpica", f"first_{cid}.json"))


# ---------------------------------------------------------------- geometry

class Ring:
    """A closed polyline with arc-length helpers. Points (N, 2) without the repeated first point."""
    def __init__(self, pts):
        self.p = np.asarray(pts, float)
        self.a = self.p
        self.b = np.roll(self.p, -1, axis=0)
        self.ab = self.b - self.a
        self.seg = np.hypot(*self.ab.T)
        self.cum = np.r_[0, np.cumsum(self.seg)]
        self.L = self.cum[-1]

    def project(self, q):
        """Nearest point on the ring for each q: (arc length, distance, nearest point)."""
        q = np.atleast_2d(np.asarray(q, float))
        out_s, out_d, out_p = [], [], []
        for chunk in np.array_split(q, max(1, len(q) // 400)):
            ap = chunk[:, None, :] - self.a[None]
            t = np.clip((ap * self.ab[None]).sum(2) / np.maximum((self.ab ** 2).sum(1), 1e-12)[None], 0, 1)
            near = self.a[None] + t[..., None] * self.ab[None]
            d = np.hypot(*(near - chunk[:, None, :]).transpose(2, 0, 1))
            i = d.argmin(1); r = np.arange(len(chunk))
            out_s.append(self.cum[i] + t[r, i] * self.seg[i]); out_d.append(d[r, i]); out_p.append(near[r, i])
        return np.concatenate(out_s), np.concatenate(out_d), np.concatenate(out_p)

    def follow(self, q, back=60.0, ahead=400.0):
        """Arc lengths for a time-ordered trace: each point is matched to the nearest point of the ring within
        [previous - back, previous + ahead], so crossovers (Suzuka) and parallel stretches can't make it jump."""
        q = np.atleast_2d(np.asarray(q, float))
        first, _, _ = self.project(q[:1])
        prev, out = first[0], []
        ap_all = q[:, None, :] - self.a[None]
        t_all = np.clip((ap_all * self.ab[None]).sum(2) / np.maximum((self.ab ** 2).sum(1), 1e-12)[None], 0, 1)
        near = self.a[None] + t_all[..., None] * self.ab[None]
        d_all = np.hypot(*(near - q[:, None, :]).transpose(2, 0, 1))
        s_all = self.cum[None, :-1] + t_all * self.seg[None]
        for k in range(len(q)):
            rel = np.mod(s_all[k] - prev + back, self.L)
            ok = rel <= back + ahead
            d = np.where(ok, d_all[k], np.inf)
            i = int(np.argmin(d))
            if not np.isfinite(d[i]) or d[i] > 60:
                i = int(np.argmin(d_all[k]))
            prev = s_all[k, i]
            out.append(prev)
        return np.array(out)

    def at(self, s):
        s = np.mod(np.atleast_1d(np.asarray(s, float)), self.L)
        i = np.clip(np.searchsorted(self.cum, s, side="right") - 1, 0, len(self.seg) - 1)
        t = (s - self.cum[i]) / np.maximum(self.seg[i], 1e-12)
        return self.a[i] + t[:, None] * self.ab[i]

    def resample(self, step):
        return self.at(np.arange(0, self.L, step))

def procrustes(src, dst, scale=False):
    ms, md = src.mean(0), dst.mean(0); S, D = src - ms, dst - md
    U, sig, Vt = np.linalg.svd(D.T @ S)
    E = np.diag([1, np.sign(np.linalg.det(U @ Vt))])
    R = U @ E @ Vt
    c = (np.trace(np.diag(sig) @ E) / (S ** 2).sum()) if scale else 1.0
    return c, R, md - c * R @ ms

def icp(src, ring, iters=40, scale=False, rot0=(0.0,), c0=1.0):
    """Fit src (K, 2) onto the ring: returns (c, R, t, rms, median distance). Tries each start rotation in rot0 (deg)."""
    best = None
    for deg in rot0:
        a = math.radians(deg)
        R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]); c = c0
        t = ring.p.mean(0) - c * R @ src.mean(0)
        for _ in range(iters):
            q = (c * (R @ src.T)).T + t
            _, _, near = ring.project(q)
            c, R, t = procrustes(src, near, scale)
            if not scale:
                c = c0; t = (near - (c * (R @ src.T)).T).mean(0)
        _, d, _ = ring.project((c * (R @ src.T)).T + t)
        res = (c, R, t, float(np.sqrt((d ** 2).mean())), float(np.median(d)))
        if best is None or res[4] < best[4]:
            best = res
    return best

def f1_to_m(xy):
    """F1 live-timing x/y (decimetres, y north) -> metres with y down."""
    xy = np.atleast_2d(np.asarray(xy, float))
    return np.c_[xy[:, 0] * 0.1, -xy[:, 1] * 0.1]

def screen_deg(v):
    return int(round(math.degrees(math.atan2(v[1], v[0])))) % 360


# ---------------------------------------------------------------- sources

def load_fia(paths):
    """One or more FIA files, oldest season first; a later file's entry for a circuit replaces an earlier one."""
    data = {"events": {}, "season": 2026}
    for path in paths or []:
        part = yaml.safe_load(open(path)) or {}
        season = part.get("season", 2026)
        data["season"] = max(data["season"], season)
        for cid, ev in (part.get("events") or {}).items():
            data["events"][cid] = dict(ev, _season=season)
    return data

def load_mv(cache, key):
    p = os.path.join(cache, "multiviewer", f"{key}.json")
    return json.load(open(p)) if os.path.exists(p) else None

def load_laps(cache, year, key):
    """OpenF1 laps in the cache: list of dicts with times, positions (F1 x/y), brake and DRS samples."""
    if not year:
        return []
    d = openf1_paths(cache, year, key)
    if not os.path.exists(os.path.join(d, "laps.json")):
        return []
    out = []
    for lap in pick_laps(json.load(open(os.path.join(d, "laps.json")))):
        tag = f"{lap['driver_number']}_{lap['lap_number']}"
        lp, cp = os.path.join(d, f"location_{tag}.json"), os.path.join(d, f"car_{tag}.json")
        if not (os.path.exists(lp) and os.path.exists(cp)):
            continue
        loc, car = json.load(open(lp)), json.load(open(cp))
        if len(loc) < 50:
            continue
        out.append({
            "lap": lap, "t0": ts(lap["date_start"]), "dur": lap["lap_duration"],
            "s1": lap["duration_sector_1"], "s2": lap["duration_sector_2"],
            "lt": np.array([ts(p["date"]) for p in loc]), "xy": np.array([[p["x"], p["y"]] for p in loc], float),
            "ct": np.array([ts(c["date"]) for c in car]),
            "brake": np.array([c.get("brake") or 0 for c in car], float),
            "drs": np.array([c.get("drs") if c.get("drs") is not None else -1 for c in car], float),
        })
    return out

def clean_car_data(car, t0, dur):
    """Drop OpenF1 car_data samples that are invalid (throttle or brake 104) or frozen (the same speed, rpm, gear and
    throttle as the sample before, 3 or more times in a row). Returns (samples, longest gap in s within the lap)."""
    keep, run = [], 0
    for i, c in enumerate(car):
        bad = (c.get("throttle") or 0) > 100 or (c.get("brake") or 0) not in (0, 100)
        same = i > 0 and all(c.get(k) == car[i - 1].get(k) for k in ("speed", "rpm", "n_gear", "throttle"))
        run = run + 1 if same else 0
        if not bad and run < 3:
            keep.append(c)
    t = [ts(c["date"]) for c in keep]
    inside = [x for x in t if t0 - 1 <= x <= t0 + dur + 1]
    edges = [t0] + inside + [t0 + dur]
    hole = max(b - a for a, b in zip(edges, edges[1:])) if inside else dur
    return keep, hole

def pos_at(lap, t):
    return np.c_[np.interp(t, lap["lt"], lap["xy"][:, 0]), np.interp(t, lap["lt"], lap["xy"][:, 1])]

def pdf_corner_labels(path, size, manual=None):
    """Corner numbers on the FIA map page: {label: (x, y) in PDF points, y up}."""
    import logging
    from pypdf import PdfReader
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    for page in PdfReader(path).pages:
        found = {}
        def visit(text, cm, tm, fd, fs):
            t = text.strip()
            sc = (tm[0] * cm[0] + tm[1] * cm[2]) if (tm[0] or tm[1]) else 1
            if re.fullmatch(r"\d{1,2}[A-Z]?", t) and abs(fs * abs(sc) - size) < 0.03:
                x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]; y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
                found.setdefault(t, (x, y))
        if "CENTRELINE" in page.extract_text(visitor_text=visit):
            found.update({str(k): tuple(v) for k, v in (manual or {}).items()})
            return found
    return {}

def map_page_index(path):
    import logging
    from pypdf import PdfReader
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    for i, page in enumerate(PdfReader(path).pages):
        if "CENTRELINE" in (page.extract_text() or ""):
            return i
    return 1

def label_key(label):
    m = re.fullmatch(r"(\d+)([A-Z]?)", label)
    return (int(m.group(1)), m.group(2)) if m else (999, label)


# ---------------------------------------------------------------- one circuit

class Circuit:
    def __init__(self, cid, tid, key, year, geo, mv, laps, fia_ev, fia_season, cache):
        self.cid, self.tid, self.key, self.year, self.geo = cid, tid, key, year, geo
        self.mv, self.laps, self.ev, self.season, self.cache = mv, laps, fia_ev, fia_season, cache
        self.flags, self.qa = [], {}
        self.names, self.facts = None, None
        self.unit = geo["s"] * M                               # box units -> metres
        self.ring = Ring(np.asarray(geo["full"]) * self.unit)  # bacinger outline, metres, y down

    def flag(self, msg):
        self.flags.append(msg)

    # -- fits --------------------------------------------------------------
    def fit_f1(self, xy_f1, what):
        src = f1_to_m(xy_f1)
        c, R, t, rms, med = icp(src, self.ring, rot0=(0.0, -4.0, 4.0))
        self.qa[f"fit_{what}"] = (rms, math.degrees(math.atan2(R[1, 0], R[0, 0])))
        if rms > 10:
            self.flag(f"{what} trace fits the bacinger outline badly (rms {rms:.0f} m)")
        return lambda p: (R @ f1_to_m(p).T).T + t, R

    def run(self):
        L = self.ring.L
        self.to_mv = self.to_of = None
        if self.mv:
            self.to_mv, self.R_mv = self.fit_f1(np.c_[self.mv["x"], self.mv["y"]], "MultiViewer")
        if self.laps:
            inside = np.vstack([lap["xy"][(lap["lt"] >= lap["t0"]) & (lap["lt"] <= lap["t0"] + lap["dur"])] for lap in self.laps])
            self.to_of, self.R_of = self.fit_f1(inside, "OpenF1")

        # control line and direction of travel
        if self.laps:
            starts = np.vstack([pos_at(lap, lap["t0"]) for lap in self.laps])
            arcs, _, _ = self.ring.project(self.to_of(starts))
            self.a0 = circ_median(arcs, L)
            lap = self.laps[0]
            trace = self.to_of(lap["xy"][(lap["lt"] >= lap["t0"]) & (lap["lt"] <= lap["t0"] + lap["dur"])])
            line_src = f"OpenF1 {self.year} qualifying"
            if self.mv:
                mv0, _, _ = self.ring.project(self.to_mv(np.c_[self.mv["x"][0], self.mv["y"][0]]))
                self.qa["line_mv_minus_openf1_m"] = round(wrap(mv0[0] - self.a0, L))
        elif self.mv:
            a, _, _ = self.ring.project(self.to_mv(np.c_[self.mv["x"][0], self.mv["y"][0]]))
            self.a0 = a[0]
            trace = self.to_mv(np.c_[self.mv["x"], self.mv["y"]])
            line_src = f"MultiViewer v1 ({self.mv.get('year')} lap)"
        else:
            return False
        ta, _, _ = self.ring.project(trace)
        steps = np.array([wrap(d, L) for d in np.diff(ta)])
        self.dir = 1 if steps.sum() > 0 else -1
        self.line_src = line_src

        self.rel = lambda arc: np.mod((np.asarray(arc, float) - self.a0) * self.dir, L)
        self.build_polyline()
        self.corners = self.find_corners()
        self.cpos = {c[0]: c[1] for c in self.corners}
        self.brakes = self.brake_onsets()
        return True

    # -- outline reordering and lap fractions --------------------------------
    def build_polyline(self):
        g = self.geo
        n = np.asarray(g["n"]) * self.unit
        simple = Ring(n)
        c = self.ring.at(self.a0)[0]
        s, d, near = simple.project(c[None])
        s = s[0]; i = int(np.searchsorted(simple.cum, s, side="right") - 1) % len(n)
        t = (s - simple.cum[i]) / max(simple.seg[i], 1e-12)
        pts = list(n)
        if t * simple.seg[i] < 1.0:                    # control line on vertex i
            order = pts[i:] + pts[:i]
        elif (1 - t) * simple.seg[i] < 1.0:            # on vertex i + 1
            order = pts[i + 1:] + pts[:i + 1]
        else:
            order = [near[0]] + pts[i + 1:] + pts[:i + 1]
        if self.dir < 0:
            order = [order[0]] + order[1:][::-1]
        box = [(p[0] / self.unit, p[1] / self.unit) for p in order]
        # drop vertices that round to the same 3-digit point as the one before (or as vertex 0, at the end)
        cells = [(round(x / g["w"] * 999), round(y / g["h"] * 999)) for x, y in box]
        keep = [0] + [k for k in range(1, len(box)) if cells[k] != cells[k - 1] and not (k == len(box) - 1 and cells[k] == cells[0])]
        box = [box[k] for k in keep]
        self.code = build_tracks.encode(box, g["w"], g["h"])
        # the published (quantised) polyline, back in metres, and the map from full-outline arc to its arc
        q = np.array([[int(self.code[k:k + 3]), int(self.code[k + 3:k + 6])] for k in range(0, len(self.code), 6)], float)
        self.poly = Ring(np.c_[q[:, 0] / 999 * g["w"], q[:, 1] / 999 * g["h"]] * self.unit)
        va, _, _ = self.ring.project(self.poly.p)
        vr = self.rel(va); vr[0] = 0.0
        jumps = np.diff(vr)
        if (jumps < -50).any() and not ((jumps < -50).sum() == 1 and jumps[-1] < -50 and vr[-1] > self.ring.L - 50):
            self.flag("outline vertices project out of order onto the full outline")
        vr = np.maximum.accumulate(vr)
        self.map_full = np.r_[vr, self.ring.L]
        self.map_poly = np.r_[self.poly.cum[:-1], self.poly.L]

    def frac(self, rel_arc):
        """Lap distance (metres along the bacinger outline from the control line) -> fraction of the published polyline."""
        r = np.mod(np.asarray(rel_arc, float), self.ring.L)
        return np.round(np.interp(r, self.map_full, self.map_poly) / self.poly.L, 4)

    # -- corners -----------------------------------------------------------
    def find_corners(self):
        """[(label, rel arc in metres, screen degrees, source)] in lap order."""
        out = []
        if self.mv:
            for c in self.mv.get("corners", []):
                label = f"{c['number']}{c.get('letter') or ''}"
                p = self.to_mv(np.c_[c["trackPosition"]["x"], c["trackPosition"]["y"]])
                a, _, _ = self.ring.project(p)
                th = math.radians(c.get("angle", 0.0))
                v = self.R_mv @ np.array([math.cos(th), -math.sin(th)])
                out.append((label, float(self.rel(a)[0]), screen_deg(v), "mv"))
            self.corner_src = f"MultiViewer v1 ({self.mv.get('year')} layout)"
        pdf = self.pdf_corners()
        if pdf:
            self.qa["pdf_corners"] = pdf
            if out:
                mvpos = {c[0]: c[1] for c in out}
                diffs = {lab: wrap(r - mvpos[lab], self.ring.L) for lab, r, _, _ in pdf if lab in mvpos}
                self.qa["pdf_vs_mv_m"] = diffs
                far = {k: round(v) for k, v in diffs.items() if abs(v) > 150}
                missing = sorted(set(mvpos) - {p[0] for p in pdf}, key=label_key)
                self.qa["pdf_far"] = far
                if len(diffs) >= 10 and statistics.median(abs(v) for v in diffs.values()) > 80:
                    self.flag("MultiViewer corners sit %.0f m (median) from the FIA map's corner labels: check the numbering"
                              % statistics.median(abs(v) for v in diffs.values()))
                self.qa["pdf_missing"] = missing
            else:
                out = pdf
                self.corner_src = "FIA map corner labels fitted to the outline"
        out.sort(key=lambda c: c[1])
        seq = [label_key(c[0]) for c in out]
        if seq != sorted(seq):
            self.flag("corner numbers are not in lap order: " + " ".join(c[0] for c in out))
        return out

    def pdf_corners(self):
        ev = self.ev
        if not ev or not ev.get("corner_label_size"):
            return []
        path = os.path.join(self.cache, "fia", os.path.basename(urllib.parse.urlparse(ev["map"]).path))
        if not os.path.exists(path):
            return []
        labels = pdf_corner_labels(path, float(ev["corner_label_size"]), ev.get("corner_labels_manual"))
        if self.mv:   # merged text runs show up as e.g. "42" (T4 and T2): keep the numbers MultiViewer knows
            known = {f"{c['number']}{c.get('letter') or ''}" for c in self.mv.get("corners", [])}
            self.qa["pdf_unknown"] = sorted(set(labels) - known, key=label_key)
            labels = {k: v for k, v in labels.items() if k in known}
        if len(labels) < 5:
            return []
        names = sorted(labels, key=label_key)
        src = np.array([[labels[k][0], -labels[k][1]] for k in names], float)   # PDF y up -> y down
        rspread = math.sqrt(((self.ring.p - self.ring.p.mean(0)) ** 2).sum(1).mean() / ((src - src.mean(0)) ** 2).sum(1).mean())
        best = None
        for deg in range(0, 360, 15):
            c, R, t, rms, med = icp(src, self.ring, iters=30, scale=True, rot0=(deg,), c0=rspread)
            q = (c * (R @ src.T)).T + t
            a, d, _ = self.ring.project(q)
            r = self.rel(a)
            inv = sum(1 for k in range(1, len(r)) if r[k] < r[k - 1])
            score = inv * 50 + med
            if best is None or score < best[0]:
                best = (score, q, r, d, inv)
        _, q, r, d, inv = best
        # Snap the labels to the track in number order: each corner after the previous one, every label as close to
        # its corner as that allows (labels sit beside their corner, sometimes nearer another part of the track).
        step = 4.0
        rel_s = np.arange(0, self.ring.L, step)
        pts = self.ring.at(np.mod(self.a0 + self.dir * rel_s, self.ring.L))
        cost = np.hypot(*(pts[None, :, :] - q[:, None, :]).transpose(2, 0, 1))      # (labels, positions)
        gap = int(12 / step)
        acc = cost[0].copy(); back = []
        for k in range(1, len(names)):
            pm = np.minimum.accumulate(acc); arg = np.zeros(len(acc), int); cur = 0
            for j in range(len(acc)):
                if acc[j] <= acc[cur]: cur = j
                arg[j] = cur
            shifted = np.full(len(acc), np.inf); shifted[gap:] = pm[:-gap]
            src_idx = np.zeros(len(acc), int); src_idx[gap:] = arg[:-gap]
            acc = cost[k] + shifted; back.append(src_idx)
        j = int(np.argmin(acc)); chosen = [j]
        for b in reversed(back):
            j = int(b[j]); chosen.append(j)
        chosen = chosen[::-1]
        out = []
        for k, lab in enumerate(names):
            r_k = rel_s[chosen[k]]
            p = pts[chosen[k]]
            out.append((lab, float(r_k), screen_deg(q[k] - p), "pdf"))
            d[k] = cost[k, chosen[k]]
        self.qa["pdf_fit"] = {"median_label_offset_m": float(np.median(d)), "out_of_order": inv}
        return out

    # -- braking points ------------------------------------------------------
    def brake_onsets(self):
        """Per lap: rel arcs where the brake goes on."""
        res = []
        if not self.laps:
            return res
        for lap in self.laps:
            on = lap["brake"] > 0
            idx = np.where(on[1:] & ~on[:-1])[0] + 1
            idx = [i for i in idx if lap["t0"] <= lap["ct"][i] <= lap["t0"] + lap["dur"]]
            if not idx:
                continue
            p = self.to_of(pos_at(lap, lap["ct"][idx]))
            a, _, _ = self.ring.project(p)
            res.append(np.sort(self.rel(a)))
        return res

    def braking_after(self, start):
        L = self.ring.L
        dists = []
        for onsets in self.brakes:
            d = np.mod(onsets - start, L)
            d = d[d > 30]
            if len(d):
                dists.append(d.min())
        if dists and statistics.median(dists) < 2500:
            return start + statistics.median(dists), False
        nxt = [np.mod(c[1] - start, L) for c in self.corners if np.mod(c[1] - start, L) > 150]
        return start + (min(nxt) - 100 if nxt else 300), True

    # -- zones as drawn on the FIA map -----------------------------------------
    def drawn_runs(self):
        """Stretches of the lap covered by the map's red (normal-grip) straight-mode lines: [(start, end)] in rel metres.

        The map page is rendered, registered onto the outline (corner labels first, then the grey track pixels), and the
        red pixels lying on the track are collected along the lap. None if the map can't be read (no pypdfium2, no
        labels)."""
        if hasattr(self, "_runs"):
            return self._runs
        self._runs = None
        ev = self.ev
        try:
            import pypdfium2 as pdfium
        except ImportError:
            self.flag("pypdfium2 missing: zone ends from braking points only")
            return None
        path = os.path.join(self.cache, "fia", os.path.basename(urllib.parse.urlparse(ev["map"]).path))
        labels = pdf_corner_labels(path, float(ev.get("corner_label_size") or 0), ev.get("corner_labels_manual"))
        cpos = {lab: r for lab, r, _, _ in self.corners}
        names = [k for k in labels if k in cpos]
        if len(names) < 5:
            return None
        src = np.array([[labels[k][0], -labels[k][1]] for k in names])
        dst = self.ring.at(self.a0 + self.dir * np.array([cpos[k] for k in names]))
        c, R, t = procrustes(src, dst, scale=True)
        scale_px = 3.0
        doc = pdfium.PdfDocument(path)
        page_index = map_page_index(path)
        page = doc[page_index]
        h_pt = page.get_size()[1]
        img = np.asarray(page.render(scale=scale_px).to_pil().convert("RGB")).astype(int)
        r, g, b = img[..., 0], img[..., 1], img[..., 2]
        to_pdf = lambda ys, xs: np.c_[xs / scale_px, -(h_pt - ys / scale_px)]
        grey = (abs(r - g) < 8) & (abs(g - b) < 10) & (r > 120) & (r < 225)
        gy, gx = np.nonzero(grey)
        if len(gx) < 500:
            return None
        pick = np.random.default_rng(0).choice(len(gx), min(len(gx), 6000), replace=False)
        gp = to_pdf(gy[pick], gx[pick])
        for it in range(25):
            _, dd, near = self.ring.project((c * (R @ gp.T)).T + t)
            keep = dd < (60 if it < 5 else 25)
            if keep.sum() < 200:
                return None
            c, R, t = procrustes(gp[keep], near[keep], scale=True)
        _, dd, _ = self.ring.project((c * (R @ gp.T)).T + t)
        self.qa["map_registration_m"] = float(np.median(dd[dd < 25]))
        ry, rx = np.nonzero((r > 200) & (g < 70) & (b < 70))
        arcs, dd, _ = self.ring.project((c * (R @ to_pdf(ry, rx).T)).T + t)
        rel = self.rel(arcs[dd < 18])
        L, step = self.ring.L, 5.0
        bins = np.zeros(int(L // step) + 1, bool)
        bins[(rel // step).astype(int)] = True
        runs, k, n = [], 0, len(bins)
        while k < n:                                     # runs of red, bridging gaps up to 15 m
            if bins[k]:
                j = k
                while j + 1 < n and bins[j + 1:j + 4].any():
                    j += 1
                runs.append([k * step, (j + 1) * step]); k = j + 1
            else:
                k += 1
        if len(runs) > 1 and runs[0][0] == 0 and runs[-1][1] >= L - 3 * step:
            runs = [[runs[-1][0], runs[0][1] + L]] + runs[1:-1]
        self._runs = runs
        return runs

    def drawn_end(self, start, others):
        """End of the drawn zone that starts near `start` (rel m), or None. `others` = the other zones' starts."""
        runs = self.drawn_runs()
        if not runs:
            return None, None
        L = self.ring.L
        cands = [(abs(wrap(a - start, L)), i) for i, (a, b) in enumerate(runs) if -80 <= wrap(a - start, L) <= 120]
        if not cands:
            return None, None
        i = min(cands)[1]
        a, b = runs[i]
        # bridge breaks in the drawn line (labels drawn over it) up to 80 m, without running into another zone
        while True:
            nxt = [(np.mod(r[0] - b, L), r) for r in runs if 0 < np.mod(r[0] - b, L) < 80]
            if not nxt:
                break
            gap, r = min(nxt, key=lambda x: x[0])
            if any(abs(wrap(r[0] - o, L)) < 80 for o in others):
                break
            b = b + gap + (r[1] - r[0])
        if b - a < 80:
            return None, None
        return a % L, b % L

    # -- positions written on the FIA map ------------------------------------
    def resolve(self, text, scale):
        """'50m after T14', 'Entry T13', '45m before T15 Exit', 'Mid-T15', ... -> rel arc (metres)."""
        t = str(text).split(" / ")[0].strip()
        m = re.fullmatch(r"(?:(\d+)\s*m\s+(after|before)\s+)?(?:(entry|exit|apex|mid)(?:\s+of)?[\s-]*)?"
                         r"T(\d+[A-Z]?)(?:[\s-]*(entry|exit))?", t, re.I)
        if not m:
            raise ValueError(f"{self.cid}: can't read position '{text}'")
        dist, way, q1, corner, q2 = m.groups()
        if corner not in self.cpos:
            raise ValueError(f"{self.cid}: '{text}' names T{corner}, which the corner data lacks")
        pos = self.cpos[corner] + QUALIFIER[(q1 or q2 or "apex").lower()]
        if dist:
            pos += (1 if way.lower() == "after" else -1) * float(dist) * scale
        return pos % self.ring.L

    # -- the "d" entry -------------------------------------------------------
    def details(self):
        L = self.ring.L
        ev, d, src = self.ev, {}, []
        scale = L / (ev["length_km"] * 1000) if ev else 1.0
        d["len"] = int(round(ev["length_km"] * 1000)) if ev else int(round(L))
        # sectors
        of_s = self.openf1_sectors()
        sector_src = None
        if ev:
            sk = ev["sectors_km"]
            by_len = [sk[0] / ev["length_km"] * L, (sk[0] + sk[1]) / ev["length_km"] * L]
            by_mark = [self.resolve(m, scale) for m in ev["sector_markers"]] if ev.get("sector_markers") else None
            chosen, why = list(by_len), []
            if of_s is not None:
                self.qa["sectors_fia_minus_openf1_m"] = [round(wrap(a - b, L)) for a, b in zip(by_len, of_s)]
            if by_mark:
                self.qa["sectors_markers_minus_openf1_m"] = [round(wrap(a - b, L)) for a, b in zip(by_mark, of_s)] if of_s else None
                self.qa["sectors_fia_minus_markers_m"] = [round(wrap(a - b, L)) for a, b in zip(by_len, by_mark)]
            for k in range(2):
                if ev.get("sectors_from") == "openf1" and of_s is not None:
                    chosen[k] = of_s[k]; why.append(f"S{k + 1}")
                elif by_mark and of_s is not None:
                    d_lo, d_lm, d_mo = (abs(wrap(by_len[k] - of_s[k], L)), abs(wrap(by_len[k] - by_mark[k], L)),
                                        abs(wrap(by_mark[k] - of_s[k], L)))
                    if d_lo > 100 and d_lm > 100 and d_mo < 60:
                        chosen[k] = of_s[k]; why.append(f"S{k + 1}")
                        self.flag(f"FIA sector lengths put S{k + 1} {wrap(by_len[k] - of_s[k], L):+.0f} m from both the map's "
                                  f"S{k + 1} marker and OpenF1 timing: used OpenF1")
                    elif d_lo > 60:
                        self.flag(f"S{k + 1}: FIA sector lengths and OpenF1 timing differ by {wrap(by_len[k] - of_s[k], L):+.0f} m "
                                  f"(map marker {wrap(by_mark[k] - of_s[k], L):+.0f} m from OpenF1)")
            d["s"] = [float(self.frac(x)) for x in chosen]
            sector_src = f"OpenF1 {self.year} timing for {', '.join(why)}" if why else None
        elif of_s is not None:
            d["s"] = [float(self.frac(x)) for x in of_s]
        # corners
        if self.corners:
            d["c"] = [[lab, float(self.frac(r)), deg] for lab, r, deg, _ in self.corners]
        # zones
        if ev and "straight_mode" in ev:
            zones, fallback, drawn_notes = [], [], []
            rows = [row for row in ev["straight_mode"] if str(row[1]).lower() != "n/a"]
            starts = [self.resolve(row[1], scale) for row in rows]
            for row, a in zip(rows, starts):
                zone = row[0]
                others = [o for o in starts if o != a]
                da, db = self.drawn_end(a, others)
                brk, fb = self.braking_after(a)
                if db is not None:
                    b = db
                    drawn_notes.append(f"{zone}: drawn start {wrap(da - a, L):+.0f} m from text, end {wrap(db - brk, L):+.0f} m from braking")
                else:
                    b = brk
                    fallback.append(zone + (" (no braking data either)" if fb else ""))
                if not (80 < np.mod(b - a, L) < 2200):
                    self.flag(f"zone {zone} is {np.mod(b - a, L):.0f} m long")
                zones.append([float(self.frac(a)), float(self.frac(b))])
            self.qa["zones_drawn"] = drawn_notes
            if fallback:
                self.flag("zone end from the braking point, not the map drawing: " + ", ".join(fallback))
            d["z"] = {"k": "sm", "y": int(self.season), "r": zones}
            if ev.get("overtake"):
                d["o"] = [float(self.frac(self.resolve(ev["overtake"]["detection"], scale))),
                          float(self.frac(self.resolve(ev["overtake"]["activation"], scale)))]
            src.append(f"FIA {self.season} circuit map v{str(ev.get('version', '?')).split(',')[0]} (sectors, zones, overtake)")
            if sector_src:
                src.append(sector_src)
        else:
            drs = self.drs_zones()
            if drs:
                d["z"] = {"k": "drs", "y": int(self.year), "r": [[float(self.frac(a)), float(self.frac(b))] for a, b in drs]}
            if "s" in d:
                src.append(f"OpenF1 {self.year} qualifying (sectors{', DRS' if drs else ''})")
        if self.corners:
            src.append(f"corners {self.corner_src}")
            names = (self.names or {})
            if names:
                known = {row[0] for row in d["c"]}
                for label in names:
                    if str(label) not in known:
                        self.flag(f"corner_names.yaml names T{label}, which isn't a corner here")
                for row in d["c"]:
                    if row[0] in names:
                        row.append(str(names[row[0]]))
                src.append("corner names corner_names.yaml")
        src.append(f"line {self.line_src}")
        lap, pole = self.pole_trace()
        if lap:
            d["lap"] = lap
            mins = self.speed_minima_check(self.qa.pop("pole_speed"))
            self.qa["speed_minima_to_corner_m"] = mins
            what = "pole" if pole["position"] == 1 else f"P{pole['position']} qualifying lap"
            src.append(f"lap: {pole['code']}'s {self.year} {what}, OpenF1 lap {pole['lap']['lap_number']}" + (f" ({pole['note']})" if pole["note"] else ""))
        if self.facts:
            d["f"] = self.facts
        d["src"] = "; ".join(src)
        return d

    # -- the pole lap ----------------------------------------------------------
    def pole_trace(self, n=LAP_SAMPLES):
        """The pole lap resampled at n even lap fractions of the published outline, from the control line.

        Positions are projected onto the outline to get the time at which the car passed each fraction; speed,
        gear, throttle and brake are read from car_data at those times, height from the location z channel."""
        if not self.year or not self.to_of:
            return None, None
        d = openf1_paths(self.cache, self.year, self.key)
        rejected = []
        for position in (1, 2, 3):
            pole = pole_lap(self.cache, self.year, self.key, position)
            if not pole:
                break
            lap = pole["lap"]
            tag = f"{lap['driver_number']}_{lap['lap_number']}"
            try:
                loc = json.load(open(os.path.join(d, f"location_{tag}.json")))
                car = json.load(open(os.path.join(d, f"car_{tag}.json")))
            except OSError:
                self.flag(f"P{position} lap not in the cache: run fetch")
                continue
            car, hole = clean_car_data(car, ts(lap["date_start"]), lap["lap_duration"])
            if hole <= 3.0:
                break
            rejected.append(f"P{position} {pole['code']}'s lap has a {hole:.0f} s hole in its telemetry")
        else:
            pole = None
        if not pole:
            self.flag("no qualifying lap with complete telemetry")
            return None, None
        if rejected:
            pole = dict(pole, note="; ".join(rejected + ([pole["note"]] if pole["note"] else [])))
            self.flag("lap: " + pole["note"] + f"; used P{pole['position']} {pole['code']}")
        L = self.ring.L
        lt = np.array([ts(q["date"]) for q in loc]); xy = np.array([[q["x"], q["y"]] for q in loc], float)
        z = np.array([q.get("z") or 0 for q in loc], float)
        t0, dur = ts(lap["date_start"]), lap["lap_duration"]
        rel = self.rel(self.ring.follow(self.to_of(xy)))
        # lap distance along the outline as a function of time: unwrap, and put the lap start near 0
        dist = rel.copy()
        for k in range(1, len(dist)):
            step = dist[k] - dist[k - 1]
            if step < -L / 2: dist[k:] += L
            elif step > L / 2: dist[k:] -= L
        dist -= L * round(float(np.interp(t0, lt, dist)) / L)
        dist = np.maximum.accumulate(dist)
        # the published fractions -> outline distances -> times
        fr = np.arange(n) / n
        targets = np.interp(fr * self.poly.L, self.map_poly, self.map_full)
        tf = np.interp(np.r_[targets, L], dist, lt)
        if not (dist[0] < 0 < L < dist[-1]):
            self.flag("pole lap trace doesn't cover the whole lap")
        times, t_end = tf[:-1], tf[-1]
        self.qa["pole_lap_time_from_trace"] = round(float(t_end - times[0]), 3)
        if abs((t_end - times[0]) - dur) > 0.5:
            self.flag(f"pole lap: line-to-line time from positions {t_end - times[0]:.2f} s vs official {dur:.3f} s")
        ct = np.array([ts(c["date"]) for c in car])
        speed = np.interp(times, ct, [c.get("speed") or 0 for c in car])
        thr = np.interp(times, ct, [min(c.get("throttle") or 0, 100) for c in car])
        idx = np.clip(np.searchsorted(ct, times) - 1, 0, len(ct) - 1)   # last sample at or before each time
        gear = np.array([car[i].get("n_gear") or 0 for i in idx])
        near = np.clip(np.abs(ct[None, :] - times[:, None]).argmin(1), 0, len(ct) - 1)
        brake = np.array([1 if (car[i].get("brake") or 0) > 0 else 0 for i in near])
        # height: smooth (about 80 m), relative to the lap's lowest point
        zz = np.interp(times, lt, z)
        k = max(1, int(round(80 / (L / n))))
        zs = np.array([np.mean(np.take(zz, range(i - k, i + k + 1), mode="wrap")) for i in range(n)])
        zs -= zs.min()
        self.qa["pole_max_height_m"] = round(float(zs.max()) / 10, 1)
        tt = np.round((times - times[0]) * 100).astype(int)
        if (np.diff(tt) < 0).any():
            self.flag("pole lap times not rising")
        out = {
            "y": int(self.year), "s": "Q", "d": pole["code"], "t": round(float(pole["time"]), 3),
            "v": "".join("%03d" % min(999, max(0, round(v))) for v in speed),
            "g": "".join("%d" % min(9, max(0, int(g))) for g in gear),
            "th": "".join("%d" % min(9, max(0, int(t // 10))) for t in thr),
            "br": "".join("%d" % b for b in brake),
            "z": "".join("%03d" % min(999, max(0, round(h))) for h in zs),
            "tt": "".join("%05d" % t for t in tt),
        }
        self.qa["pole_speed"] = speed
        return out, pole

    def speed_minima_check(self, speed):
        """Distance (m) from each clear speed minimum of the pole lap to the nearest corner."""
        n = len(speed); L = self.ring.L
        if not self.corners:
            return []
        cfr = np.array([float(self.frac(r)) for _, r, _, _ in self.corners])
        res = []
        for i in range(n):
            win = np.take(speed, range(i - 6, i + 7), mode="wrap")
            if speed[i] == win.min() and win.max() - speed[i] > 40:
                f = i / n
                dd = np.minimum(np.abs(cfr - f), 1 - np.abs(cfr - f)).min() * L
                res.append(round(float(dd)))
        return res

    def openf1_sectors(self):
        if not self.laps:
            return None
        L = self.ring.L
        s1, s2 = [], []
        for lap in self.laps:
            p = self.to_of(np.vstack([pos_at(lap, lap["t0"] + lap["s1"]), pos_at(lap, lap["t0"] + lap["s1"] + lap["s2"])]))
            a, _, _ = self.ring.project(p)
            r = self.rel(a); s1.append(r[0]); s2.append(r[1])
        return [circ_median(np.array(s1), L), circ_median(np.array(s2), L)]

    def drs_zones(self):
        """DRS open..close stretches from the OpenF1 DRS channel (10, 12, 14 = open), clustered across laps."""
        if not self.laps or not any((lap["drs"] >= 0).any() for lap in self.laps):
            return []
        L, segs = self.ring.L, []
        for lap in self.laps:
            inlap = (lap["ct"] >= lap["t0"]) & (lap["ct"] <= lap["t0"] + lap["dur"])
            t, op = lap["ct"][inlap], lap["drs"][inlap] >= 10
            if len(t) < 20:
                continue
            edges = np.diff(op.astype(int))
            starts, ends = list(np.where(edges == 1)[0] + 1), list(np.where(edges == -1)[0] + 1)
            # the lap is a loop: a stretch still open at the end of the lap is the one open at its start
            if op[0] and op[-1] and starts and ends:
                starts, ends = starts, ends[1:] + [ends[0]]
            elif op[0]:
                starts = [0] + starts
            elif op[-1]:
                ends = ends + [len(op) - 1]
            for a, b in zip(starts, ends):
                pa, pb = self.to_of(pos_at(lap, t[[a, b]]))
                ra, rb = self.rel(self.ring.project(np.vstack([pa, pb]))[0])
                segs.append((ra, np.mod(rb - ra, L)))
        segs.sort()
        clusters = []
        for ra, ln in segs:
            if clusters and abs(wrap(ra - clusters[-1][-1][0], L)) < 250:
                clusters[-1].append((ra, ln))
            else:
                clusters.append([(ra, ln)])
        if len(clusters) > 1 and abs(wrap(clusters[0][0][0] - clusters[-1][-1][0], L)) < 250:
            clusters[0] = clusters.pop() + clusters[0]
        need = max(1, len(self.laps) // 2)
        zones = [(circ_median(np.array([c[0] for c in cl]), L), statistics.median(c[1] for c in cl))
                 for cl in clusters if len(cl) >= need]
        return [(a, a + ln) for a, ln in sorted(zones)]


def wrap(x, L):
    return (x + L / 2) % L - L / 2

def circ_median(arcs, L):
    ang = np.asarray(arcs) / L * 2 * math.pi
    ref = math.atan2(np.sin(ang).mean(), np.cos(ang).mean()) / (2 * math.pi) * L
    return (ref + statistics.median(wrap(a - ref, L) for a in arcs)) % L


# ---------------------------------------------------------------- QA picture

def qa_picture(c, d, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    P = c.poly
    fia_img = None
    if c.ev:
        try:
            import pypdfium2 as pdfium
            pdf = os.path.join(c.cache, "fia", os.path.basename(urllib.parse.urlparse(c.ev["map"]).path))
            doc = pdfium.PdfDocument(pdf)
            fia_img = doc[1].render(scale=1.6).to_pil()
        except Exception:
            fia_img = None
    fig = plt.figure(figsize=(16 if fia_img is not None else 9, 9))
    ax = fig.add_axes([0.02, 0.06, 0.52 if fia_img is not None else 0.94, 0.86])
    pts = np.vstack([P.p, P.p[:1]])
    ax.plot(pts[:, 0], pts[:, 1], color="0.55", lw=5, solid_capstyle="round", zorder=1)
    ax.plot(pts[:, 0], pts[:, 1], color="0.85", lw=2, zorder=2)
    at = lambda f: P.at(np.asarray(f) * P.L)
    span = max(np.ptp(P.p[:, 0]), np.ptp(P.p[:, 1]))
    def tick(f, color, lw=2.5, size=0.03, label=None):
        s = f * P.L; a, b = P.at([s - 5, s + 5]); t = b - a; n = np.array([-t[1], t[0]]) / (np.hypot(*t) or 1)
        p = P.at(s)[0]; e = n * span * size
        ax.plot([p[0] - e[0], p[0] + e[0]], [p[1] - e[1], p[1] + e[1]], color=color, lw=lw, zorder=6)
        if label: ax.text(p[0] + e[0] * 1.6, p[1] + e[1] * 1.6, label, color=color, fontsize=9, ha="center", va="center", weight="bold", zorder=7)
    for k, (a, b) in enumerate(d.get("z", {}).get("r", [])):
        ff = np.linspace(a, b if b >= a else b + 1, 80) % 1
        q = at(ff)
        col = "#1e88e5" if d["z"]["k"] == "sm" else "#8e24aa"
        ax.plot(q[:, 0], q[:, 1], color=col, lw=4.5, zorder=4, solid_capstyle="butt")
        ax.text(*(q[len(q) // 2] + np.array([0, -span * 0.025])), f"{d['z']['k'].upper()}{k + 1}", color=col, fontsize=8, ha="center", zorder=8)
    tick(0.0, "black", lw=3.5, size=0.04, label="line")
    a, b = at([0.004, 0.03])
    ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-|>", color="black", lw=1.5), zorder=9)
    for k, f in enumerate(d.get("s", [])):
        tick(f, "#e53935", label=f"S{k + 1}")
    if c.laps and c.ev:
        of = c.openf1_sectors()
        for o in of:
            q = at(c.frac(o))[0]; ax.plot(*q, "x", color="#e53935", ms=7, zorder=7)
    for row in d.get("c", []):
        lab, f, deg = row[:3]
        q = at(f)[0]; r = math.radians(deg)
        ax.plot(*q, "o", color="#3949ab", ms=3, zorder=8)
        ax.text(q[0] + math.cos(r) * span * 0.035, q[1] + math.sin(r) * span * 0.035,
                lab + (f"\n{row[3]}" if len(row) > 3 else ""), color="#3949ab", fontsize=7 if len(row) > 3 else 8,
                ha="center", va="center", zorder=9)
    if "pdf_corners" in c.qa and c.mv:
        for lab, r, deg, _ in c.qa["pdf_corners"]:
            q = at(c.frac(r))[0]; ax.plot(*q, "o", mfc="none", mec="#ff9800", ms=6, zorder=7)
    for k, f in enumerate(d.get("o", [])):
        q = at(f)[0]
        ax.plot(*q, "v" if k == 0 else "D", color="#2e7d32", ms=8, zorder=9)
        ax.text(q[0] + span * 0.02, q[1] + span * 0.02, "OT D" if k == 0 else "OT A", color="#2e7d32", fontsize=8, weight="bold", zorder=9)
    for onsets in c.brakes:
        q = at(c.frac(onsets)); ax.plot(q[:, 0], q[:, 1], ".", color="0.35", ms=2, zorder=5)
    ax.set_aspect("equal"); ax.invert_yaxis(); ax.axis("off")
    lap = d.get("lap")
    if lap:   # the lap trace: speed and height against lap fraction, corners marked
        n = len(lap["g"])
        v = [int(lap["v"][3 * i:3 * i + 3]) for i in range(n)]
        z = [int(lap["z"][3 * i:3 * i + 3]) / 10 for i in range(n)]
        ax3 = fig.add_axes([0.37, 0.80, 0.17, 0.12])
        x = [i / n for i in range(n)]
        ax3.plot(x, v, color="#e53935", lw=1)
        ax3.set_ylabel("km/h", fontsize=6); ax3.tick_params(labelsize=6)
        for row in d.get("c", []):
            ax3.axvline(row[1], color="#3949ab", lw=0.4, alpha=0.5)
        ax4 = ax3.twinx(); ax4.plot(x, z, color="0.4", lw=0.8); ax4.tick_params(labelsize=6); ax4.set_ylabel("m", fontsize=6)
        ax3.set_title(f"{lap['d']} {lap['y']} {lap['t']:.3f} s: speed (red), height (grey)", fontsize=7)
    title = f"{c.cid} ({c.tid})  len {d['len']} m  vertices {len(P.p)}"
    fig.text(0.02, 0.965, title, fontsize=12, weight="bold")
    fig.text(0.02, 0.94, d["src"], fontsize=8)
    notes = list(c.flags)
    if "fit_MultiViewer" in c.qa: notes.append("MultiViewer fit rms %.1f m, rot %.1f deg" % c.qa["fit_MultiViewer"])
    if "fit_OpenF1" in c.qa: notes.append("OpenF1 fit rms %.1f m, rot %.1f deg" % c.qa["fit_OpenF1"])
    if "line_mv_minus_openf1_m" in c.qa: notes.append(f"control line: MultiViewer start - OpenF1 = {c.qa['line_mv_minus_openf1_m']} m")
    if "map_registration_m" in c.qa: notes.append("FIA map registered onto the outline: track pixels %.1f m (median) from it" % c.qa["map_registration_m"])
    for zn in c.qa.get("zones_drawn", []): notes.append("zone " + zn)
    if "sectors_fia_minus_openf1_m" in c.qa: notes.append(f"sectors FIA lengths - OpenF1 (x marks) = {c.qa['sectors_fia_minus_openf1_m']} m")
    if c.qa.get("sectors_fia_minus_markers_m"): notes.append(f"sectors FIA lengths - FIA S1/S2 markers = {c.qa['sectors_fia_minus_markers_m']} m")
    if "pdf_vs_mv_m" in c.qa:
        v = list(c.qa["pdf_vs_mv_m"].values())
        if v: notes.append(f"FIA-label corner fit vs MultiViewer (orange rings): median |diff| {np.median(np.abs(v)):.0f} m over {len(v)} corners")
    if c.qa.get("pdf_far"): notes.append("label-fit outliers (usually a mis-snapped label): " + ", ".join(f"T{k} {v:+d} m" for k, v in c.qa["pdf_far"].items()))
    if c.qa.get("pdf_unknown"): notes.append("FIA map labels not among MultiViewer's corners (merged text runs or new corners): " + " ".join(c.qa["pdf_unknown"]))
    if "pdf_fit" in c.qa and not c.mv: notes.append("corners from the FIA map labels: label %(median_label_offset_m).0f m (median) from its corner after snapping in number order" % c.qa["pdf_fit"])
    fig.text(0.02, 0.012, "\n".join(notes[-14:]), fontsize=7, va="bottom")
    if fia_img is not None:
        ax2 = fig.add_axes([0.55, 0.02, 0.44, 0.94]); ax2.imshow(fia_img); ax2.axis("off")
    fig.savefig(path, dpi=90)
    plt.close(fig)


# ---------------------------------------------------------------- build

def circuit_facts(cid, cache, hand, ev, c):
    """d.f: scheduled race laps, race distance, first championship race, race lap record.

    `hand` is the circuit's entry in circuit_facts.yaml (laps, lap length where no FIA map, record, sources).
    The laps are checked against the winner's laps in Jolpica's results for the season used."""
    if not hand:
        return None
    f = {}
    laps = hand.get("laps")
    year = 2026 if cid not in FACTS_FALLBACK_YEARS else FACTS_FALLBACK_YEARS[cid]
    try:
        races = json.load(open(os.path.join(cache, "jolpica", f"winners_{year}.json")))["MRData"]["RaceTable"]["Races"]
        run = [int(r["Results"][0]["laps"]) for r in races if r["Circuit"]["circuitId"] == cid]
    except (OSError, KeyError, ValueError):
        run = []
    if laps and run and run[0] != laps:
        c.flag(f"facts: {laps} laps scheduled, the {year} winner ran {run[0]}" + (f" ({hand['laps_note']})" if hand.get("laps_note") else ""))
    if not laps and run:
        laps = run[0]
    length = ev["length_km"] if ev else hand.get("length_km")
    if laps:
        f["laps"] = int(laps)
        if length:
            f["km"] = round(laps * length, 3)
    try:
        first = json.load(open(os.path.join(cache, "jolpica", f"first_{cid}.json")))["MRData"]["RaceTable"]["Races"]
        if first:
            f["first"] = int(first[0]["season"])
    except (OSError, KeyError, ValueError):
        pass
    rec = hand.get("record")
    if rec:
        f["rec"] = {"t": str(rec["time"]), "who": rec["driver"], "y": int(rec["year"])}
    return f or None

def build(args):
    cache, fia = args.cache, load_fia(args.fia)
    here = os.path.dirname(os.path.abspath(__file__))
    names = yaml.safe_load(open(args.names or os.path.join(here, "corner_names.yaml"))) or {}
    facts = yaml.safe_load(open(args.facts or os.path.join(here, "circuit_facts.yaml"))) or {}
    out, geos = build_tracks.build(os.path.join(cache, "bacinger"))
    if args.qa:
        os.makedirs(args.qa, exist_ok=True)
    report = []
    for cid, (tid, key, year) in CIRCUITS.items():
        if args.only and cid not in args.only.split(","):
            continue
        mv = load_mv(cache, key)
        laps = load_laps(cache, year, key)
        ev = fia["events"].get(cid)
        c = Circuit(cid, tid, key, year, geos[tid], mv, laps, ev, (ev or {}).get("_season", fia["season"]), cache)
        c.names = {str(k): v for k, v in ((names.get(cid) or {}).get("corners") or {}).items()}
        c.facts = circuit_facts(cid, cache, facts.get(cid), ev, c)
        if not c.run():
            print(f"{cid}: no MultiViewer or OpenF1 data, left without details", file=sys.stderr)
            continue
        d = c.details()
        entry = out["tracks"][tid]
        entry["p"] = c.code
        entry["d"] = d
        report.append((cid, tid, d, c))
        if args.qa:
            qa_picture(c, d, os.path.join(args.qa, f"{cid}.png"))
        have = "".join(k for k in ("s", "c", "z", "o") if k in d)
        print(f"{cid:14} {tid:8} {have:5} {len(d.get('c', [])):2} corners  " + ("; ".join(c.flags) or "ok"), file=sys.stderr)
    build_tracks.write(out, args.out)
    if args.report:
        with open(args.report, "w") as fh:
            for cid, tid, d, c in report:
                fh.write(json.dumps({"circuit": cid, "track": tid, "flags": c.flags,
                                     "qa": {k: v for k, v in c.qa.items() if k not in ("pdf_corners",)},
                                     "d": d}, default=float) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download missing sources into the cache")
    f.add_argument("--cache", required=True)
    f.add_argument("--fia", required=True, action="append", help="FIA yaml file; repeat for several seasons, oldest first")
    f.add_argument("--only", help="comma-separated circuit ids")
    b = sub.add_parser("build", help="write tracks.json from the cache")
    b.add_argument("--cache", required=True)
    b.add_argument("--fia", required=True, action="append", help="FIA yaml file; repeat for several seasons, oldest first")
    b.add_argument("--out", required=True); b.add_argument("--qa", help="folder for one check picture per circuit")
    b.add_argument("--report", help="write per-circuit QA numbers as JSON lines")
    b.add_argument("--names", help="corner names yaml (default: corner_names.yaml beside this script)")
    b.add_argument("--facts", help="circuit facts yaml (default: circuit_facts.yaml beside this script)")
    b.add_argument("--only", help="comma-separated circuit ids, for trying things out (the output then lacks the others' details)")
    args = ap.parse_args()
    (fetch if args.cmd == "fetch" else build)(args)

if __name__ == "__main__":
    main()
