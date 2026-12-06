"""WCAG 2.x contrast audit of the frontend colour tokens.

Usage:
    python scripts/contrast_audit.py

Prints one row per foreground/background pair that the components actually use
(found by grepping frontend/src for the token and class names), with the contrast
ratio, the threshold it must meet and PASS/FAIL. For each FAIL it proposes a
replacement hex with the same hue, only darker, that passes. Proposals only:
nothing under frontend/ is changed by this script.

Thresholds (WCAG 2.2):
- 4.5:1 for normal text (SC 1.4.3); all text here is 12-16 px, so none counts as large.
  Disabled controls (disabled:opacity-50) are exempt in WCAG and are not listed.
- 3:1 for large text (SC 1.4.3) and for graphics such as chart lines (SC 1.4.11).

Plain Python, no dependencies. The token values are copied from
frontend/src/design/tokens.ts and frontend/src/index.css; update TOKENS if they change.
"""

from __future__ import annotations

import colorsys

TOKENS = {
    "bg": "#FAF7F2",
    "surface": "#FFFFFF",
    "ink": "#1B2A41",
    "ink-muted": "#4A5568",
    "line": "#E5DED3",
    "accent": "#E8A33D",
    "accentLine": "#CB8318",
    "strong": "#2E7D5B",
    "possible": "#8A5A00",
    "blocked": "#6B7280",
    "danger": "#B42318",
    "white": "#FFFFFF",
    # Extra chart line colours in design/tokens.ts chartColors that are not named tokens.
    "violet": "#7C3AED",
    "cyan": "#0E7490",
    "slate": "#334155",
}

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


def blend(top: str, alpha: float, under: str) -> str:
    """Colour seen when `top` at opacity `alpha` sits on `under` (Tailwind's bg-danger/5 = alpha 0.05)."""
    t, u = hex_to_rgb(top), hex_to_rgb(under)
    return rgb_to_hex(tuple(round(alpha * a + (1 - alpha) * b) for a, b in zip(t, u, strict=True)))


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
    ("ink", "surface", TEXT, "fg", "text in cards, inputs, header"),
    ("ink-muted", "surface", TEXT, "fg", "secondary text in cards"),
    ("ink-muted", "bg", TEXT, "fg", "secondary text and gate Unknown label in the drawer"),
    ("ink", "accent", TEXT, "bg", "primary button label"),
    ("ink", "line", TEXT, "fg", "pressed feedback button"),
    ("surface", "ink", TEXT, "fg", "toast"),
    ("white", "strong", TEXT, "bg", "Strong / Eligible badge (12 px)"),
    ("white", "possible", TEXT, "bg", "Possible badge (12 px)"),
    ("white", "blocked", TEXT, "bg", "Weak / Blocked badge (12 px)"),
    ("strong", "bg", TEXT, "fg", "gate Pass label in the drawer"),
    ("blocked", "bg", TEXT, "fg", "gate Fail label in the drawer"),
    ("blocked", "surface", TEXT, "fg", "Closed / expired text in cards"),
    ("danger", "surface", TEXT, "fg", "danger button, inline error"),
    ("danger", "danger/5 on bg", TEXT, "fg", "ErrorBox alert"),
    ("danger", "danger/5 on bg", TEXT, "fg", "ErrorBox trace id (full opacity since 2026-12-06)"),
    ("accentLine", "surface", GRAPHIC, "fg", "Lab chart line"),
    ("ink", "surface", TEXT, "fg", "Lab chart legend text"),
    ("possible", "surface", GRAPHIC, "fg", "Lab chart line"),
    ("blocked", "surface", GRAPHIC, "fg", "Lab chart line"),
    ("violet", "surface", GRAPHIC, "fg", "Lab chart line"),
    ("cyan", "surface", GRAPHIC, "fg", "Lab chart line"),
]


def resolve(name: str) -> str:
    """Token name -> hex. Blended cases: the ErrorBox tint, and 70%-opacity text if a pair uses it."""
    tint = blend(TOKENS["danger"], 0.05, TOKENS["bg"])
    if name == "danger/5 on bg":
        return tint
    if name == "danger/70":
        return blend(TOKENS["danger"], 0.70, tint)
    return TOKENS[name]


def audit() -> list[dict]:
    """One dict per pair with the ratio, PASS/FAIL and a proposed hex for failures."""
    rows = []
    for fg_name, bg_name, target, side, where in PAIRS:
        fg, bg = resolve(fg_name), resolve(bg_name)
        ratio = contrast_ratio(fg, bg)
        proposal = ""
        if ratio < target:
            if side == "fg":
                proposal = f"{fg_name} -> {darken_until(fg, bg, target)}"
            else:
                proposal = f"{bg_name} -> {darken_until(bg, fg, target)}"
        rows.append({
            "pair": f"{fg_name} on {bg_name}", "fg": fg, "bg": bg, "ratio": ratio, "target": target,
            "result": "PASS" if ratio >= target else "FAIL", "proposal": proposal, "where": where,
        })
    return rows


def main() -> None:
    """Print the audit as a Markdown table."""
    print("| Pair | Colours | Ratio | Needs | Result | Proposal (same hue) | Used in |")
    print("|---|---|---|---|---|---|---|")
    for r in audit():
        print(f"| {r['pair']} | {r['fg']} / {r['bg']} | {r['ratio']:.2f} | {r['target']:g}:1 | "
              f"{r['result']} | {r['proposal'] or '-'} | {r['where']} |")


if __name__ == "__main__":
    main()
