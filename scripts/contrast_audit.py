"""WCAG 2.x contrast audit of the frontend colour tokens, light and dark.

Usage:
    python scripts/contrast_audit.py

Reads the tokens straight from frontend/src/index.css (the light `:root` block and the dark one under
`prefers-color-scheme: dark`), so it cannot drift from the app. Prints one row per foreground/background pair
the components use, for each theme, with the contrast ratio, the threshold it must meet and PASS/FAIL. For each
FAIL it proposes a replacement hex with the same hue, only darker, that passes. Proposals only: nothing under
frontend/ is changed by this script.

Thresholds (WCAG 2.2):
- 4.5:1 for normal text (SC 1.4.3). Disabled controls (disabled:opacity-50) are exempt and are not listed.
- 3:1 for large text (SC 1.4.3) and for graphics and UI parts such as borders, focus rings and chart lines
  (SC 1.4.11).

Plain Python, no dependencies.
"""

from __future__ import annotations

import colorsys
import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "index.css"
_VAR = re.compile(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\b")


def load_tokens(css: str) -> dict[str, dict[str, str]]:
    """{'light': {...}, 'dark': {...}} from the first `:root {` block and the one inside the dark media query.
    Dark inherits any token it does not redefine (the browser does the same)."""
    light_at = css.index(":root {")
    light_block = css[light_at: css.index("}", light_at)]
    dark_at = css.index(":root {", css.index("prefers-color-scheme: dark"))
    dark_block = css[dark_at: css.index("}", dark_at)]
    light = {k: v.upper() for k, v in _VAR.findall(light_block)}
    dark = {**light, **{k: v.upper() for k, v in _VAR.findall(dark_block)}}
    return {"light": light, "dark": dark}


THEMES = load_tokens(CSS.read_text(encoding="utf-8"))

TEXT = 4.5
GRAPHIC = 3.0


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    """'#1B2A41' -> (27, 42, 65)."""
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    """(27, 42, 65) -> '#1B2A41'."""
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def relative_luminance(color: str) -> float:
    """WCAG relative luminance: linearise each sRGB channel, then weight 0.2126 / 0.7152 / 0.0722."""

    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in hex_to_rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    """(L_lighter + 0.05) / (L_darker + 0.05); 1.0 for equal colours, 21.0 for black on white."""
    a, b = relative_luminance(fg), relative_luminance(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def darken_until(color: str, other: str, target: float) -> str:
    """Lower HLS lightness in 1% steps, keeping hue and saturation, until `color` vs `other` meets `target`."""
    r, g, b = (v / 255 for v in hex_to_rgb(color))
    h, lightness, s = colorsys.rgb_to_hls(r, g, b)
    while lightness > 0:
        candidate = rgb_to_hex(tuple(round(v * 255) for v in colorsys.hls_to_rgb(h, lightness, s)))
        if contrast_ratio(candidate, other) >= target:
            return candidate
        lightness -= 0.01
    return "#000000"


# (foreground, background, threshold, which side to darken for a proposal, where it is used)
PAIRS = [
    ("ink", "bg", TEXT, "fg", "body text on the page"),
    ("ink", "card", TEXT, "fg", "text in cards, inputs, header"),
    ("ink", "sunken", TEXT, "fg", "text on hover rows, chips and quiet blocks"),
    ("mute", "card", TEXT, "fg", "secondary text in cards"),
    ("mute", "bg", TEXT, "fg", "secondary text on the page, section labels (Today's 3)"),
    ("mute", "sunken", TEXT, "fg", "secondary text on quiet blocks"),
    ("acc-ink", "acc", TEXT, "bg", "primary button label"),
    ("bg", "ink", TEXT, "fg", "toast"),
    ("ok", "ok-bg", TEXT, "fg", "Strong / Eligible / Pass tags"),
    ("warn", "warn-bg", TEXT, "fg", "Possible / Needs your answer tags, unknown chip"),
    ("bad", "bad-bg", TEXT, "fg", "Blocked / Fail / Expired tags, ErrorBox"),
    ("ok", "card", TEXT, "fg", "Strong fit label, green reason checks, card top edge"),
    ("warn", "card", TEXT, "fg", "Possible fit label, amber reason marks, card top edge"),
    ("bad", "card", TEXT, "fg", "blocker reason, danger button, card top edge"),
    ("line-strong", "card", GRAPHIC, "fg", "input borders, Today's 3 rank numeral (large text)"),
    ("line-strong", "bg", GRAPHIC, "fg", "borders on the page"),
    ("focus", "bg", GRAPHIC, "fg", "keyboard focus ring on the page"),
    ("focus", "card", GRAPHIC, "fg", "keyboard focus ring in cards"),
    *[(f"chart-{i}", "card", GRAPHIC, "fg", "Lab chart line") for i in range(1, 10)],
    *[(f"chart-{i}", f"tint-{i}", GRAPHIC, "fg", "Profile kind tile icon") for i in (1, 2, 3, 4, 5, 6, 9)],
    ("ink", "tint-acc", TEXT, "fg", "text on the marigold tint"),
]


def audit() -> list[dict]:
    """One dict per theme and pair with the ratio, PASS/FAIL and a proposed hex for failures."""
    rows = []
    for theme, tokens in THEMES.items():
        for fg_name, bg_name, target, side, where in PAIRS:
            fg, bg = tokens[fg_name], tokens[bg_name]
            ratio = contrast_ratio(fg, bg)
            proposal = ""
            if ratio < target:
                if side == "fg":
                    proposal = f"{fg_name} -> {darken_until(fg, bg, target)}"
                else:
                    proposal = f"{bg_name} -> {darken_until(bg, fg, target)}"
            rows.append({
                "theme": theme, "pair": f"{fg_name} on {bg_name}", "fg": fg, "bg": bg, "ratio": ratio,
                "target": target, "result": "PASS" if ratio >= target else "FAIL", "proposal": proposal,
                "where": where,
            })
    return rows


def main() -> None:
    """Print the audit as a Markdown table."""
    print("| Theme | Pair | Colours | Ratio | Needs | Result | Proposal (same hue) | Used in |")
    print("|---|---|---|---|---|---|---|---|")
    for r in audit():
        print(f"| {r['theme']} | {r['pair']} | {r['fg']} / {r['bg']} | {r['ratio']:.2f} | {r['target']:g}:1 | "
              f"{r['result']} | {r['proposal'] or '-'} | {r['where']} |")


if __name__ == "__main__":
    main()
