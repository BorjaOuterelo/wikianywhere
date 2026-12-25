"""Draw the pictures in the README, once for each theme.

Run `python docs/images/build.py` after a change: a test fails if a picture is out of date.
The colors are Catppuccin Mocha and Latte.
"""

from collections.abc import Callable
from html import escape
from pathlib import Path
from string import Template

HERE = Path(__file__).parent
LOGOS = {  # their own sizes
    "markdown": (208, 128),
    "obsidian": (512, 512),
    "ours": (200, 200),
    "synology": (340, 88.6),
}
WIDTH = 1200
FONT = "system-ui, -apple-system, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"

NAMES = (
    *("base", "mantle", "surface", "line", "muted", "soft", "text"),
    *("mauve", "green", "peach", "blue", "teal"),
)
THEMES = {
    "dark": "1e1e2e 181825 313244 45475a 7f849c a6adc8 cdd6f4 cba6f7 a6e3a1 fab387 89b4fa 94e2d5",
    "light": "eff1f5 e6e9ef dce0e8 bcc0cc 7c7f93 5c5f77 4c4f69 8839ef 40a02b fe640b 1e66f5 179299",
}

NODES = [(0, 0), (-52, -32), (48, -40), (62, 22), (-36, 40), (14, 52), (-70, 12)]
LINKS = [(0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (1, 6), (4, 6), (2, 3), (4, 5)]


def text(x: float, y: float, words: str, size: int = 17, look: str = "text", **more: str) -> str:
    """Return one line of text, centered unless `anchor` says otherwise."""
    anchor, weight = more.get("anchor", "middle"), more.get("weight", "400")
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" class="{look}">{escape(words)}</text>'
    )


def box(x: float, y: float, w: float, h: float, edge: str = "line", fill: str = "mantle") -> str:
    """Return a rounded box."""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" class="f-{fill} s-{edge}"/>'


def arrow(path: str, look: str = "mauve", *, both: bool = False) -> str:
    """Return a moving dashed line with a head at its end, or at both ends."""
    start = f' marker-start="url(#{look})"' if both else ""
    return f'<path d="{path}" class="flow s-{look}"{start} marker-end="url(#{look})"/>'


def graph(x: float, y: float, scale: float = 1) -> str:
    """Return a few linked notes."""
    looks = ["mauve", "blue", "teal", "peach", "green", "blue", "teal"]
    at = [(x + dx * scale, y + dy * scale) for dx, dy in NODES]
    lines = "".join(
        f'<path d="M{at[a][0]:g} {at[a][1]:g}L{at[b][0]:g} {at[b][1]:g}" class="s-muted"/>'
        for a, b in LINKS
    )
    dots = "".join(
        f'<circle cx="{cx:g}" cy="{cy:g}" r="{(11 if i == 0 else 7) * scale:g}" class="f-{look}"/>'
        for i, ((cx, cy), look) in enumerate(zip(at, looks, strict=True))
    )
    return lines + dots


def card(x: float, y: float, title: str, lines: list[str], edge: str, number: str) -> str:
    """Return a numbered step with a title and up to two lines."""
    parts = [
        box(x, y, 250, 190, edge),
        f'<circle cx="{x + 34}" cy="{y + 36}" r="16" class="f-{edge}"/>',
        text(x + 34, y + 42, number, 17, "on", weight="700"),
        text(x + 62, y + 43, title, 21, anchor="start", weight="700"),
    ]
    parts += [
        text(x + 20, y + 146 + 24 * i, line, 16, "soft", anchor="start")
        for i, line in enumerate(lines)
    ]
    return "".join(parts)


def page(x: float, y: float, edge: str = "soft") -> str:
    """Return a small sheet with lines of writing."""
    rows = "".join(
        f'<path d="M{x + 9} {y + 14 + 9 * i}h{w}" class="s-{edge}"/>'
        for i, w in enumerate([24, 18, 24, 12])
    )
    return f'<rect x="{x}" y="{y}" width="42" height="52" rx="5" class="f-surface s-{edge}"/>{rows}'


