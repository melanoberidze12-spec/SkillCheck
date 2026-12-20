"""Generate quizapp/static/quizapp/css/dark.css from style.css.

Every rule that sets a colour gets a dark-theme twin under html[data-theme="dark"]:
light backgrounds become deep tints of the same hue, dark text becomes light, accents stay.
Run again after changing colours in style.css:

    pip install tinycss2
    python scripts/build_dark_css.py
"""
import colorsys
import re
from pathlib import Path

import tinycss2

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "quizapp/static/quizapp/css/style.css"
OUT = ROOT / "quizapp/static/quizapp/css/dark.css"
PREFIX = 'html[data-theme="dark"]'

COLOR_PROPS = {"color", "background", "background-color", "background-image", "border", "border-color",
               "border-top", "border-bottom", "border-left", "border-right", "border-top-color",
               "border-bottom-color", "border-left-color", "border-right-color", "outline", "outline-color",
               "box-shadow", "text-shadow", "fill", "stroke", "accent-color", "caret-color", "--c"}
NAMED = {"white": "#ffffff", "black": "#000000", "#fff": "#ffffff", "#000": "#000000"}
COLOR_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)|\bwhite\b|\bblack\b")


def parse(tok):
    t = NAMED.get(tok.lower(), tok)
    if t.startswith("#"):
        h = t[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return r, g, b, a
    nums = [x.strip() for x in t[t.index("(") + 1:-1].replace("/", ",").split(",")]
    r, g, b = (float(x) / 255 for x in nums[:3])
    a = float(nums[3]) if len(nums) > 3 else 1.0
    return r, g, b, a


def fmt(r, g, b, a):
    to = lambda v: max(0, min(255, round(v * 255)))
    if a >= 0.999:
        return "#%02x%02x%02x" % (to(r), to(g), to(b))
    return f"rgba({to(r)}, {to(g)}, {to(b)}, {round(a, 3)})"


def hls(c):
    h, l, s = colorsys.rgb_to_hls(*c[:3])
    return h, l, s


def mk(h, l, s, a):
    r, g, b = colorsys.hls_to_rgb(h, max(0, min(1, l)), max(0, min(1, s)))
    return fmt(r, g, b, a)


NEUTRAL_HUE = 248 / 360  # the app's purple, for greys


def as_surface(c):
    """Backgrounds and borders: light -> deep tint of the same hue; mid/dark colours stay (buttons, accents)."""
    h, l, s = hls(c)
    a = c[3]
    if a < 0.999 and l > 0.85:          # translucent white overlays (nav, cards)
        return mk(NEUTRAL_HUE, 0.11, 0.25, a)
    if l > 0.80:
        neutral = s < 0.25 or l > 0.97
        depth = (1 - l) / 0.2            # 0 for white .. 1 for l=0.8
        if neutral:
            return mk(NEUTRAL_HUE, 0.12 + 0.07 * depth, 0.22, a)
        return mk(h, 0.15 + 0.08 * depth, min(s, 1) * 0.45, a)
    if l < 0.22:                          # dark buttons/badges: keep, a touch lighter to stand off the page
        return mk(h, max(l, 0.2), s, a)
    return fmt(*c)


def as_border(c):
    h, l, s = hls(c)
    if l > 0.75:
        return mk(NEUTRAL_HUE if s < 0.25 else h, 0.27, 0.25 if s < 0.25 else s * 0.4, c[3])
    return fmt(*c)


def as_text(c):
    h, l, s = hls(c)
    a = c[3]
    if l > 0.85:                          # white text on buttons stays white
        return fmt(*c)
    if s < 0.25:                          # grey/near-black text -> light grey
        return mk(NEUTRAL_HUE, 0.93 - l * 0.55, 0.12, a)
    if l < 0.55:                          # dark coloured text (greens, reds) -> lighter shade
        return mk(h, 0.68, min(1, s * 0.9 + 0.1), a)
    return mk(h, min(0.82, l + 0.08), s, a)


def map_value(prop, value):
    if prop in ("box-shadow", "text-shadow"):
        # keep shadows, but light glows/rings become subtle
        return COLOR_RE.sub(lambda m: (fmt(*parse(m.group()))) if hls(parse(m.group()))[1] < 0.8
                            else as_border(parse(m.group())), value)
    fn = as_text if prop in ("color", "fill", "caret-color") else as_border if prop.startswith(("border", "outline")) else as_surface
    if fn is as_surface and "gradient" in value:
        cols = [hls(parse(m.group())) for m in COLOR_RE.finditer(value)]
        if any(l < 0.8 and s > 0.4 for _, l, s in cols):   # an accent gradient (buttons, badges): keep it
            return value
    if prop == "--c":
        fn = lambda c: fmt(*c)
    return COLOR_RE.sub(lambda m: fn(parse(m.group())), value)


def dark_selector(sel):
    out = []
    for part in sel.split(","):
        p = part.strip()
        if not p:
            continue
        if p in ("html",):
            out.append(PREFIX)
        elif p.startswith("html"):
            out.append(PREFIX + p[4:])
        elif p.startswith("body") or p.startswith(":root"):
            out.append(f"{PREFIX} {p}")
        else:
            out.append(f"{PREFIX} {p}")
    return ", ".join(out)


def convert_rules(rules, indent=""):
    lines = []
    for rule in rules:
        if rule.type == "qualified-rule":
            sel = tinycss2.serialize(rule.prelude).strip()
            decls = tinycss2.parse_declaration_list(rule.content, skip_whitespace=True, skip_comments=True)
            body = []
            for d in decls:
                if d.type != "declaration":
                    continue
                prop = d.lower_name
                if prop not in COLOR_PROPS and not prop.startswith("border") and not prop.startswith("background"):
                    continue
                value = tinycss2.serialize(d.value).strip()
                if not COLOR_RE.search(value):
                    continue
                new = map_value(prop, value)
                if new != value:
                    body.append(f"{prop}: {new}{' !important' if d.important else ''};")
            if body:
                lines.append(f"{indent}{dark_selector(sel)} {{ {' '.join(body)} }}")
        elif rule.type == "at-rule" and rule.lower_at_keyword == "media" and rule.content:
            inner = convert_rules(tinycss2.parse_rule_list(rule.content, skip_whitespace=True, skip_comments=True),
                                  indent + "  ")
            if inner:
                lines.append(f"{indent}@media {tinycss2.serialize(rule.prelude).strip()} {{")
                lines.extend(inner)
                lines.append(f"{indent}}}")
    return lines


HAND_TUNED = """
/* --- Hand-tuned dark details --- */
html[data-theme="dark"] { color-scheme: dark; }
html[data-theme="dark"] body { background: linear-gradient(-45deg, #1b1934, #2a1626, #0f2627, #24210f); background-size: 400% 400%; color: #dcd9ee; }
html[data-theme="dark"] .site-nav { background: rgba(22, 21, 38, .78); border-bottom-color: rgba(143, 136, 255, .16); }
html[data-theme="dark"] .site-nav.scrolled { background: rgba(22, 21, 38, .92); box-shadow: 0 6px 24px rgba(0, 0, 0, .35); }
html[data-theme="dark"] .brand-name, html[data-theme="dark"] h1, html[data-theme="dark"] h2, html[data-theme="dark"] h3, html[data-theme="dark"] h4 { color: #f1effc; }
html[data-theme="dark"] .brand-name b, html[data-theme="dark"] .lp-hl, html[data-theme="dark"] .quiz-focus-area { color: #9d97ff; }
html[data-theme="dark"] .nav-cta { background: #6c63ff; }
html[data-theme="dark"] .nav-cta:hover { background: #8a83ff; }
html[data-theme="dark"] .site-nav .burger span { background: #e8e6f5; }
html[data-theme="dark"] input::placeholder, html[data-theme="dark"] textarea::placeholder { color: #8c89a6; }
html[data-theme="dark"] .site-footer-sep { background: #2c2a45; }
html[data-theme="dark"] .lp-ring > div, html[data-theme="dark"] .score-ring > div { background: #1d1c30; }
html[data-theme="dark"] .error-code { background: linear-gradient(120deg, #8f88ff, #ff8ac0 55%, #5ee6d6); -webkit-background-clip: text; background-clip: text; }
html[data-theme="dark"] img, html[data-theme="dark"] video { color-scheme: normal; }
html[data-theme="dark"] .google-btn { background: #131314; border-color: #8e918f; color: #e3e3e3; }
html[data-theme="dark"] .google-btn:hover { background: #1f1f20; }
.theme-toggle { width: 38px; height: 38px; border-radius: 50%; border: 1px solid rgba(108, 99, 255, .25); background: transparent; color: #4a4a63; cursor: pointer; display: grid; place-items: center; font-size: 1rem; transition: background .2s ease, color .2s ease; flex: none; }
.theme-toggle:hover { background: rgba(108, 99, 255, .1); color: #5148e8; }
html[data-theme="dark"] .theme-toggle { color: #f9cf6b; border-color: rgba(157, 151, 255, .3); }
html[data-theme="dark"] .theme-toggle:hover { background: rgba(157, 151, 255, .12); }
.theme-toggle .fa-sun { display: none; }
html[data-theme="dark"] .theme-toggle .fa-sun { display: inline; }
html[data-theme="dark"] .theme-toggle .fa-moon { display: none; }
"""


def main():
    rules = tinycss2.parse_stylesheet(SRC.read_text(encoding="utf-8"), skip_whitespace=True, skip_comments=True)
    lines = convert_rules(rules)
    OUT.write_text("/* Generated by scripts/build_dark_css.py from style.css. Do not edit by hand:\n"
                   "   change style.css (or HAND_TUNED in the script) and run the script again. */\n"
                   + "\n".join(lines) + "\n" + HAND_TUNED, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(lines)} rules")


if __name__ == "__main__":
    main()
