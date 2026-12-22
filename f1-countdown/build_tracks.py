"""Build f1-countdown/tracks.json from bacinger/f1-circuits (MIT): each outline simplified, normalised to 0..1, 3-digit coded.

    python3 build_tracks.py --src <folder with f1-circuits.geojson and f1-locations.geojson> tracks.json

This writes outlines only. build_track_details.py runs the same code and adds the circuit details ("d").
"""
import argparse, json, math, os, sys

# Names the widget can look a circuit up by: Jolpica circuitId and locality, plus the backup calendar's locality.
KEYS = {
    "bh-2002": ["bahrain", "Sakhir"], "sa-2021": ["jeddah", "Jeddah"], "au-1953": ["albert_park", "Melbourne"],
    "jp-1962": ["suzuka", "Suzuka"], "cn-2004": ["shanghai", "Shanghai"], "us-2022": ["miami", "Miami"],
    "ca-1978": ["villeneuve", "Montreal", "Montréal"], "mc-1929": ["monaco", "Monte-Carlo", "Monte Carlo", "Monaco"],
    "pt-2008": ["portimao", "Portimão", "Portimao"], "gb-1948": ["silverstone", "Silverstone"],
    "at-1969": ["red_bull_ring", "Spielberg"], "be-1925": ["spa", "Spa", "Spa-Francorchamps", "Stavelot"],
    "hu-1986": ["hungaroring", "Budapest", "Mogyoród"], "it-1922": ["monza", "Monza"],
    "es-2026": ["madring", "Madrid"], "es-1991": ["catalunya", "Barcelona", "Montmeló"], "az-2016": ["baku", "Baku"],
    "tr-2005": ["istanbul", "Istanbul"], "sg-2008": ["marina_bay", "Marina Bay", "Singapore"],
    "us-2012": ["americas", "Austin"], "mx-1962": ["rodriguez", "Mexico City"], "br-1940": ["interlagos", "São Paulo", "Sao Paulo"],
    "us-2023": ["vegas", "Las Vegas"], "qa-2004": ["losail", "Lusail", "Al Daayen"], "ae-2009": ["yas_marina", "Abu Dhabi", "Yas Marina", "Yas Island"],
    "nl-1948": ["zandvoort", "Zandvoort"], "it-1953": ["imola", "Imola"], "my-1999": ["sepang", "Kuala Lumpur", "Sepang"],
    "fr-1969": ["ricard", "Le Castellet"], "de-1927": ["nurburgring", "Nürburg"], "de-1932": ["hockenheimring", "Hockenheim"],
    "ru-2014": ["sochi", "Sochi"], "it-1914": ["mugello", "Mugello"], "pt-1972": ["estoril", "Estoril"], "za-1961": ["kyalami", "Midrand", "Johannesburg"],
    "ar-1952": ["galvez", "Buenos Aires"], "fr-1960": ["magny_cours", "Magny Cours"], "us-1909": ["indianapolis", "Indianapolis"],
    "us-1956": ["watkins_glen", "Watkins Glen"], "br-1977": ["jacarepagua", "Rio de Janeiro"],
}
NOTE = ("Circuit outlines from github.com/bacinger/f1-circuits (MIT, (c) Tomislav Bacinger), simplified. "
        "p: x then y, 3 digits each, 0..999 of the box; a: width/height; c: circuit latitude and longitude.")
# The note is unchanged on purpose: the widget shows it. "b" ([lonMin, latMin, lonMax, latMax]) is described in README.md.
EPS = 0.004   # simplification tolerance, as a fraction of the outline's longer side

def rdp(pts, eps):
    if len(pts) < 3: return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]; dx, dy = x2 - x1, y2 - y1; L = math.hypot(dx, dy) or 1e-9
    i, dmax = 0, 0
    for k in range(1, len(pts) - 1):
        d = abs(dy * pts[k][0] - dx * pts[k][1] + x2 * y1 - y2 * x1) / L
        if d > dmax: i, dmax = k, d
    if dmax <= eps: return [pts[0], pts[-1]]
    return rdp(pts[:i + 1], eps)[:-1] + rdp(pts[i:], eps)

def encode(n, w, h):
    """Points in box units (0..w, 0..h) -> the 3-digit string of `p`."""
    return "".join("%03d%03d" % (round(x / w * 999), round(y / h * 999)) for x, y in n)

def outline(f):
    """One bacinger feature -> (tracks entry without "c", geometry).

    The geometry keeps what build_track_details.py needs: the projection (x = lon * k, y = -lat, then minus x0/y0 and
    divided by s, so north is up and y grows downwards), the box size w and h in those units, the full outline `full`
    and the simplified one `n` (both open rings in box units, bacinger's vertex order)."""
    pts = f["geometry"]["coordinates"]
    lat0 = sum(p[1] for p in pts) / len(pts); k = math.cos(math.radians(lat0))
    xy = [(p[0] * k, -p[1]) for p in pts]
    if xy[0] != xy[-1]: xy.append(xy[0])
    x0, x1 = min(p[0] for p in xy), max(p[0] for p in xy); y0, y1 = min(p[1] for p in xy), max(p[1] for p in xy)
    s = max(x1 - x0, y1 - y0); a = (x1 - x0) / (y1 - y0)
    n = [((x - x0) / s, (y - y0) / s) for x, y in xy]
    if n[0] == n[-1]: n = n[:-1]
    full = list(n)
    far = max(range(len(n)), key=lambda i: math.dist(n[0], n[i]))
    n = rdp(n[:far + 1], EPS)[:-1] + rdp(n[far:] + [n[0]], EPS)[:-1]
    w, h = (x1 - x0) / s, (y1 - y0) / s
    entry = {"name": f["properties"]["Name"], "a": round(a, 3), "p": encode(n, w, h)}
    # map bounds: the degrees at the p grid's 0 and 999 edges (x = lon * k is linear in lon, y = -lat)
    lons, lats = [p[0] for p in pts], [p[1] for p in pts]
    entry["b"] = [round(min(lons), 6), round(min(lats), 6), round(max(lons), 6), round(max(lats), 6)]
    geo = {"k": k, "x0": x0, "y0": y0, "s": s, "w": w, "h": h, "a": a, "full": full, "n": n, "count": len(pts)}
    return entry, geo

def build(src_dir):
    """-> (tracks.json content, {track id: geometry})."""
    src = json.load(open(os.path.join(src_dir, "f1-circuits.geojson")))
    loc = {f["properties"]["id"]: (f["properties"]["lat"], f["properties"]["lon"])
           for f in json.load(open(os.path.join(src_dir, "f1-locations.geojson")))["features"]}
    out = {"note": NOTE, "tracks": {}, "keys": {}}
    geos = {}
    for f in src["features"]:
        tid = f["properties"]["id"]
        entry, geo = outline(f)
        out["tracks"][tid] = entry
        if tid in loc: entry["c"] = [round(loc[tid][0], 3), round(loc[tid][1], 3)]   # circuit location (lat, lon), for the weather forecast
        entry["b"] = entry.pop("b")   # keep "b" after "c"
        for key in KEYS.get(tid, []): out["keys"][key] = tid
        geos[tid] = geo
    return out, geos

def write(out, path):
    with open(path, "w") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", required=True, help="folder holding bacinger's f1-circuits.geojson and f1-locations.geojson")
    ap.add_argument("out", help="tracks.json to write")
    args = ap.parse_args()
    out, geos = build(args.src)
    for tid, g in geos.items():
        print(tid, g["count"], "->", len(g["n"]), file=sys.stderr)
    write(out, args.out)
