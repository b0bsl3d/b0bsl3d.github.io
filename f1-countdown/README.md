# F1 Countdown widget assets

Files the F1 Countdown Home Screen widget loads from this site.

To make your own copy of the widget, see [guide/](guide/README.md): instructions, the prompt and reference pictures.

- `carbon-red.jpg`: carbon fibre background photo.
- `flags/<code>.png`: country flags, 640x480 (4:3), named by lowercase ISO 3166-1 code (`bh.png`, `gb.png`, `ae.png`).
  Rendered from the SVGs of [flag-icons](https://github.com/lipis/flag-icons) 7.9.0 (MIT licence, see `flags/LICENSE-flag-icons.txt`).

- `flags/strip/<code>.png`: 240x480 slices of the same flags for the narrow flag band in medium and larger widgets. Most show the hoist side; flags with a centred emblem (Japan, Canada, Brazil, Saudi Arabia and others) are cut around the emblem.
- `tyres.json`: the three tyre compounds Pirelli names for each race, as [hard, medium, soft], by season and Jolpica circuit id. Empty until announced.
- `tracks.json`: circuit outlines and locations (for the weather forecast) from [bacinger/f1-circuits](https://github.com/bacinger/f1-circuits) (MIT licence, see `tracks-LICENSE-f1-circuits.md`), simplified to 27 to 69 points each, plus circuit details (`d`, below) for the circuits of the 2026 and 2027 calendars. `keys` maps Jolpica circuit ids and city names to an outline id; `p` holds x then y as 3 digits each (0 to 999 of the outline's box, y down, north up); `a` is width over height; `c` is latitude and longitude; `b` is the map bounds `[lonMin, latMin, lonMax, latMax]` in degrees at the grid's 0 and 999 edges, so `x = (lon − lonMin) / (lonMax − lonMin)` and `y = (latMax − lat) / (latMax − latMin)` (both 0..1, times 999 for the grid) reproduce every vertex within the 3-digit rounding (for lining satellite imagery up under the outline). Rebuild with `build_track_details.py` (or `build_tracks.py` for outlines only).
- `people.json`: links to driver photos (Wikimedia Commons, and Formula 1's headshots via OpenF1) and team logos, with credits and face crops. No images are stored here; see the last section. Rebuild with `build_people.py`.

To add a country when a new race joins the calendar:

```sh
npm pack flag-icons && tar xzf flag-icons-*.tgz
rsvg-convert -w 640 -h 480 package/flags/4x3/<code>.svg -o flags/<code>.png
```

and for the strip: crop 240 px wide from the 640x480 PNG, starting at the hoist (x = 0) unless the emblem is in the middle.

If a flag is missing, the widget shows the carbon background without a flag.

## Circuit details in tracks.json

Circuits with details have an extra key `d`, and their outline follows two rules:

- **Vertex 0 of `p` is the control line** (the timing line where laps start and end). A vertex is inserted there.
- **The vertices run in the direction of travel.**

Outlines without `d` keep bacinger's start point and order. Readers that only use `name`, `a`, `p` and `c` are unaffected.

```
"d": {
  "len": 5412,                         lap length in metres: the FIA centreline length when a 2026 FIA map exists, else measured on the outline
  "s": [0.3397, 0.7181],               ends of sectors 1 and 2
  "c": [["1", 0.0123, 135], ...],      corners: label ("5A" possible), position, label direction[, name]
  "z": {"k": "sm", "y": 2026,          zones: "sm" = 2026 straight mode, "drs" = DRS; y = the season they come from
        "r": [[0.81, 0.93], ...]},     each zone [from, to]; to < from means it runs over the control line
  "o": [0.71, 0.74],                   overtake mode detection point and activation point (sm data only)
  "lap": {"y": 2026, "s": "Q", "d": "ANT", "t": 89.123,   a qualifying lap (normally the pole lap), see below
          "v": "...", "g": "...", "th": "...", "br": "...", "z": "...", "tt": "..."},
  "f": {"laps": 44, "km": 308.176, "first": 1950,          scheduled race laps, race distance, first championship race,
        "rec": {"t": "1:44.701", "who": "Sergio Pérez", "y": 2024}},   race lap record
  "src": "..."                         where each part came from
}
```

**Positions are lap fractions.** Each one is a fraction of the length of the published polyline `p`:

- Measure from vertex 0, in vertex order, in aspect-corrected space: x·a, y, with x and y read as 0..1.
- Values are rounded to 4 decimals.
- To draw a point, walk that fraction of the way along the closed polyline.

**Label direction** is in screen degrees in the outline's own north-up frame: 0 = right, 90 = down. Put the corner number a little way from the corner in that direction.

**Corner names** are an optional 4th element on rows with a well-known name, e.g. `["2", 0.1505, 121, "Eau Rouge"]` at Spa. They come from `corner_names.yaml`, which is hand-checked against the 2026 FIA numbering. A name that covers several corners sits on the corner where it's usually used.

**`lap`** is a real qualifying lap resampled at 240 even lap fractions (sample `i` at fraction `i/240`, sample 0 at the control line). Every channel is a string of fixed-width digits per sample:

| Key | Digits per sample | Meaning |
|---|---|---|
| `v` | 3 | speed, km/h |
| `g` | 1 | gear |
| `th` | 1 | throttle in tenths (9 = 90–100 %) |
| `br` | 1 | brake on (1) or off (0) |
| `z` | 3 | height in decimetres above the lap's lowest point, smoothed over about 80 m; 999 is the cap |
| `tt` | 5 | elapsed centiseconds since sample 0, rising; for a real-time replay |

- `t` is the official lap time, `d` the driver code, `y` the season.
- The pole lap is used unless its OpenF1 telemetry has a hole of more than 3 s. Then the next qualifier's lap is used, and `src` says whose lap it is.
- Bahrain and Jeddah use 2025 laps. Portimão and Istanbul have none.

**`f`:**
- `laps` is the scheduled race length. Canada and Sepang ran short in 2026, but they still show their scheduled 70 and 56.
- `km` is `laps` × the lap length.
- `first` is the circuit's first World Championship race, from Jolpica. The Red Bull Ring shares its circuit id with the Österreichring, hence 1970.
- `rec` is the race lap record on the current layout, as Wikipedia gives it. Records are set in races only.

**Zones:**
- Straight-mode zones start at the normal-grip activation point printed in the FIA map's table.
- They end where the map draws the zone line to: the page is rendered, lined up with the outline, and the red zone line followed along the track.
- Where that can't be read (a label covers the line, for example), the end is the first braking point after the start, taken from OpenF1 qualifying laps.
- The drawn end matters. At Silverstone, Spa, Lusail and Las Vegas some zones stop well before a corner taken flat out, so a braking-based end would run up to 1.4 km too far.
- DRS zones (`k: "drs"`) run from where DRS opened to where it closed on the fastest qualifying laps of that season.
- Monaco has `"r": []`: in 2026 it had no straight-mode zone, only an overtake detection point and activation point.

**Leaving keys out:**
- `o` only comes with straight-mode data. Bahrain and Jeddah, whose 2026 races were cancelled, have 2025 DRS zones and no `o`.
- `s`, `z` and `o` are all missing for Portimão and Istanbul: there's neither a 2026 FIA map nor OpenF1 data for them.

**Accuracy:** about ±20 to 30 m on the track, so well under a pixel to a couple of pixels on a widget. The control line comes from the timing data and may sit up to about 30 m late.

### Sources and licences

| Part | Source | Terms |
|---|---|---|
| Outline | [bacinger/f1-circuits](https://github.com/bacinger/f1-circuits) | MIT |
| Sector lengths, straight-mode zones, overtake points (2026) | FIA Formula 1 Race Director "Competition Notes – Circuit Map" PDF of each event, copied into `fia_2026.yaml` | © Formula One World Championship Ltd; only facts copied, the drawings aren't republished |
| Corner numbers, positions, label directions | MultiViewer API v1 (`api.multiviewer.app/api/v1/circuits/<key>/<year>`) | No terms stated; used offline only, never from the app. Its v2 API is reserved for MultiViewer's app and is not used |
| Madring and Sepang corners | The corner numbers printed on the FIA map, fitted to the outline | As above |
| Control line, direction of travel, braking points (zone ends where the drawing can't be read), DRS zones, sectors where no FIA map exists or its lengths are inconsistent (Austin S2), the `lap` traces | [OpenF1](https://openf1.org) historical qualifying laps and results | CC BY-NC-SA 4.0. Data derived from it is for non-commercial use |
| Corner names (`corner_names.yaml`), lap records and scheduled laps (`circuit_facts.yaml`) | English Wikipedia circuit articles, formula1.com corner guides (Spa, Madring), redbullring.com; each with its URL in the yaml | Facts only; Wikipedia text is CC BY-SA 4.0 |
| Race winners' laps (cross-check), first race year | [Jolpica](https://api.jolpi.ca) (Ergast-compatible API) | Free API; facts |

### Rebuilding and updating

You need Python 3 with `numpy`, `pyyaml`, `pypdf` and `pypdfium2`; `pypdfium2` renders the FIA maps to read the zone ends. The check pictures also need `matplotlib`.

```sh
python3 -m venv ~/f1-venv && ~/f1-venv/bin/pip install numpy pyyaml pypdf matplotlib pypdfium2
~/f1-venv/bin/python build_track_details.py fetch --cache ~/f1-cache --fia fia_2026.yaml
~/f1-venv/bin/python build_track_details.py build --cache ~/f1-cache --fia fia_2026.yaml --out tracks.json --qa ~/f1-qa
```

- `fetch` only downloads what the cache lacks. It makes about one request every two seconds and takes 10 to 20 minutes from empty.
- `build` runs offline and prints one line per circuit with anything doubtful.
- `--qa` draws each circuit with its line, sectors, corners, zones and overtake points next to the FIA map, with the cross-checks printed underneath. Look through these before publishing.
- Sector splits come from the FIA map's printed sector lengths. They are checked against OpenF1 sector timing and the map's own S1/S2 markers. If the lengths disagree with both by more than 100 m while those two agree, OpenF1 is used and the circuit is flagged. In 2026 this happened only at Austin, where the map's "SECTOR 2 - 1.941km" puts S2 322 m too early.

**When the FIA revises a map during a weekend:**
1. Update that circuit's entry in `fia_2026.yaml`: `map`, `version` and the changed values.
2. Run `fetch`, which downloads the new PDF, then `build`.

**For a new season** (for example 2027):
1. Copy `fia_2026.yaml` to `fia_2027.yaml`. Fill it in from each event's "Competition Notes – Circuit Map" as the maps come out, in race week, on the FIA's event documents page.
   - The Stewards' "<city> event – circuit map" documents are the F2/F3 maps. Don't use them.
2. In `build_track_details.py`, set the OpenF1 season in `CIRCUITS` to the newest year with a qualifying session. Add any new circuit with its bacinger id and F1 circuit key: OpenF1's `meetings` lists the key as `circuit_key`.
3. Delete that circuit's `openf1/<year>-<key>` folder in the cache if you want fresh laps.
4. Run `fetch` and `build` with `--fia fia_2026.yaml --fia fia_2027.yaml`.
   - A circuit takes its entry from the last file that has one.
   - Circuits not yet raced in 2027 keep their 2026 zones, and their `y` says 2026.

Corner names and facts are typed by hand in `corner_names.yaml` and `circuit_facts.yaml`:
- Add a new circuit's entry with its source URL.
- Update a record when Wikipedia's changes.
- For a race run short, keep the scheduled lap count and add a `laps_note`; the build warns when Jolpica's winner's laps differ.

A circuit MultiViewer doesn't cover (as with Madring and Sepang in 2026) takes its corners from the numbers on the FIA map. Set `corner_label_size` in the yaml to the font size of the blue corner numbers. Check the result in the picture.

## Driver photos and team logos (people.json)
Links only: nothing image-like is stored here. The app downloads each `img` from its original host (upload.wikimedia.org / media.formula1.com) and caches it.
Built by `build_people.py` (Jolpica standings + OpenF1 grid/headshots + Wikipedia/Commons APIs); face crops come from `crop_faces.swift` (Apple Vision, run on the exact thumbnail URL in `img`). Run on a Mac with `swift` and Pillow; it throttles requests and retries on HTTP 429.

- `drivers.<jolpicaId>`: `name`, `team` (constructorId), `active` (on the final 2026 race grid), optional `wiki` and `f1`.
  - `wiki`: `img` (Commons thumbnail, 500px wide for portraits), `crop` [x,y,w,h] as fractions of that image (top-left origin, square in pixels), `credit`, `licence`, `licenceUrl`, `page`, `date` (YYYY-MM). CC BY-SA needs visible credit + licence + link, and says it's cropped; the crop is a derivative under the same licence.
  - `f1`: formula1.com headshot via OpenF1 (`/3col/` = 319px; OpenF1's own `/1col/` is only 93px). F1's copyright, private use only. Lindblad only has F1's placeholder, so he has no `f1`.
  - Drivers with no usable recent Commons portrait have no `wiki` (Gasly, Pérez, Câmara, Hirakawa); they rely on `f1` (Câmara and Hirakawa have none at all and are not in the file).
- `teams.<constructorId>.logo`: `img` (PNG, ~500px), `licence` ("Public domain"/CC0 from Commons, or "Non-free (fair use, en.wikipedia)" for Ferrari, Red Bull, Racing Bulls, Aston Martin), `page`, `dark` (mostly dark logo: show on a light chip).
- `teams.<constructorId>.f1`: the team's current logo from formula1.com (`common/f1/<season>/<slug>/<season><slug>logo.webp`, fetched as a 256 px PNG through media.formula1.com's transforms), in full colour, or in white for the four whose colour logo is black (Mercedes, Audi, Aston Martin, Cadillac). The teams' copyright; private use. Refresh just these with `python3 build_people.py --f1-logos`.
- Racing Bulls logo is the older VCARB ("Visa Cash App RB") file; Wikipedia has no newer one.
- Overrides (hand-picked Commons files) and the omit list are at the top of `build_people.py`.
