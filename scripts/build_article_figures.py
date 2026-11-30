#!/usr/bin/env python3
"""Build one small SVG infographic per published BreedWise article and place it in the page.

Why it exists
    AdSense read the blog as a text-only template farm: 240 articles with zero body images and
    the same heading skeleton. Each article now carries a topic-specific SVG figure (cost map,
    decision gates, signal check, evidence ladder, or one-week test) that restates its own
    planning frame in one glance, drawn only from the site's published data and the article's
    own focus keywords. No invented statistics and no stock photography.

Contracts
    - Deterministic: the same page and metadata always produce the same SVG, so re-running the
      generator on an unchanged corpus changes nothing.
    - Idempotent: a page that already carries the figure block is left alone.
    - Bounded: only ``blog/*.html`` bodies and ``assets/figures/*.svg`` are touched. ads.txt,
      sitemap.xml, robots.txt, policy pages, ad loader, canonical, and JSON-LD are not modified.

CLI
    python scripts/build_article_figures.py            # write figures and page blocks
    python scripts/build_article_figures.py --check    # exit 1 if any page lacks a figure
    python scripts/build_article_figures.py --dry-run  # report only
"""

from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOG_DIR = ROOT / "blog"
FIGURE_DIR = ROOT / "assets" / "figures"
SCHEDULE = ROOT / "content-schedule.json"

INK, MUTED, LINE = "#17211d", "#5e6862", "#dce5dd"
FONT = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"
W, H = 720, 400

# Page accent colour -> (accent, tint). Keys are the article's own callout border colours so a
# figure inherits the palette the page already uses.
ACCENTS = {
    "#2f6b54": ("#2f6b54", "#eaf6ef"),
    "#2f5f8f": ("#2f5f8f", "#e8f1f8"),
    "#8b3f34": ("#a8433a", "#fbeeec"),
    "#8a5a12": ("#bd7b2a", "#fff4dd"),
    "#44546a": ("#44546a", "#edf0f4"),
    "#8a3b4a": ("#8a3b4a", "#f8edf0"),
    "#7a4b2a": ("#7a4b2a", "#f7efe8"),
    "#5b4a8a": ("#5b4a8a", "#f0edf8"),
}
DEFAULT_ACCENT = "#2f6b54"
GENERIC_HEADINGS = {
    "answer in plain english", "why this topic needs its own guide", "reader scenario",
    "internal reading path", "short answer", "decision boundary and next step",
    "what not to overclaim", "editorial boundary", "faq", "sources and limits",
    "plain answer", "quick answer summary", "source notes and limits", "next action",
    "practical next step", "what this guide cannot tell you", "where judgment still matters",
    "source ladder", "stop and verify", "turn this into a plan", "reader questions",
    "next steps", "how to use this guide", "bottom line", "what to do next", "decision evidence",
}

CATEGORY_FAMILY = {
    "budget map": "cost", "cost stack": "cost", "budget lens": "cost",
    "first year": "cost", "five year": "cost", "calendar plan": "trial",
    "decision tree": "gates", "decision audit": "gates", "checklist": "gates",
    "owner readiness": "gates", "ownership planning": "gates",
    "risk review": "signals", "mistake audit": "signals",
    "home fit": "signals", "home simulation": "trial",
    "source review": "evidence", "source literacy": "evidence",
    "comparison guide": "evidence", "question list": "evidence", "breed guide": "evidence",
}
FAMILY_DEFAULTS = {
    "cost": ["setup costs", "repeat costs", "the reserve"],
    "gates": ["the routine", "the backup plan", "the written cost"],
    "signals": ["what is documented", "what needs a quote", "what depends on hope"],
    "evidence": ["the claim", "the source", "the local check"],
    "trial": ["what is documented", "what needs a quote", "what still depends on hope"],
}
SLUG_HINTS = (
    ("cost", r"cost|budget|price|fee|expense|afford"),
    ("signals", r"risk|insurance|health|problem|danger|escape|bite"),
    ("evidence", r"source|record|question|proof|compare|review|breed"),
    ("trial", r"week|routine|schedule|calendar|first-|day|month"),
)


def esc(text: str) -> str:
    return html_lib.escape(text, quote=True)


def wrap(text: str, max_chars: int, max_lines: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        cand = (cur + " " + word).strip()
        if len(cand) <= max_chars:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: max_chars - 1].rstrip(" ,.;:") + "\u2026"
    return lines


