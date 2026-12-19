# F1 Countdown widget assets

Files the F1 Countdown Home Screen widget loads from this site.

- `carbon-red.jpg`: carbon fibre background photo.
- `flags/<code>.png`: country flags, 640x480 (4:3), named by lowercase ISO 3166-1 code (`bh.png`, `gb.png`, `ae.png`).
  Rendered from the SVGs of [flag-icons](https://github.com/lipis/flag-icons) 7.9.0 (MIT licence, see `flags/LICENSE-flag-icons.txt`).

To add a country when a new race joins the calendar:

```sh
npm pack flag-icons && tar xzf flag-icons-*.tgz
rsvg-convert -w 640 -h 480 package/flags/4x3/<code>.svg -o flags/<code>.png
```

If a flag is missing, the widget shows the carbon background without a flag.