def logo(name: str, x: float, y: float, height: float) -> str:
    """Return a logo from `logos/`, unchanged except for its place and size.

    If a project has no logo that we may use, write its name.
    """
    w, h = LOGOS[name]
    return (
        f'<svg x="{x}" y="{y}" width="{height * w / h:g}" height="{height}" '
        f'viewBox="0 0 {w} {h}">${{{name}}}</svg>'
    )


def banner() -> tuple[int, str]:
    """Return the name, and every device reaching one wiki."""
    chips = [("Self-hosted", 122), ("Plain Markdown", 158), ("Open source", 128)]
    parts, x = [], 64
    for words, width in chips:
        parts.append(
            f'<rect x="{x}" y="272" width="{width}" height="36" rx="18" class="f-surface"/>'
        )
        parts.append(text(x + width / 2, 295, words, 16, "soft"))
        x += width + 12
    parts += [
        text(62, 158, "wikianywhere", 66, anchor="start", weight="800"),
        text(64, 206, "Your LLM wiki, from every device,", 25, "soft", anchor="start"),
        text(64, 240, "even while your computer is off.", 25, "soft", anchor="start"),
        arrow("M716 190H768", both=True),
        arrow("M982 160C1010 160 1010 122 1036 122", both=True),
        '<path d="M982 236C1010 236 1010 276 1040 276" class="off s-muted"/>',
        '<rect x="640" y="122" width="68" height="132" rx="12" class="f-surface s-soft"/>',
        '<path d="M664 240h20" class="s-soft"/>',
        '<rect x="650" y="142" width="38" height="18" rx="7" class="f-mauve"/>',
        '<rect x="658" y="168" width="40" height="30" rx="7" class="f-line"/>',
        text(674, 284, "phone", 16, "soft"),
        box(776, 98, 200, 184, "mauve"),
        graph(880, 180, 1.12),
        '<circle cx="806" cy="309" r="6" class="f-green pulse"/>',
        text(820, 315, "your server, on", 16, "soft", anchor="start"),
        '<rect x="1044" y="80" width="108" height="78" rx="8" class="f-surface s-soft"/>',
        '<path d="M1044 98h108" class="s-soft"/>',
        '<rect x="1056" y="108" width="50" height="12" rx="5" class="f-mauve"/>',
        '<rect x="1084" y="128" width="56" height="18" rx="5" class="f-line"/>',
        text(1098, 184, "browser", 16, "soft"),
        '<rect x="1048" y="240" width="100" height="64" rx="8" class="f-base s-muted"/>',
        '<path d="M1098 304v14M1076 318h44" class="s-muted"/>',
        '<path d="M1090 263a12 12 0 1 0 16 0M1098 257v14" class="s-muted"/>',
        text(1098, 344, "computer, off", 16, "muted"),
    ]
    return 400, "".join(parts)


def choices(x: float, y: float, width: float, names: list[str]) -> str:
    """Return options that all look alike, because none is better. The last is one's own."""
    parts = [text(x + width / 2, y, "choose one", 15, "soft")]
    for i, name in enumerate(names):
        top = y + 12 + 38 * i
        own = ' stroke-dasharray="5 5"' if i == len(names) - 1 else ""
        parts += [
            f'<rect x="{x}" y="{top}" width="{width}" height="32" rx="9" '
            f'class="f-surface s-line"{own}/>',
            text(x + width / 2, top + 21, name, 15),
        ]
    return "".join(parts)


