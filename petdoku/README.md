# PetDoku

PetDoku is a private family puzzle game, shared through TestFlight only. Its
code is in a private repo. Two things for it are hosted here, both for one
feature: pack invitation links.

## What is here

| File | What it is |
| --- | --- |
| `petdoku/join/index.html` | The page behind an invitation link, `https://b0bsl3d.github.io/petdoku/join/?code=XXXXXX`. It shows the six-character pack code and an "Open PetDoku" button. An optional `&v=12` names the oldest build of the app that can use the invitation; the page prints it, and an older app says it needs an update. |
| `.well-known/apple-app-site-association` (at the top of the repo, not in this folder) | Tells iOS that links under `/petdoku/join` belong to the PetDoku app, so a tap in Messages opens the app directly. |

## Why

Players are grouped into packs by a six-character code. Sharing the code as
plain text was easy to miss, so the app's Share button now sends a link. On a
phone with the app, the link opens it and offers to join the pack. On a phone
without it, this page shows the code and says to ask for an invitation.

## Things to keep in mind

- **Don't move or rename** `petdoku/join/` or the `.well-known` folder. The
  address is built into the app (`Invite` in `PetDoku/Game/Store.swift`) and
  into its Associated Domains setting (`applinks:b0bsl3d.github.io`).
- **The association file must stay at the top of the site.** iOS only looks
  for it at `/.well-known/apple-app-site-association`. It has no file
  extension, and the repo's `.nojekyll` file is what lets GitHub Pages serve
  a folder whose name starts with a dot.
- **Another app that needs links** adds its own entry to the `details` list
  in that same file; there can only be one such file per site.
- **Nothing private is stored here.** The page holds no pack codes or player
  names: the code comes from the link and is only shown on screen. The
  association file does publicly list the app's ID (team ID and bundle ID).
- **A pack code is not a password.** Anyone with the app and a code can join
  that pack, so links are for family and friends.
