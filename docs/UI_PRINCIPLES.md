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

## Contrast audit (2026-12-06)

Tokens from `frontend/src/design/tokens.ts` and `frontend/src/index.css`; pairs found by grepping
`frontend/src` for where each class or token is used. There is no dark mode yet, so only light mode
is audited. Regenerate with `python scripts/contrast_audit.py`.

| Pair | Colours | Ratio | Needs | Result | Proposal (same hue) | Used in |
|---|---|---|---|---|---|---|
| ink on bg | #1B2A41 / #FAF7F2 | 13.51 | 4.5:1 | PASS | - | body text on the page |
| ink on surface | #1B2A41 / #FFFFFF | 14.44 | 4.5:1 | PASS | - | text in cards, inputs, header |
| ink-muted on surface | #4A5568 / #FFFFFF | 7.53 | 4.5:1 | PASS | - | secondary text in cards |
| ink-muted on bg | #4A5568 / #FAF7F2 | 7.04 | 4.5:1 | PASS | - | secondary text and gate Unknown label in the drawer |
| ink on accent | #1B2A41 / #E8A33D | 6.70 | 4.5:1 | PASS | - | primary button label |
| ink on line | #1B2A41 / #E5DED3 | 10.81 | 4.5:1 | PASS | - | pressed feedback button |
| surface on ink | #FFFFFF / #1B2A41 | 14.44 | 4.5:1 | PASS | - | toast |
| white on strong | #FFFFFF / #2E7D5B | 5.00 | 4.5:1 | PASS | - | Strong / Eligible badge (12 px) |
| white on possible | #FFFFFF / #8A5A00 | 5.93 | 4.5:1 | PASS | - | Possible badge (12 px) |
| white on blocked | #FFFFFF / #6B7280 | 4.83 | 4.5:1 | PASS | - | Weak / Blocked badge (12 px) |
| strong on bg | #2E7D5B / #FAF7F2 | 4.68 | 4.5:1 | PASS | - | gate Pass label in the drawer |
| blocked on bg | #6B7280 / #FAF7F2 | 4.52 | 4.5:1 | PASS | - | gate Fail label in the drawer |
| blocked on surface | #6B7280 / #FFFFFF | 4.83 | 4.5:1 | PASS | - | Closed / expired text in cards |
| danger on surface | #B42318 / #FFFFFF | 6.57 | 4.5:1 | PASS | - | danger button, inline error |
| danger on danger/5 on bg | #B42318 / #F6ECE7 | 5.66 | 4.5:1 | PASS | - | ErrorBox alert |
| danger on danger/5 on bg | #B42318 / #F6ECE7 | 5.66 | 4.5:1 | PASS | - | ErrorBox trace id (full opacity since 2026-12-06) |
| accentLine on surface | #CB8318 / #FFFFFF | 3.09 | 3:1 | PASS | - | Lab chart line |
| ink on surface | #1B2A41 / #FFFFFF | 14.44 | 4.5:1 | PASS | - | Lab chart legend text |
| possible on surface | #8A5A00 / #FFFFFF | 5.93 | 3:1 | PASS | - | Lab chart line |
| blocked on surface | #6B7280 / #FFFFFF | 4.83 | 3:1 | PASS | - | Lab chart line |
| violet on surface | #7C3AED / #FFFFFF | 5.70 | 3:1 | PASS | - | Lab chart line |
| cyan on surface | #0E7490 / #FFFFFF | 5.36 | 3:1 | PASS | - | Lab chart line |

**Applied on 2026-12-06** (the three earlier FAILs, fixed through tokens; see `docs/ui-audit/2026-12-06.md`):

- **Possible badge:** `possible` is now `#8A5A00` (was `#B7791F`, 3.64 with white), the labeler's
  amber ink, which leaves room for anti-aliasing at 12 px.
- **ErrorBox trace id:** `opacity-70` removed, so it is plain `text-danger` (was 3.46).
- **Lab chart marigold line:** a new `accentLine` token `#CB8318` is used for the line only (was
  `accent`, 2.16; graphics need 3:1). `accent` stays as the button background with ink text (6.70).
  Legend text is now ink instead of the line colour.
- **Borderline passes:** `blocked` on `bg` (4.52) and `strong` on `bg` (4.68) pass by a hair and
  fail on any tint. If they ever sit on a tinted chip, use the labeler inks: green `#157A42`,
  muted `#565D6E`, red `#B42D2D`.

**Theme "Field notes" (2026-12-07).** The app moved to a warm editorial palette (paper `#F5EFE3`, ink
`#1F1B16`, marigold `#E39B2D`; dark: `#15120E` / `#F2EBDF` / `#EAA640`), flat cards with a border and no shadow,
the fit's colour as a 3 px top edge on job cards, square-cornered status tags, and Fraunces (self-hosted serif)
for page and card titles. Keyboard focus has its own token, `--focus` (`#9A5A00` light, 4.8:1 on the page;
marigold in dark, 8.9:1), because marigold on paper was 2.0:1. The table above predates this; the current values
and ratios are in `frontend/src/design/tokens.ts`.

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
