# F1 Countdown widget assets

Files the F1 Countdown Home Screen widget loads from this site.

To make your own copy of the widget, see [guide/](guide/README.md): instructions, the prompt and reference pictures.

- `carbon-red.jpg`: carbon fibre background photo.
- `flags/<code>.png`: country flags, 640x480 (4:3), named by lowercase ISO 3166-1 code (`bh.png`, `gb.png`, `ae.png`).
  Rendered from the SVGs of [flag-icons](https://github.com/lipis/flag-icons) 7.9.0 (MIT licence, see `flags/LICENSE-flag-icons.txt`).

- `flags/strip/<code>.png`: 240x480 slices of the same flags for the narrow flag band in medium and larger widgets. Most show the hoist side; flags with a centred emblem (Japan, Canada, Brazil, Saudi Arabia and others) are cut around the emblem.
- `tyres.json`: the three tyre compounds Pirelli names for each race, as [hard, medium, soft], by season and Jolpica circuit id. Empty until announced.
- `tracks.json`: circuit outlines and locations (for the weather forecast) from [bacinger/f1-circuits](https://github.com/bacinger/f1-circuits) (MIT licence, see `tracks-LICENSE-f1-circuits.md`), simplified to 27 to 69 points each. `keys` maps Jolpica circuit ids and city names to an outline id; `p` holds x then y as 3 digits each (0 to 999 of the outline's box); `a` is width over height. Rebuild with `build_tracks.py`.

To add a country when a new race joins the calendar:

```sh
npm pack flag-icons && tar xzf flag-icons-*.tgz
rsvg-convert -w 640 -h 480 package/flags/4x3/<code>.svg -o flags/<code>.png
```

and for the strip: crop 240 px wide from the 640x480 PNG, starting at the hoist (x = 0) unless the emblem is in the middle.

If a flag is missing, the widget shows the carbon background without a flag.