def tb(x, y, lines, size, fill, weight="normal", lh=None, anchor="start", spacing=None) -> str:
    lh = lh or round(size * 1.34, 1)
    out = []
    for i, line in enumerate(lines):
        extra = f' letter-spacing="{spacing}"' if spacing else ""
        out.append(
            f'<text x="{x}" y="{round(y + i * lh, 1)}" font-family="{FONT}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{extra}>{esc(line)}</text>'
        )
    return "".join(out)


def frame(title: str, kicker: str, accent: str, tint: str, badge=None, badge_sub=None) -> str:
    parts = [
        f'<rect x="0.5" y="0.5" width="719" height="399" rx="12" fill="#ffffff" stroke="{LINE}"/>',
        tb(28, 38, [kicker.upper()], 11, accent, "bold", spacing="1.6"),
        tb(28, 70, wrap(title, 42, 2), 20, INK, "bold", lh=24),
    ]
    if badge:
        parts.append(tb(692, 72, [badge], 24, INK, "bold", anchor="end"))
        if badge_sub:
            parts.append(tb(692, 92, [badge_sub], 11, MUTED, anchor="end"))
    parts.append(f'<line x1="28" y1="128" x2="692" y2="128" stroke="{LINE}"/>')
    return "".join(parts)


def apply_line(y, kws, prefix="Apply it to:  ") -> str:
    return tb(28, y, [prefix + "  ·  ".join(kws[:3])], 11, MUTED)


# ------------------------------------------------------------------- families
def fig_cost(title, kws, accent, tint) -> str:
    p = [frame(title, "Five-year cost map", accent, tint, "$19,800", "default plan")]
    total = 19800
    segs = [("Food and basics", 9600, "$160/mo x 60 months", accent),
            ("Routine care", 5400, "$1,080/yr x 5 years", "#2f5f8f"),
            ("Emergency reserve", 4800, "set aside, not spent", "#bd7b2a")]
    x, usable, gap = 28, 656, 4
    for _name, val, _sub, color in segs:
        w = round(usable * val / total, 1)
        p.append(f'<rect x="{x}" y="150" width="{w}" height="46" rx="3" fill="{color}"/>')
        p.append(tb(x + w / 2, 179, [f"${val:,}"], 15, "#ffffff", "bold", anchor="middle"))
        x += w + gap
    for lx, (name, _val, sub, color) in zip([28, 254, 480], segs):
        p.append(f'<rect x="{lx}" y="214" width="11" height="11" rx="2" fill="{color}"/>')
        p.append(tb(lx + 18, 224, [name], 13, INK, "bold"))
        p.append(tb(lx + 18, 242, [sub], 11, MUTED))
    p.append(tb(28, 282, ["THIS GUIDE REVIEWS"], 10.5, MUTED, "bold", spacing="1.5"))
    for i, kw in enumerate(kws[:3]):
        x = [28, 256, 484][i]
        p.append(f'<rect x="{x}" y="292" width="208" height="66" rx="8" fill="{tint}" stroke="{LINE}"/>')
        p.append(tb(x + 14, 312, [f"{i + 1:02d}"], 10.5, accent, "bold", spacing="1.2"))
        p.append(tb(x + 14, 336, wrap(kw, 26, 2), 13, INK, "bold", lh=16))
    p.append(tb(28, 386, ["BreedWise planning assumptions, not a quote \u2014 the routine and reserve inputs are editable."], 10.5, MUTED))
    return "".join(p)