def connect() -> tuple[int, str]:
    """Return how a Claude app reaches the vault."""
    apps = ["claude.ai", "Phone app", "Desktop app", "Claude Code"]
    parts = [box(30, 56, 210, 256), text(135, 94, "Your apps", 20, weight="700")]
    for i, app in enumerate(apps):
        y = 114 + 46 * i
        parts.append(f'<rect x="50" y="{y}" width="170" height="36" rx="9" class="f-surface"/>')
        parts.append(text(135, y + 24, app, 16))
    parts += [
        arrow("M248 184H302"),
        box(310, 44, 206, 280, "blue"),
        '<path d="M405 74v-7a8 8 0 0 1 16 0v7" class="s-blue"/>',
        '<rect x="400" y="74" width="26" height="20" rx="4" class="f-blue"/>',
        text(413, 122, "Secure connection", 19, weight="700"),
        choices(326, 146, 174, ["Tailscale", "Cloudflare", "Your own proxy"]),
        text(413, 302, "HTTPS + your sign-in", 16, "blue"),
        arrow("M524 184H566"),
        box(576, 24, 598, 322, "mauve", "base"),
        text(875, 62, "Your NAS or server, always on", 20, weight="700"),
        box(600, 84, 162, 200, "mauve"),
        text(681, 118, "wikianywhere", 18, weight="700"),
        text(681, 150, "MCP tools + skills,", 16, "soft"),
        text(681, 172, "search, sign-in", 16, "soft"),
        logo("ours", 641, 190, 80),
        arrow("M768 184H786"),
        box(794, 84, 174, 200, "peach"),
        text(881, 118, "Wiki engine", 18, weight="700"),
        choices(808, 142, 146, ["plain", "claude-obsidian", "Your own"]),
        arrow("M974 184H992"),
        box(1000, 84, 150, 200, "green"),
        text(1075, 118, "Your wiki", 18, weight="700"),
        logo("markdown", 1035, 158, 49),
        text(1075, 250, "Markdown files", 15, "soft"),
        text(706, 323, "Works on", 16, "soft", anchor="end"),
        logo("synology", 726, 301, 32),
        text(868, 323, "and other Docker servers", 16, "soft", anchor="start"),
        arrow("M1075 292V396", "green", both=True),
        box(872, 404, 302, 72),
        logo("obsidian", 886, 419, 42),
        text(1050, 435, "Obsidian on your computer", 17, weight="700"),
        text(1050, 459, "can be off", 16, "soft"),
        text(1060, 376, "file sync", 16, "soft", anchor="end"),
    ]
    return 500, "".join(parts)


def ingest() -> tuple[int, str]:
    """Return how a source becomes linked notes."""
    steps = [
        ("Share", ["An article, a paper or", "your own thoughts"], "blue"),
        ("Keep", ["The original is stored", "and never edited"], "peach"),
        ("Connect", ["Claude writes linked notes", "that cite their source"], "mauve"),
        ("Ask", ["Any app finds the answer", "in your own notes"], "green"),
    ]
    xs = [30, 326, 622, 918]
    parts = [
        card(x, 30, title, lines, look, str(i + 1))
        for i, (x, (title, lines, look)) in enumerate(zip(xs, steps, strict=True))
    ]
    parts += [arrow(f"M{x + 256} 125H{x + 287}") for x in xs[:-1]]
    parts += [
        page(134, 96, "blue"),
        page(430, 96, "peach"),
        '<path d="M482 116v-7a9 9 0 0 1 18 0v7" class="s-peach"/>',
        '<rect x="477" y="116" width="28" height="22" rx="4" class="f-peach"/>',
        graph(752, 117, 0.6),
        '<rect x="978" y="90" width="98" height="24" rx="9" class="f-line"/>',
        '<rect x="1018" y="122" width="100" height="24" rx="9" class="f-green"/>',
    ]
    return 250, "".join(parts)


def change() -> tuple[int, str]:
    """Return how a change is checked before it is written."""
    steps = [
        ("Propose", ["Claude sends the", "complete change"], "blue"),
        ("Preview", ["The server checks it.", "Nothing is written yet."], "mauve"),
        ("Apply", ["Exactly what was previewed,", "all or nothing"], "green"),
    ]
    xs = [30, 326, 622]
    parts = [
        card(x, 30, title, lines, look, str(i + 1))
        for i, (x, (title, lines, look)) in enumerate(zip(xs, steps, strict=True))
    ]
    parts += [arrow(f"M{x + 256} 125H{x + 287}") for x in xs[:-1]]
    parts += [
        page(134, 96, "blue"),
        '<circle cx="446" cy="116" r="19" class="f-surface s-mauve"/>',
        '<path d="M460 130l14 14" class="s-mauve"/>',
        page(712, 96, "green"),
        '<path d="M768 122l10 11 21 -25" class="s-green"/>',
        arrow("M878 90C902 90 894 66 918 66", "green"),
        arrow("M878 160C902 160 894 184 918 184", "peach"),
        box(926, 30, 244, 72, "green"),
        text(944, 61, "Saved", 18, anchor="start", weight="700"),
        text(944, 85, "and logged in the wiki", 16, "soft", anchor="start"),
        box(926, 148, 244, 72, "peach"),
        text(944, 179, "Refused", 18, anchor="start", weight="700"),
        text(944, 203, "if a file changed meanwhile", 16, "soft", anchor="start"),
    ]
    return 250, "".join(parts)


