# UI principles

Apply these on every screen in `frontend/`. They come from the lead's preferences, learned while
building the pair labeler screen by screen, plus a short list of research-backed rules (G1-G12).
The checklist at the end is the review we run before showing a screen.

## The lead's preferences

1. **One screen, one decision.** The main view fits a 1366×768 laptop without scrolling.
2. **Compare side by side.** Two columns with their own tint, same field on the same row, one
   ✓ / ? / ✗ mark in the middle.
3. **Colour = meaning, plus icon or word.** Green fits/done, amber unsure, red blocker. Missing
   items red and struck through. Never colour alone.
4. **Hierarchy.** Big bold titles (about 23-27 px), values 16-17 px semibold, labels small and muted.
   Base font at least 16 px.
5. **Cut text ruthlessly.** Tips of two lines at most, labels of 1-3 words, details behind a click.
6. **Few controls.** Header: title, progress, one primary action, language switch, ⋯ menu.
   Everything else goes in the ⋯ menu.
7. **Tutorial = short spotlight tour.** 3-4 steps, each outlining the real element, Skip/Next,
   shown once, replayable from ⋯.
8. **EN / ES for every UI string**, remembered per user. Data stays as it is.
9. **Keyboard and click.** Big buttons with number shortcuts, arrows to move.
10. **Visible autosave.** Save on each action, show "✓ Saved 12:06", warn in red if saving fails.
11. **AI suggestions are marked, never silent.** Dashed outline + "AI suggestion"; only
    human-reviewed items count as done.
12. **Verify with screenshots.** Desktop, laptop and dark mode after each change.

## General rules (research-backed)

| #   | Rule                                                                                    | Source                                       |
| --- | --------------------------------------------------------------------------------------- | -------------------------------------------- |
| G1  | Text contrast ≥ 4.5:1 (large text ≥ 3:1); check coloured text on tinted backgrounds     | WCAG 2.2 SC 1.4.3                            |
| G2  | Never colour alone: pair it with an icon, word or strike-through                        | WCAG SC 1.4.1                                |
| G3  | Click targets ≥ 24×24 px (aim for 44 px on main actions), primary actions big and close | WCAG SC 2.5.8; Fitts's law                   |
| G4  | ≤ 4-5 decision facts visible at once; group the rest                                    | Cowan 2001 (~4 chunks in working memory)     |
| G5  | ≤ 3-4 primary actions; highlight the recommended one; rest in a menu                    | Hick's law                                   |
| G6  | Feedback < 0.1 s for clicks, < 1 s for steps; show progress past 1 s; aim < 400 ms      | Nielsen response-time limits; Doherty threshold |
| G7  | First words carry the meaning in labels, bullets and headings                           | NN/g eyetracking 2006/2017                   |
| G8  | No up-front slide tutorial; short contextual spotlight on real elements, skippable      | NN/g (tutorial readers 91% vs skippers 94%)  |
| G9  | One level of progressive disclosure for rare options                                    | NN/g progressive disclosure                  |
| G10 | Review each screen against Nielsen's 10 heuristics                                      | Nielsen 1994                                 |
| G11 | Polish matters, but test with tasks, not opinions                                       | Kurosu & Kashimura 1995                      |
| G12 | Body text about 45-80 characters per line                                               | Convention, mixed studies (low confidence)   |

Trust, as rated in the preferences: High for G1-G4 (W3C standard or peer-reviewed), Medium for
G5-G11 (NN/g study or established guideline), Low for G12.

## Contrast audit (2026-12-07, theme "Field notes")

Light and dark, read straight from the tokens in `frontend/src/index.css` (the script parses the light `:root`
block and the dark one, so it cannot drift from the app). Pairs are the ones the components use. Regenerate
with `python scripts/contrast_audit.py`; `tests/unit/test_contrast_audit.py` fails if any pair falls below its
threshold.

