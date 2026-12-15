# ARES interface: "Calm orb" restyle

Date: 2026-12-06. Size: a restyle across every screen, done mostly in `apps/ui/src/styles.css`.

## Intent

The owner asked for an attractive, top-1% interface and picked "Calm orb" from two directions:
- keep the dark night-sky look and the orb;
- make ARES's replies plain text, with the owner's messages as soft pills;
- tighten spacing and type, with one accent and smoother motion;
- fix the phone layout.

## Approaches

1. **Calm orb**, picked: refine the existing look and keep its navigation.
2. Voice-first console: a full-screen orb with a transcript sheet and a Ctrl+K menu. A bolder change; not picked.

## What was found (pattern check)

- The theme lives in CSS custom properties in `styles.css`, with dark and light palettes. Every screen is in
  `App.tsx` and a few small components.
- Drift: a block of later patches (`.dash nav button.on` 8 px, `.dash .card` 18 px) overrides the earlier rules
  (12 px, 22 px). Eight different radii are in use (8, 12, 14, 16, 18, 20, 22, 24), and gold is a second accent
  (notices, progress bar, connector notes).
- Chat: both speakers use bubbles. The mobile tab bar runs off screen with no sign that it scrolls.

## Design (values through the theme)

- **New tokens:**
  - radii `--r-sm 10px`, `--r-md 14px`, `--r-lg 20px`, `--r-pill 999px`;
  - `--accent-soft` (the accent at 14%);
  - motion `--ease` and `--fast 160ms` / `--slow 320ms`.
  - Every radius in the sheet maps to one of these.
- **One accent.** Periwinkle (dark) / indigo (light). Gold remains only for `code`. Notices, the progress bar and
  connector notes move to the accent or muted.
- **Calmer surfaces.**
  - A quieter page glow.
  - Cards, sessions, tiers, connectors and panels at `--r-lg`; rows inside them at `--r-md`.
  - The later patch block is merged into the sections it overrides.
- **Type.** Instrument Serif only for display (page titles, empty state, orb captions); Jost for everything else.
  The Conversation title and the other pages' titles share one size.
- **Chat.**
  - ARES replies are plain text on the page: no box, with the tool tag and Copy beneath, muted.
  - The owner's messages are soft accent pills on the right.
  - Refused and error replies keep a thin coloured rule on the left, so their meaning still shows.
  - The thinking state is plain text with the small orb.
  - New messages fade in (`--slow`), and the existing reduced-motion rule turns this off.
  - The composer gets an accent focus ring.
- **Sidebar.** The active item is a soft fill with accent text; no inset bar.
- **Phone (≤760 px).**
  - The top bar holds the small orb and a tab row that scrolls, with faded edges showing there is more.
  - Tabs do not shrink.
  - Chat keeps the composer pinned.
- **Kept as they are:** the orb screen, setup flow, copy, component structure, and both themes' meaning.

## Non-goals

New features, new navigation, copy changes, and new libraries.

## Verification

- Build (`npm run build`).
- In the browser, look at every dashboard tab in dark and light at 375, 1024 and 1600 px wide, and at the orb
  screen.
- Check that the chat edges still align, that the page never scrolls sideways, and that the console has no errors.