PICTURES: dict[str, Callable[[], tuple[int, str]]] = {
    "banner": banner,
    "connect": connect,
    "ingest": ingest,
    "change": change,
}


def draw(name: str, theme: str) -> str:
    """Return one picture as SVG."""
    height, body = PICTURES[name]()
    body = Template(body).substitute(
        markdown=(HERE / f"logos/markdown-{theme}.svg").read_text("utf-8").strip(),
        obsidian=(HERE / "logos/obsidian.svg").read_text("utf-8").strip(),
        ours=mark(theme),
        synology=(HERE / f"logos/synology-{theme}.svg").read_text("utf-8").strip(),
    )
    colors = dict(zip(NAMES, THEMES[theme].split(), strict=True))
    style = "".join(
        f".f-{key}{{fill:#{value}}}.s-{key}{{stroke:#{value};stroke-width:2.5}}"
        f"text.{key}{{fill:#{value}}}"
        for key, value in colors.items()
    )
    heads = "".join(
        f'<marker id="{key}" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="4.2" '
        f'markerHeight="4.2" orient="auto-start-reverse">'
        f'<path d="M0 0L10 5L0 10z" class="f-{key}"/></marker>'
        for key in ("mauve", "green", "peach")
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" '
        f'width="{WIDTH}" height="{height}" font-family="{FONT}" '
        f'fill="none" stroke-linecap="round">\n'
        f"<style>{style}text.on{{fill:#{colors['base']}}}"
        ".flow{stroke-dasharray:7 7;animation:move 1.2s linear infinite}"
        ".off{stroke-dasharray:2 8}.pulse{animation:pulse 2.4s ease-in-out infinite}"
        "@keyframes move{to{stroke-dashoffset:-14}}@keyframes pulse{50%{opacity:.35}}"
        "@media (prefers-reduced-motion:reduce){.flow,.pulse{animation:none}}</style>\n"
        f"<defs>{heads}</defs>\n"
        f'<rect x="1" y="1" width="{WIDTH - 2}" height="{height - 2}" rx="20" '
        f'class="f-base s-surface"/>\n{body}\n</svg>\n'
    )


def mark(theme: str) -> str:
    """Return our logo: linked notes that spell W and A."""
    colors = dict(zip(NAMES, THEMES[theme].split(), strict=True))
    notes = [(20, 52), (52, 148), (84, 82), (116, 148), (148, 52), (180, 148)]
    dots = "".join(f'<circle cx="{x}" cy="{y}" r="15"/>' for x, y in notes)
    return (
        '<linearGradient id="fade" gradientUnits="userSpaceOnUse" x1="20" y1="52" x2="180" '
        f'y2="148"><stop stop-color="#{colors["mauve"]}"/>'
        f'<stop offset="1" stop-color="#{colors["blue"]}"/></linearGradient>'
        '<path d="M20 52L52 148L84 82L116 148L148 52L180 148M131 118H165" fill="none" '
        'stroke="url(#fade)" stroke-width="11" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<g fill="url(#fade)">{dots}</g>'
    )


def icon() -> str:
    """Return the plugin's square icon: our logo on a dark ground."""
    colors = dict(zip(NAMES, THEMES["dark"].split(), strict=True))
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="1024" height="1024">'
        f'<rect width="200" height="200" fill="#{colors["base"]}"/>'
        f'<g transform="translate(16 16) scale(.84)">{mark("dark")}</g></svg>\n'
    )


def main() -> None:
    """Write every picture. The plugin's PNG icon is made from icon.svg with rsvg-convert."""
    (HERE / "icon.svg").write_text(icon(), encoding="utf-8")
    for name in PICTURES:
        for theme in THEMES:
            (HERE / f"{name}-{theme}.svg").write_text(draw(name, theme), encoding="utf-8")


if __name__ == "__main__":
    main()