def fig_gates(title, kws, accent, tint) -> str:
    checks = ["Can you repeat it on a bad week?", "Is a named person or service covering it?",
              "Is the cost backed by a written quote?"]
    p = [frame(title, "Three gates before you commit", accent, tint)]
    for i, (x, check) in enumerate(zip([28, 258, 488], checks)):
        p.append(f'<rect x="{x}" y="148" width="204" height="156" rx="8" fill="#ffffff" stroke="{LINE}"/>')
        p.append(f'<circle cx="{x + 26}" cy="180" r="12" fill="{tint}"/>')
        p.append(tb(x + 26, 184, [str(i + 1)], 12, accent, "bold", anchor="middle"))
        p.append(tb(x + 16, 216, wrap(kws[i] if i < len(kws) else "This check", 24, 2), 13, INK, "bold", lh=16))
        p.append(f'<line x1="{x + 16}" y1="248" x2="{x + 188}" y2="248" stroke="{LINE}"/>')
        p.append(tb(x + 16, 268, wrap(check, 25, 2), 11.5, MUTED, lh=14))
        if i < 2:
            p.append(f'<path d="M{x + 208} 226 l14 0 m-5 -5 l5 5 l-5 5" stroke="{MUTED}" stroke-width="1.5" fill="none"/>')
    p.append(f'<rect x="28" y="318" width="664" height="52" rx="8" fill="{tint}"/>')
    p.append(tb(44, 340, ["All three yes \u2192 run the one-week test before you commit."], 12.5, INK, "bold"))
    p.append(tb(44, 358, ["Any no \u2192 the plan is not ready: fix the gap or compare a smaller ask."], 11.5, MUTED))
    p.append(tb(28, 390, ["A gate is answered with a document, a name, or a number \u2014 not with hope."], 10.5, MUTED))
    return "".join(p)


def fig_signals(title, kws, accent, tint) -> str:
    rows = [("#2f6b54", "Green \u2014 documented and repeatable",
             "A rule, receipt, or routine already exists and survives a busy week."),
            ("#bd7b2a", "Yellow \u2014 needs one more proof",
             "Depends on a quote, policy, record, or a trial you have not run yet."),
            ("#a8433a", "Red \u2014 depends on hope",
             "No owner, no number, no document \u2014 where surprise cost starts.")]
    p = [frame(title, "Signal check", accent, tint)]
    y = 150
    for color, label, sub in rows:
        p.append(f'<rect x="28" y="{y}" width="664" height="64" rx="8" fill="#ffffff" stroke="{LINE}"/>')
        p.append(f'<circle cx="60" cy="{y + 32}" r="12" fill="{color}"/>')
        p.append(tb(88, y + 27, [label], 13, INK, "bold"))
        p.append(tb(88, y + 46, [sub], 11.5, MUTED))
        y += 72
    p.append(apply_line(384, kws))
    return "".join(p)


def fig_evidence(title, kws, accent, tint) -> str:
    steps = [("Breed profile", "vocabulary and limits"),
             ("Written rule or quote", "price, policy, record"),
             ("Professional talk", "specific to this dog"),
             ("Household plan", "owner, time, backup")]
    p = [frame(title, "Evidence ladder", accent, tint)]
    p.append(tb(28, 150, ["Start at the top and stop as soon as the question is answered."], 11, MUTED))
    p.append(tb(692, 150, ["shaded = the rungs this guide works on"], 10.5, MUTED, anchor="end"))
    for i, (label, sub) in enumerate(steps):
        x, y, w = 28 + i * 30, 168 + i * 50, 664 - i * 30
        fill, stroke = (tint, accent) if i < 2 else ("#ffffff", LINE)
        p.append(f'<rect x="{x}" y="{y}" width="{w}" height="46" rx="7" fill="{fill}" stroke="{stroke}"/>')
        p.append(tb(x + 16, y + 28, [f"{i + 1:02d}"], 10.5, accent if i < 2 else MUTED, "bold", spacing="1.2"))
        p.append(tb(x + 46, y + 28, [label], 13, INK, "bold"))
        p.append(tb(x + w - 16, y + 28, [sub], 11, MUTED, anchor="end"))
    p.append(apply_line(386, kws))
    return "".join(p)


