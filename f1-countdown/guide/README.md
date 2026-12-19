# F1 Countdown: make your own Claude widget

F1 Countdown is a Home Screen widget for the Claude app on iPhone and iPad. It counts down, in days and hours, to the next Formula 1 session of the season. It shows the country's flag cut along a silver slash and the circuit drawn in glowing white and red, all on a carbon fibre background.

![Medium widget counting down to Bahrain testing](images/widget-medium.png) ![Small widget](images/widget-small.png)

![Large widget with the Next races list](images/widget-large.png)

*Screenshots of the real widget on an iPad (December 2026): medium, small and large.*

![Reference renders: medium and small sizes for Bahrain testing, Suzuka, Monaco and Monza](images/reference-sheet.jpg)

*Reference renders of the same design for four different races, drawn with the photo, flags and outlines the widget uses. The real font and glow differ slightly.*

## Widgets can't be shared, but you can make your own

The Claude app has no way to share a widget. To get one, ask Claude to build it for you with the prompt below. You need:

- a Claude **Pro, Max or Ultra** plan (Home Screen widgets are in beta)
- an **iPhone or iPad on iOS 26.4 or later**, with the latest Claude app

## How to make it

1. On your iPhone or iPad, save the four reference pictures: [widget-medium.png](https://b0bsl3d.github.io/f1-countdown/guide/images/widget-medium.png), [widget-small.png](https://b0bsl3d.github.io/f1-countdown/guide/images/widget-small.png) and [widget-large.png](https://b0bsl3d.github.io/f1-countdown/guide/images/widget-large.png) (screenshots of the real widget), and [reference-sheet.jpg](https://b0bsl3d.github.io/f1-countdown/guide/images/reference-sheet.jpg) (renders for four races). Open each one, touch and hold it, then tap **Save to Photos**.
2. Open the Claude app and start a new chat.
3. Attach all four saved pictures to your message, using the **+** button.
4. Paste the prompt below and send it.
5. Claude builds the widget and shows you a preview. To add it, touch and hold the Home Screen, tap **Edit**, then **Add Widget**, and choose **Claude**. Then pick **F1 Countdown**.
6. The first time it loads, the widget may ask to reach outside sites (see below). Tap **Allow** on its card.

Claude builds every widget fresh, so yours will be close to the pictures but not identical. If something differs, tell Claude in the same chat what to change, for example "make the slash thinner" or "the flag should be cut along the slash angle like in the picture".

## The prompt

```text
Make me an iPhone Home Screen widget called "F1 Countdown": a countdown in days and hours to the next Formula 1 race or pre-season test, styled like Formula 1. The four attached pictures are the reference design: screenshots of the real widget in medium, small and large sizes, and a sheet of renders of the medium and small sizes for four different races. Match them as closely as you can, and use them as your quality check.

Data and assets:
- Race schedule from the Jolpica F1 API: https://api.jolpi.ca/ergast/f1/current/races/ (and the next year's when the season is over). Add pre-season testing, shown as "TESTING" (never "TEST") instead of a round number. Keep a built-in backup calendar in case the API is down.
- Background: the carbon fibre photo https://b0bsl3d.github.io/f1-countdown/carbon-red.jpg, dimmed by about half so the text stays readable.
- Flags: https://b0bsl3d.github.io/f1-countdown/flags/<iso code>.png (full flag, for the small size) and https://b0bsl3d.github.io/f1-countdown/flags/strip/<iso code>.png (tall slice, for the flag band in the larger sizes).
- Circuit outlines: https://b0bsl3d.github.io/f1-countdown/tracks.json. "keys" maps a Jolpica circuitId or city to an outline id. In "tracks", "p" is x then y as 3-digit numbers (0 to 999 of the outline's box) and "a" is width over height. Turn an outline 90 degrees when that draws it at least 1.4 times larger.

Design (medium and larger):
- The countdown, for example "66D 14H", is drawn as slanted, blocky racing numerals, made as shapes on a 12 x 16 grid with 3-unit strokes and 45-degree cut corners, slanted 12 degrees. Draw them as shapes, because widget text can't be italic.
- A thin two-tone silver slash (graphite #6E6E76 next to silver #C8C8CE) at exactly the same 12-degree angle, just left of the words.
- To the left of the slash, the country's flag, cut along the slash's angle (not a vertical cut) and fading to dark along that slanted edge.
- Over the flag, the circuit outline in white with a red glow. Draw it on top of the slash, so the slash never hides it.
- On the right: the race name ("JAPANESE GP", or "BAHRAIN" for testing) in heavy italic, the countdown numerals, then "ROUND n" or "TESTING" in red with two short red bars (dark red and light red), then "City · date · local time" in gray.
- A small arrow button at top right that cycles through every remaining event of the season, and goes back to the next race on its own after about a minute.
- Large and extra large add a "Next races" list under this band, with the flag, city, date and days to go.

Small size:
- The full flag across the whole widget, faded into the dark carbon, with a small glowing circuit outline in the top-left corner.
- "ROUND n" or "TESTING" in red, and the city, at the top right. The countdown numerals on two lines ("66D" over "14H") at the right, with the red bars under them.
- The arrow button in the bottom-left corner.

Lock Screen: a rectangular one with "TESTING · SAKHIR" over the slanted numerals, a round one with "DAYS" over the number, and an inline one ("Bahrain 66d 14h").

Quality check before you finish: compare your previews of the small, medium and large sizes with the attached pictures, one by one. Check these points:
1. The slash and the numerals lean at the same angle.
2. The flag is cut along the slash, not straight up and down.
3. The circuit outline is drawn over the slash.
4. Nothing overlaps the arrow button.
5. Every text fits, with nothing cut off.
6. The countdown is right for my time zone.
Tell me which of these you could not check.
```

## Outside sites the widget uses

- **api.jolpi.ca**: race schedule (community-run Formula 1 data).
- **b0bsl3d.github.io**: the background photo, flags and circuit outlines in this folder.

The widget reaches these sites only after you tap **Allow**.

## Credits

- Flags: [flag-icons](https://github.com/lipis/flag-icons), MIT licence.
- Circuit outlines: [bacinger/f1-circuits](https://github.com/bacinger/f1-circuits), MIT licence, (c) Tomislav Bacinger.
- Race data: [Jolpica F1 API](https://github.com/jolpica/jolpica-f1).
- Design: Mike Boyer, built with Claude.

This project is unofficial and not associated with Formula 1. F1, FORMULA 1 and GRAND PRIX are trademarks of Formula One Licensing B.V.