The theme: warm paper `#F5EFE3`, ink `#1F1B16`, marigold `#E39B2D` (dark: `#15120E` / `#F2EBDF` /
`#EAA640`), flat cards with a border and no shadow, the fit's colour as a 3 px top edge on job cards,
square-cornered status tags, and Fraunces (self-hosted serif) for page and card titles. Keyboard focus has its
own token, `--focus`: `#9A5A00` in light mode, because marigold on the paper was 2.0:1.

| Theme | Pair | Colours | Ratio | Needs | Result | Proposal (same hue) | Used in |
|---|---|---|---|---|---|---|---|
| light | ink on bg | #1F1B16 / #F5EFE3 | 14.95 | 4.5:1 | PASS | - | body text on the page |
| light | ink on card | #1F1B16 / #FFFCF6 | 16.72 | 4.5:1 | PASS | - | text in cards, inputs, header |
| light | ink on sunken | #1F1B16 / #EDE4D3 | 13.56 | 4.5:1 | PASS | - | text on hover rows, chips and quiet blocks |
| light | mute on card | #5C5346 / #FFFCF6 | 7.37 | 4.5:1 | PASS | - | secondary text in cards |
| light | mute on bg | #5C5346 / #F5EFE3 | 6.59 | 4.5:1 | PASS | - | secondary text on the page, section labels (Today's 3) |
| light | mute on sunken | #5C5346 / #EDE4D3 | 5.98 | 4.5:1 | PASS | - | secondary text on quiet blocks |
| light | acc-ink on acc | #1F1B16 / #E39B2D | 7.33 | 4.5:1 | PASS | - | primary button label |
| light | bg on ink | #F5EFE3 / #1F1B16 | 14.95 | 4.5:1 | PASS | - | toast |
| light | ok on ok-bg | #1D6A43 / #E1EEDF | 5.48 | 4.5:1 | PASS | - | Strong / Eligible / Pass tags |
| light | warn on warn-bg | #875300 / #F7E7C9 | 5.27 | 4.5:1 | PASS | - | Possible / Needs your answer tags, unknown chip |
| light | bad on bad-bg | #A7311D / #F6E0D6 | 5.34 | 4.5:1 | PASS | - | Blocked / Fail / Expired tags, ErrorBox |
| light | ok on card | #1D6A43 / #FFFCF6 | 6.42 | 4.5:1 | PASS | - | Strong fit label, green reason checks, card top edge |
| light | warn on card | #875300 / #FFFCF6 | 6.28 | 4.5:1 | PASS | - | Possible fit label, amber reason marks, card top edge |
| light | bad on card | #A7311D / #FFFCF6 | 6.61 | 4.5:1 | PASS | - | blocker reason, danger button, card top edge |
| light | line-strong on card | #8A7B62 / #FFFCF6 | 4.03 | 3:1 | PASS | - | input borders, Today's 3 rank numeral (large text) |
| light | line-strong on bg | #8A7B62 / #F5EFE3 | 3.60 | 3:1 | PASS | - | borders on the page |
| light | focus on bg | #9A5A00 / #F5EFE3 | 4.78 | 3:1 | PASS | - | keyboard focus ring on the page |
| light | focus on card | #9A5A00 / #FFFCF6 | 5.35 | 3:1 | PASS | - | keyboard focus ring in cards |
| light | chart-1 on card | #1F1B16 / #FFFCF6 | 16.72 | 3:1 | PASS | - | Lab chart line |
| light | chart-2 on card | #1D6A43 / #FFFCF6 | 6.42 | 3:1 | PASS | - | Lab chart line |
| light | chart-3 on card | #875300 / #FFFCF6 | 6.28 | 3:1 | PASS | - | Lab chart line |
| light | chart-4 on card | #6B6458 / #FFFCF6 | 5.71 | 3:1 | PASS | - | Lab chart line |
| light | chart-5 on card | #7C3AED / #FFFCF6 | 5.56 | 3:1 | PASS | - | Lab chart line |
| light | chart-6 on card | #0E7490 / #FFFCF6 | 5.23 | 3:1 | PASS | - | Lab chart line |
| light | chart-7 on card | #A7311D / #FFFCF6 | 6.61 | 3:1 | PASS | - | Lab chart line |
| light | chart-8 on card | #B06F0A / #FFFCF6 | 4.00 | 3:1 | PASS | - | Lab chart line |
| light | chart-9 on card | #3D4652 / #FFFCF6 | 9.34 | 3:1 | PASS | - | Lab chart line |
| light | chart-1 on tint-1 | #1F1B16 / #E9E6E0 | 13.74 | 3:1 | PASS | - | Profile kind tile icon |
| light | chart-2 on tint-2 | #1D6A43 / #DFE8DD | 5.23 | 3:1 | PASS | - | Profile kind tile icon |
| light | chart-3 on tint-3 | #875300 / #EEE4D4 | 5.11 | 3:1 | PASS | - | Profile kind tile icon |
| light | chart-4 on tint-4 | #6B6458 / #EAE7E0 | 4.74 | 3:1 | PASS | - | Profile kind tile icon |
| light | chart-5 on tint-5 | #7C3AED / #EDE1F5 | 4.53 | 3:1 | PASS | - | Profile kind tile icon |
| light | chart-6 on tint-6 | #0E7490 / #DDE9E8 | 4.31 | 3:1 | PASS | - | Profile kind tile icon |
| light | chart-9 on tint-9 | #3D4652 / #E4E3DF | 7.45 | 3:1 | PASS | - | Profile kind tile icon |
| light | ink on tint-acc | #1F1B16 / #F9E7CA | 14.11 | 4.5:1 | PASS | - | text on the marigold tint |
| dark | ink on bg | #F2EBDF / #15120E | 15.76 | 4.5:1 | PASS | - | body text on the page |
| dark | ink on card | #F2EBDF / #1D1914 | 14.75 | 4.5:1 | PASS | - | text in cards, inputs, header |
| dark | ink on sunken | #F2EBDF / #28221B | 13.28 | 4.5:1 | PASS | - | text on hover rows, chips and quiet blocks |
| dark | mute on card | #B6AB98 / #1D1914 | 7.71 | 4.5:1 | PASS | - | secondary text in cards |
| dark | mute on bg | #B6AB98 / #15120E | 8.24 | 4.5:1 | PASS | - | secondary text on the page, section labels (Today's 3) |
| dark | mute on sunken | #B6AB98 / #28221B | 6.94 | 4.5:1 | PASS | - | secondary text on quiet blocks |
| dark | acc-ink on acc | #1F1B16 / #EAA640 | 8.17 | 4.5:1 | PASS | - | primary button label |
| dark | bg on ink | #15120E / #F2EBDF | 15.76 | 4.5:1 | PASS | - | toast |
| dark | ok on ok-bg | #72CF9A / #182B1F | 7.91 | 4.5:1 | PASS | - | Strong / Eligible / Pass tags |
| dark | warn on warn-bg | #F2BD5F / #33270F | 8.50 | 4.5:1 | PASS | - | Possible / Needs your answer tags, unknown chip |
| dark | bad on bad-bg | #F39182 / #3A1D18 | 6.71 | 4.5:1 | PASS | - | Blocked / Fail / Expired tags, ErrorBox |
| dark | ok on card | #72CF9A / #1D1914 | 9.25 | 4.5:1 | PASS | - | Strong fit label, green reason checks, card top edge |
| dark | warn on card | #F2BD5F / #1D1914 | 10.17 | 4.5:1 | PASS | - | Possible fit label, amber reason marks, card top edge |
| dark | bad on card | #F39182 / #1D1914 | 7.64 | 4.5:1 | PASS | - | blocker reason, danger button, card top edge |
| dark | line-strong on card | #7F735F / #1D1914 | 3.76 | 3:1 | PASS | - | input borders, Today's 3 rank numeral (large text) |
| dark | line-strong on bg | #7F735F / #15120E | 4.02 | 3:1 | PASS | - | borders on the page |
| dark | focus on bg | #EAA640 / #15120E | 8.91 | 3:1 | PASS | - | keyboard focus ring on the page |
| dark | focus on card | #EAA640 / #1D1914 | 8.35 | 3:1 | PASS | - | keyboard focus ring in cards |
| dark | chart-1 on card | #F2EBDF / #1D1914 | 14.75 | 3:1 | PASS | - | Lab chart line |
| dark | chart-2 on card | #72CF9A / #1D1914 | 9.25 | 3:1 | PASS | - | Lab chart line |
| dark | chart-3 on card | #F2BD5F / #1D1914 | 10.17 | 3:1 | PASS | - | Lab chart line |
| dark | chart-4 on card | #B6AB98 / #1D1914 | 7.71 | 3:1 | PASS | - | Lab chart line |
| dark | chart-5 on card | #B49CF7 / #1D1914 | 7.52 | 3:1 | PASS | - | Lab chart line |
| dark | chart-6 on card | #5EC8E0 / #1D1914 | 9.00 | 3:1 | PASS | - | Lab chart line |
| dark | chart-7 on card | #F39182 / #1D1914 | 7.64 | 3:1 | PASS | - | Lab chart line |
| dark | chart-8 on card | #EAA640 / #1D1914 | 8.35 | 3:1 | PASS | - | Lab chart line |
| dark | chart-9 on card | #A3AEBD / #1D1914 | 7.78 | 3:1 | PASS | - | Lab chart line |
| dark | chart-1 on tint-1 | #F2EBDF / #322E28 | 11.38 | 3:1 | PASS | - | Profile kind tile icon |
| dark | chart-2 on tint-2 | #72CF9A / #293227 | 7.03 | 3:1 | PASS | - | Profile kind tile icon |
| dark | chart-3 on tint-3 | #F2BD5F / #3B301E | 7.51 | 3:1 | PASS | - | Profile kind tile icon |
| dark | chart-4 on tint-4 | #B6AB98 / #322D26 | 6.02 | 3:1 | PASS | - | Profile kind tile icon |
| dark | chart-5 on tint-5 | #B49CF7 / #322B34 | 5.90 | 3:1 | PASS | - | Profile kind tile icon |
| dark | chart-6 on tint-6 | #5EC8E0 / #263231 | 6.83 | 3:1 | PASS | - | Profile kind tile icon |
| dark | chart-9 on tint-9 | #A3AEBD / #302E2C | 6.02 | 3:1 | PASS | - | Profile kind tile icon |
| dark | ink on tint-acc | #F2EBDF / #4A381E | 9.45 | 4.5:1 | PASS | - | text on the marigold tint |

History: the 2026-12-06 audit (navy palette, light only) fixed three FAILs through tokens (Possible badge,
ErrorBox trace id, Lab chart marigold line); see `docs/ui-audit/2026-12-06.md`.

## Review checklist (one screen)

- [ ] Fits 1366×768 without scrolling to make the decision; one primary action.
- [ ] ≤ 4-5 decision facts visible; ≤ 3-4 primary actions; extras in the ⋯ menu.
- [ ] Every colour has an icon or word next to it (✓ / ? / ✗).
- [ ] `python scripts/contrast_audit.py` shows no FAIL for the colours this screen uses.
- [ ] Base font ≥ 16 px; titles big and bold; labels 1-3 words, first word carries the meaning.
- [ ] Targets ≥ 24×24 px (44 px for main actions); keyboard works with visible focus.
- [ ] Feedback within 0.1 s on clicks; progress shown past 1 s; save state visible.
- [ ] AI suggestions marked as AI; nothing applied silently.
- [ ] Every string in EN and ES.
- [ ] Nielsen pass: status visible, undo, consistent, errors say how to fix them.
- [ ] Screenshots: desktop, laptop (1366×768), mobile, dark mode; tested with a real task.