def fig_trial(title, kws, accent, tint) -> str:
    """A seven-day trial timeline: three checkpoints on the days they are usually tested."""
    p = [frame(title, "One-week trial", accent, tint)]
    x0, x1, step = 44, 676, 105
    p.append(f'<path d="M{x0} 214 h{x1 - x0}" stroke="{LINE}" stroke-width="2"/>')
    p.append(f'<path d="M{x1} 214 l-9 -4 v8 z" fill="{LINE}"/>')
    for i in range(7):
        x = x0 + i * step
        p.append(f'<circle cx="{x}" cy="214" r="4" fill="{MUTED}"/>')
        p.append(tb(x, 196, [f"Day {i + 1}"], 10, MUTED, anchor="middle"))
    prompts = ["what changed", "who owns it", "cost so far"]
    for i, (kw, prompt) in enumerate(zip(kws[:3], prompts)):
        x = x0 + (i * 2 + 1) * step - 95
        p.append(f'<rect x="{x}" y="238" width="190" height="104" rx="8" fill="{tint}" stroke="{LINE}"/>')
        p.append(f'<circle cx="{x + 24}" cy="262" r="11" fill="{accent}"/>')
        p.append(tb(x + 24, 266, [str(i + 1)], 11, "#ffffff", "bold", anchor="middle"))
        p.append(tb(x + 44, 266, wrap(kw, 19, 2), 12.5, INK, "bold", lh=15))
        p.append(tb(x + 16, 306, ["record: " + prompt], 11, MUTED))
        p.append(f'<path d="M{x + 95} 238 v-16" stroke="{LINE}"/>')
    p.append(tb(28, 372, ["Run the trial in a normal week, not a perfect one — a plan that only works on a quiet week is not a plan."], 10.5, MUTED))
    p.append(tb(28, 390, ["Checkpoint 1 sits on day 2, checkpoint 2 on day 4, checkpoint 3 on day 6."], 10.5, MUTED))
    return "".join(p)


FAMILIES = {"cost": fig_cost, "gates": fig_gates, "signals": fig_signals,
            "evidence": fig_evidence, "trial": fig_trial}


# -------------------------------------------------------------- page metadata
def strip_tags(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", value)).strip()


SMALL_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on",
               "or", "per", "the", "to", "vs", "with"}


def titlecase(text: str) -> str:
    words = text.split()
    out = []
    for i, word in enumerate(words):
        low = word.lower()
        if i not in (0, len(words) - 1) and low in SMALL_WORDS:
            out.append(low)
        elif word.isupper() and len(word) > 1:
            out.append(word)
        else:
            out.append(word[:1].upper() + word[1:])
    return " ".join(out)


def load_schedule() -> dict[str, dict]:
    if not SCHEDULE.exists():
        return {}
    try:
        items = json.loads(SCHEDULE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return {item.get("slug"): item for item in items if isinstance(item, dict) and item.get("slug")}


def page_meta(page_html: str, slug: str, schedule: dict[str, dict]) -> dict:
    h1_match = re.search(r"<h1[^>]*>(.*?)</h1>", page_html, re.S)
    h1 = strip_tags(h1_match.group(1)) if h1_match else slug.replace("-", " ")
    topic_match = re.search(r"<span>Planning topic:\s*([^<]+)</span>", page_html)
    focus_match = re.search(r"<span>Decision focus:\s*([^<]+)</span>", page_html)
    accent_match = re.search(r"\.callout\{border-left-color:(#[0-9a-fA-F]{6})", page_html)
    record = schedule.get(slug, {})

    title = (record.get("main_keyword") or "").strip()
    if title:
        title = titlecase(title)
    elif topic_match:
        title = titlecase(topic_match.group(1).strip())
    else:
        title = h1 or slug.replace("-", " ")
    if len(title) > 66:
        title = title[:65].rstrip(" ,.;:") + "\u2026"

    keywords: list[str] = []
    if focus_match:
        keywords = [part.strip() for part in focus_match.group(1).split(",") if part.strip()]
    if len(keywords) < 3 and record.get("expanded_keywords"):
        keywords += [part.strip() for part in record["expanded_keywords"].split(",") if part.strip()]
    category = (record.get("category") or "").strip().lower()

    family = CATEGORY_FAMILY.get(category)
    if not family:
        for name, pattern in SLUG_HINTS:
            if re.search(pattern, slug):
                family = name
                break
    family = family or "gates"
    if len(keywords) < 3:
        headings = [strip_tags(m.group(1)) for m in re.finditer(r"<h2[^>]*>(.*?)</h2>", page_html, re.S)]
        for heading in headings:
            low = heading.lower()
            if low in GENERIC_HEADINGS or len(heading) > 32 or len(heading) < 6:
                continue
            candidate = heading[0].lower() + heading[1:]
            if candidate not in keywords:
                keywords.append(candidate)
            if len(keywords) == 3:
                break
    if len(keywords) < 3:
        keywords += FAMILY_DEFAULTS[family]
    keywords = [kw[:34] for kw in keywords[:3]]

    accent_hex = accent_match.group(1).lower() if accent_match else DEFAULT_ACCENT
    accent, tint = ACCENTS.get(accent_hex, ACCENTS[DEFAULT_ACCENT])
    return {"title": title, "keywords": keywords, "family": family,
            "accent": accent, "tint": tint, "category": category}


CAPTIONS = {
    "cost": "How the BreedWise five-year defaults split routine spending from the reserve you keep unspent, "
            "and the three items this guide prices.",
    "gates": "The three questions that decide the commitment. Each one has to be answerable with a document, "
             "a name, or a number before money moves.",
    "signals": "A quick read of what is already documented, what still needs a quote or written rule, "
               "and what is currently resting on hope.",
    "evidence": "Where each kind of answer comes from. This guide stays on the first two rungs; local money and "
                "health answers need the top two.",
    "trial": "A seven-day trial with three checkpoints, so the routine is tested in a normal week instead of "
             "only imagined.",
}


def render_svg(meta: dict) -> str:
    body = FAMILIES[meta["family"]](meta["title"], meta["keywords"], meta["accent"], meta["tint"])
    label = f"{meta['title']} \u2014 {meta['family']} planning figure"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'role="img" aria-labelledby="fig-title"><title id="fig-title">{esc(label)}</title>{body}</svg>'
    )


