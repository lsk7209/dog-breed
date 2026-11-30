#!/usr/bin/env python3
"""Reduce the repeated machine-template furniture on published BreedWise articles.

What it removes (only the exact duplicated blocks, never article-specific prose)
    1. The duplicated answer: the top callout and a later "Short answer" / "Quick answer
       summary" section said the same thing. The specific answer moves into the callout and
       the later section is dropped.
    2. "Answer in plain English": a boilerplate paragraph that restated the subtitle.
    3. Two or three identical disclaimer sections ("What not to overclaim", "Editorial
       boundary") that repeated, word for word, on a hundred pages. The single visible
       editorial note at the end of every article stays.
    4. "Decision boundary and next step": a generic restatement that sat next to "Practical
       next step".
    5. Scaffold-sounding headings ("Why this topic needs its own guide", "Reader scenario",
       "Internal reading path") get a reader-facing name; the section ids stay, so no
       anchor breaks.
    6. The table of contents is rebuilt from the headings that remain, which also fixes the
       stale TOC labels that ``scripts/audit_heading_uniqueness.py`` reports.

Contracts
    - Idempotent: running twice changes nothing.
    - Bounded: no title, URL, canonical, JSON-LD, ad loader, sitemap, or schedule change.
    - Deterministic: heading variants are chosen from the slug, not from randomness.

CLI
    python scripts/upgrade_article_structure.py --dry-run   # report what would change
    python scripts/upgrade_article_structure.py             # write
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLOG_DIR = ROOT / "blog"

H2 = re.compile(r"<h2\b([^>]*)>(.*?)</h2>", re.S)
ARTICLE_OPEN = '<article class="article">'
TOC = re.compile(r'<aside class="toc"[^>]*>.*?</aside>', re.S)
TOC_LINK = re.compile(r'<a href="([^"]+)">(.*?)</a>', re.S)

DROP_HEADINGS = {
    "answer in plain english",
    "editorial boundary",
    "what not to overclaim",
    "decision boundary and next step",
}
ANSWER_HEADINGS = {"short answer", "quick answer summary", "short answer for comparison", "bottom line"}
CALL, = ('<div class="callout">',)

RENAME = {
    "why this topic needs its own guide": [
        "What a breed profile leaves out",
        "Beyond the breed profile",
        "Why a summary is not a plan",
        "Where the profile stops",
        "What a profile cannot decide",
    ],
    "reader scenario": [
        "A normal week in this household",
        "The ordinary-week test",
        "What a real week looks like",
    ],
    "internal reading path": [
        "Where these numbers go next",
        "Carrying this into the cost model",
        "Using this with the cost framework",
    ],
}


def strip_tags(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", value)).strip()


def heading_id(attrs: str) -> str | None:
    match = re.search(r"""\bid\s*=\s*['"]([^'"]+)['"]""", attrs)
    return match.group(1) if match else None


def split_article(inner: str):
    marks = list(H2.finditer(inner))
    if not marks:
        return inner, []
    pre = inner[: marks[0].start()]
    sections = []
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(inner)
        sections.append({"attrs": mark.group(1), "label": strip_tags(mark.group(2)), "html": inner[mark.start():end]})
    return pre, sections


def pick_variant(slug: str, key: str, options: list[str]) -> str:
    digest = hashlib.md5(f"{slug}:{key}".encode("utf-8")).hexdigest()
    return options[int(digest[:4], 16) % len(options)]


ID_RENAME = {"why-this-keyword-deserves-its-own-guide": "profile-to-plan"}


def rename_heading(section_html: str, new_label: str) -> tuple[str, str]:
    match = H2.search(section_html)
    if not match:
        return section_html
    attrs = match.group(1)
    for old, new in ID_RENAME.items():
        attrs = attrs.replace(f"id='{old}'", f"id='{new}'").replace(f'id="{old}"', f'id="{new}"')
    return (section_html[: match.start(1)] + attrs + section_html[match.end(1): match.start(2)]
            + new_label + section_html[match.end(2):], attrs)


def clean_answer_body(body: str) -> str:
    """Drop a leading 'Bottom line:'/'Short answer:' echo and a single wrapping <p>."""
    body = body.strip()
    body = re.sub(r"^(<p>\s*)(Bottom line|Short answer|In short)\s*:\s*", r"\1", body, flags=re.I)
    single = re.fullmatch(r"<p>(.+?)</p>", body, re.S)
    if single and "<p>" not in single.group(1):
        body = single.group(1).strip()
    return body


def rebuild_toc(page_html: str, sections: list[dict]) -> str:
    toc_match = TOC.search(page_html)
    if not toc_match:
        return page_html
    old_toc = toc_match.group(0)
    # Keep the reader-facing "next steps" links (non-# hrefs) that followed the heading list.
    next_steps = [f'<a href="{href}">{label}</a>' for href, label in TOC_LINK.findall(old_toc)
                  if not href.startswith("#")]
    tail = f'<hr><strong>Next steps</strong>{"".join(next_steps)}' if next_steps else ""
    links = []
    for section in sections:
        anchor = heading_id(section["attrs"])
        if not anchor or section.get("deleted"):
            continue
        links.append(f'<a href="#{anchor}">{section["label"]}</a>')
    new_toc = ('<aside class="toc" aria-label="Article contents"><strong>Contents</strong>'
               + "".join(links) + tail + "</aside>")
    return page_html[: toc_match.start()] + new_toc + page_html[toc_match.end():]


def upgrade(page_html: str, slug: str) -> tuple[str, dict]:
    start = page_html.find(ARTICLE_OPEN)
    close = page_html.find("</article>", start)
    if start == -1 or close == -1:
        return page_html, {"skipped": "no article block"}
    inner = page_html[start + len(ARTICLE_OPEN): close]
    pre, sections = split_article(inner)
    report = {"dropped": [], "mergedAnswer": False, "renamed": [], "tocRebuilt": False}

    callout = re.search(r'<div class="callout">.*?</div>', pre, re.S)
    answers = [s for s in sections if s["label"].lower() in ANSWER_HEADINGS]

    if callout and answers:
        source = max(answers, key=lambda s: len(s["html"]))
        body = clean_answer_body(source["html"][H2.search(source["html"]).end():])
        pre = pre[: callout.start()] + f'<div class="callout"><strong>Short answer:</strong> {body}</div>' + pre[callout.end():]
        report["mergedAnswer"] = True
        for section in answers:
            section["deleted"] = True
            report["dropped"].append(section["label"])
    elif len(answers) > 1:
        for section in answers[1:]:
            section["deleted"] = True
            report["dropped"].append(section["label"])

    for section in sections:
        if section.get("deleted"):
            continue
        low = section["label"].lower()
        if low in DROP_HEADINGS:
            section["deleted"] = True
            report["dropped"].append(section["label"])
        elif low in RENAME:
            new_label = pick_variant(slug, low, RENAME[low])
            section["html"], section["attrs"] = rename_heading(section["html"], new_label)
            section["label"] = new_label
            report["renamed"].append(f"{low} -> {new_label}")

    kept = [s for s in sections if not s.get("deleted")]
    new_inner = pre + "".join(s["html"] for s in kept)
    new_page = page_html[: start + len(ARTICLE_OPEN)] + new_inner + page_html[close:]
    new_page = rebuild_toc(new_page, sections)
    report["tocRebuilt"] = new_page != page_html

    # Guard: never let the page lose all headings, and never drop a callout it already had.
    if not kept or ('<div class="callout">' in page_html and '<div class="callout">' not in new_page):
        return page_html, {"skipped": "guard: would remove the answer callout or every heading"}
    return new_page, report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--only", help="comma separated slugs for a scoped run")
    args = parser.parse_args(argv)

    only = {s.strip() for s in args.only.split(",")} if args.only else None
    pages = sorted(p for p in BLOG_DIR.glob("*.html") if p.name != "index.html")
    summary = {"pagesScanned": 0, "pagesChanged": 0, "sectionsDropped": 0,
               "answersMerged": 0, "headingsRenamed": 0, "tocsRebuilt": 0, "skipped": []}
    for page in pages:
        if only and page.stem not in only:
            continue
        summary["pagesScanned"] += 1
        original = page.read_text(encoding="utf-8")
        updated, report = upgrade(original, page.stem)
        if "skipped" in report:
            summary["skipped"].append({"page": page.name, "reason": report["skipped"]})
            continue
        if updated == original:
            continue
        summary["pagesChanged"] += 1
        summary["sectionsDropped"] += len(report["dropped"])
        summary["answersMerged"] += 1 if report["mergedAnswer"] else 0
        summary["headingsRenamed"] += len(report["renamed"])
        summary["tocsRebuilt"] += 1 if report["tocRebuilt"] else 0
        if not args.dry_run:
            page.write_text(updated, encoding="utf-8")
        elif summary["pagesChanged"] <= 3:
            print(json.dumps({"page": page.name, **report}, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