def figure_block(slug: str, meta: dict) -> str:
    alt = (f"{meta['title']} planning figure: "
           + ", ".join(meta["keywords"]) + ".")
    return (
        f'<figure class="post-figure">'
        f'<img src="../assets/figures/{slug}.svg" width="{W}" height="{H}" loading="lazy" '
        f'decoding="async" alt="{esc(alt)}">'
        f'<figcaption>{esc(CAPTIONS[meta["family"]])}</figcaption>'
        f'</figure>'
    )


# ------------------------------------------------------------------ injection
FIGURE_MARK = 'class="post-figure"'
FIGURE_BLOCK = re.compile(r'<figure class="post-figure">.*?</figure>', re.S)


def insert_figure(page_html: str, block: str) -> str:
    """Place the figure after the opening answer block, before the first H2."""
    article_start = page_html.find('<article class="article">')
    if article_start == -1:
        return page_html
    body_start = article_start + len('<article class="article">')
    first_h2 = page_html.find("<h2", body_start)
    if first_h2 == -1:
        return page_html
    return page_html[:first_h2] + block + page_html[first_h2:]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report pages without a figure and exit 1")
    parser.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    parser.add_argument("--refresh-figures", action="store_true",
                        help="regenerate SVG files for pages that already carry the figure block")
    args = parser.parse_args(argv)

    schedule = load_schedule()
    pages = sorted(p for p in BLOG_DIR.glob("*.html") if p.name != "index.html")
    written_svg = changed_pages = 0
    missing = []
    for page in pages:
        slug = page.stem
        page_html = page.read_text(encoding="utf-8")
        meta = page_meta(page_html, slug, schedule)
        if FIGURE_MARK in page_html:
            if args.refresh_figures and not args.check and not args.dry_run:
                FIGURE_DIR.mkdir(parents=True, exist_ok=True)
                svg_path = FIGURE_DIR / f"{slug}.svg"
                svg = render_svg(meta)
                if not svg_path.exists() or svg_path.read_text(encoding="utf-8") != svg:
                    svg_path.write_text(svg, encoding="utf-8")
                    written_svg += 1
                fresh_block = figure_block(slug, meta)
                refreshed = FIGURE_BLOCK.sub(lambda _m: fresh_block, page_html, count=1)
                if refreshed != page_html:
                    page.write_text(refreshed, encoding="utf-8")
                    changed_pages += 1
            continue
        block = figure_block(slug, meta)
        svg = render_svg(meta)
        if args.check:
            missing.append(page.name)
            continue
        if not args.dry_run:
            FIGURE_DIR.mkdir(parents=True, exist_ok=True)
            svg_path = FIGURE_DIR / f"{slug}.svg"
            if not svg_path.exists() or svg_path.read_text(encoding="utf-8") != svg:
                svg_path.write_text(svg, encoding="utf-8")
                written_svg += 1
            page.write_text(insert_figure(page_html, block), encoding="utf-8")
        changed_pages += 1

    if args.check:
        print(json.dumps({"pages": len(pages), "missingFigure": missing}, indent=2))
        return 1 if missing else 0
    print(json.dumps({"pagesScanned": len(pages), "pagesUpdated": changed_pages,
                      "figuresWritten": written_svg, "dryRun": args.dry_run}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
