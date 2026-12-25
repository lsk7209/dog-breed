from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
import json
import math
import os
import re
import urllib.request
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import site_metadata  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://dogbreedcost.com"
COST_DIR = ROOT / "cost"
DATA_DIR = ROOT / "data"
KST = timezone(timedelta(hours=9))

ADSENSE_LOADER = (
    '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?'
    'client=ca-pub-7865675606131621" crossorigin="anonymous"></script>'
)
GA4_TAG = (
    '<script async src="https://www.googletagmanager.com/gtag/js?id=G-5FZSHME54N"></script>'
    '<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}'
    "gtag('js',new Date());gtag('config','G-5FZSHME54N');</script>"
)
FEED_LINK = '<link rel="alternate" type="application/rss+xml" title="BreedWise RSS" href="https://dogbreedcost.com/feed.xml">'
VERIFICATION_TAGS = (
    '<meta name="google-site-verification" content="33-RSHdhGx_IC-b1_fpFOHyr-s0P35VSCOwIOFy6UAE">'
    '<meta name="naver-site-verification" content="d0084eb5ece035b3d7de4936181ae0dd92022175">'
)
FLEET_LOADER = '<script defer src="https://dashboard.item79.com/fleet-widget.js" data-affiliate-fleet-bootstrap></script>'
HEAD_TAGS = ADSENSE_LOADER + GA4_TAG + FEED_LINK + VERIFICATION_TAGS + FLEET_LOADER

SERIES = {
    "pet-food-inflation": {
        "series_id": "CUUR0000SS61031",
        "title": "Pet Food Inflation Index",
        "headline": "Pet Food Inflation Index for Dog Owners",
        "description": "Track BLS CPI changes for pet food and treats, with practical dog ownership budgeting notes.",
        "intent": "dog food budget planning",
        "owner_note": "Food is a recurring cost, so even modest CPI movement compounds when a household feeds a medium or large dog every month.",
        "breed_examples": [
            "Large and giant breeds make this signal more important because the monthly food base is already high.",
            "Food-motivated breeds such as Labrador Retrievers also need portion discipline, not only a larger food line item.",
            "Sensitive-stomach diets, prescription diets, and brand changes should be discussed with a veterinarian instead of inferred from CPI.",
        ],
        "questions": [
            "What adult weight range is realistic for the dog, not just the puppy?",
            "How many cups or calories does the current food plan require each day?",
            "Can the household absorb a 12-month food cost increase without reducing preventive care?",
        ],
    },
    "pet-supplies-inflation": {
        "series_id": "CUUR0000SS61032",
        "title": "Pet Supplies Inflation Index",
        "headline": "Pet Supplies Inflation Index for Dog Setup Costs",
        "description": "Track BLS CPI changes for pets, pet supplies, and accessories, with setup-budget notes for dog owners.",
        "intent": "dog supplies budget planning",
        "owner_note": "Supply inflation matters most in the first year, when owners buy crates, beds, leashes, grooming tools, gates, bowls, and replacement equipment.",
        "breed_examples": [
            "Puppies and rescue dogs often need extra setup spending because the owner is still learning what the dog destroys, ignores, or outgrows.",
            "Strong chewers, giant breeds, and escape-prone dogs can turn inexpensive gear into repeat purchases.",
            "Apartment owners should treat gates, crates, cleaning tools, and noise-management supplies as part of the real setup cost.",
        ],
        "questions": [
            "Which supplies are one-time purchases, and which are likely to be replaced every few months?",
            "Does the breed or individual dog need sturdier gear than the cheapest starter kit?",
            "Will the home need gates, ramps, traction mats, or crate upgrades before the dog is fully settled?",
        ],
    },
    "pet-services-inflation": {
        "series_id": "CUUR0000SS62053",
        "title": "Pet Services Inflation Index",
        "headline": "Pet Services Inflation Index for Dog Care Budgets",
        "description": "Track BLS CPI changes for pet services, with planning notes for grooming, boarding, walking, and care support.",
        "intent": "dog service cost planning",
        "owner_note": "Service inflation can affect owners who rely on grooming, boarding, daycare, walkers, or paid backup care during travel and schedule changes.",
        "breed_examples": [
            "Grooming-intensive breeds can feel affordable at adoption and then become service-heavy because coat care repeats on a calendar.",
            "High-energy dogs may need walkers, daycare, training classes, or sport outlets when the owner schedule is not enough.",
            "Brachycephalic, senior, giant, anxious, or medication-dependent dogs may need more careful boarding and sitter screening.",
        ],
        "questions": [
            "Which services are optional convenience, and which are required for this dog's health, coat, or behavior?",
            "What happens during travel, illness, long workdays, or a family emergency?",
            "Can the household pay for professional help before a behavior or grooming problem becomes harder to fix?",
        ],
    },
}


def read_key() -> str:
    key = os.environ.get("BLS_API_KEY", "").strip()
    key_file = Path("D:/env/bls_api_key.txt")
    if not key and key_file.exists():
        key = key_file.read_text(encoding="ascii").strip()
    if not key:
        raise RuntimeError("BLS_API_KEY is missing. Set it in the environment or D:/env/bls_api_key.txt.")
    return key


def fetch_bls() -> dict[str, object]:
    key = read_key()
    now = datetime.now(KST)
    payload = {
        "seriesid": [item["series_id"] for item in SERIES.values()],
        "startyear": str(now.year - 3),
        "endyear": str(now.year),
        "catalog": True,
        "calculations": True,
        "registrationkey": key,
    }
    request = urllib.request.Request(
        "https://api.bls.gov/publicAPI/v2/timeseries/data/",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))
    if result.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError(f"BLS request failed: {result.get('message')}")
    return result


MONTH_PERIOD = re.compile(r"^M(0[1-9]|1[0-2])$")
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]


class BLSDataError(RuntimeError):
    """Raised when BLS data is unusable; callers must keep the last good snapshot."""


def parse_monthly_rows(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Keep only valid monthly observations (M01-M12, positive finite value), newest first.

    M13 (annual average) and non-numeric values such as "-" are dropped rather than being
    mixed into monthly history. Duplicate year/month rows keep the first occurrence.
    """
    seen: set[tuple[int, int]] = set()
    parsed: list[dict[str, object]] = []
    for row in rows or []:
        period = str(row.get("period", ""))
        if not MONTH_PERIOD.match(period):
            continue
        try:
            year = int(str(row.get("year")))
            value = float(str(row.get("value")))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value) or value <= 0:
            continue
        month = int(period[1:])
        if (year, month) in seen:
            continue
        seen.add((year, month))
        parsed.append({"row": row, "year": year, "month": month, "value": value})
    parsed.sort(key=lambda item: (item["year"], item["month"]), reverse=True)
    return parsed


def footnote_texts(row: dict[str, object]) -> list[str]:
    notes = []
    for note in row.get("footnotes") or []:
        if isinstance(note, dict) and note.get("text"):
            notes.append(str(note["text"]))
    return notes


def missing_months(parsed: list[dict[str, object]]) -> list[str]:
    """Calendar months absent between the oldest and newest returned observation."""
    if len(parsed) < 2:
        return []
    present = {(item["year"], item["month"]) for item in parsed}
    newest, oldest = parsed[0], parsed[-1]
    gaps = []
    year, month = oldest["year"], oldest["month"]
    while (year, month) < (newest["year"], newest["month"]):
        if (year, month) not in present:
            gaps.append(f"{MONTH_NAMES[month - 1]} {year}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return gaps


def normalize_series(slug: str, series: dict[str, object]) -> dict[str, object]:
    parsed = parse_monthly_rows(series.get("data", []))
    if not parsed:
        raise BLSDataError(f"{slug}: no valid monthly observations")
    latest = parsed[0]
    previous_year = next(
        (item for item in parsed if item["year"] == latest["year"] - 1 and item["month"] == latest["month"]),
        None,
    )
    yoy = None if previous_year is None else (latest["value"] / previous_year["value"] - 1) * 100
    row = latest["row"]
    return {
        **SERIES[slug],
        "catalog": series.get("catalog", {}),
        "status": "available",
        "latest": {
            "year": str(latest["year"]),
            "period": MONTH_NAMES[latest["month"] - 1],
            "period_code": f"M{latest['month']:02d}",
            "value": str(row.get("value")),
            "pct_changes": (row.get("calculations") or {}).get("pct_changes", {}),
            "year_over_year_same_month": None if yoy is None else round(yoy, 1),
            "footnotes": footnote_texts(row),
        },
        "history": [
            {
                "year": str(item["year"]),
                "period": MONTH_NAMES[item["month"] - 1],
                "period_code": f"M{item['month']:02d}",
                "value": str(item["row"].get("value")),
                "footnotes": footnote_texts(item["row"]),
            }
            for item in parsed[:14]
        ],
        "missing_months": missing_months(parsed[:14]),
    }


def normalize_data(raw: dict[str, object], previous: dict[str, object] | None = None) -> dict[str, object]:
    """Normalize a BLS response. Missing series fall back to the previous good page.

    Raises BLSDataError when no expected series is usable, so an empty hub is never written.
    """
    by_id = {item["series_id"]: slug for slug, item in SERIES.items()}
    previous_pages = (previous or {}).get("pages", {}) if isinstance(previous, dict) else {}
    results = raw.get("Results") if isinstance(raw, dict) else None
    series_list = results.get("series", []) if isinstance(results, dict) else []
    pages: dict[str, object] = {}
    errors: dict[str, str] = {}
    for series in series_list or []:
        slug = by_id.get(series.get("seriesID"))
        if not slug or slug in pages:
            continue
        try:
            pages[slug] = normalize_series(slug, series)
        except BLSDataError as error:
            errors[slug] = str(error)
    fresh = [slug for slug in SERIES if slug in pages]
    if not fresh:
        detail = "; ".join(errors.values()) or "no expected series returned"
        raise BLSDataError(f"BLS response has no usable series ({detail})")
    for slug in SERIES:
        if slug in pages:
            continue
        reason = errors.get(slug, "series not returned by the API")
        if slug in previous_pages:
            pages[slug] = {**previous_pages[slug], "status": "stale", "status_reason": reason}
        else:
            errors.setdefault(slug, reason)
    ordered = {slug: pages[slug] for slug in SERIES if slug in pages}
    status = "complete" if len(fresh) == len(SERIES) else "partial"
    missing = [slug for slug in SERIES if slug not in fresh]
    updated = datetime.now(KST).date().isoformat()
    # Re-running with unchanged source data keeps the previous update date (no fake freshness).
    if isinstance(previous, dict) and previous.get("pages") == ordered and previous.get("updated"):
        updated = previous["updated"]
    dataset = {"updated": updated, "source": "BLS Public Data API v2", "status": status, "pages": ordered}
    if missing:
        dataset["missing_series"] = missing
    return dataset


def validate_dataset(dataset: dict[str, object]) -> None:
    pages = dataset.get("pages")
    if not isinstance(pages, dict) or not pages:
        raise BLSDataError("BLS dataset has no pages")
    for slug, page in pages.items():
        if slug not in SERIES:
            raise BLSDataError(f"unexpected BLS page {slug}")
        latest = page.get("latest") or {}
        try:
            value = float(str(latest.get("value")))
        except ValueError:
            raise BLSDataError(f"{slug}: latest value is not numeric") from None
        if not math.isfinite(value) or value <= 0:
            raise BLSDataError(f"{slug}: latest value is not a positive index")
        if not page.get("history"):
            raise BLSDataError(f"{slug}: empty history")


def period_label(page: dict[str, object]) -> str:
    latest = page["latest"]
    return f"{latest['period']} {latest['year']}"


def pct_text(page: dict[str, object], key: str) -> str:
    value = page["latest"].get("pct_changes", {}).get(key)
    return "not available" if value in (None, "") else f"{float(value):.1f}%"


def page_head(title: str, description: str, canonical: str, kind: str = "article") -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><meta name=\"description\" content=\"{escape(description)}\">"
        '<link rel="stylesheet" href="../assets/site.css">'
        f'<link rel="canonical" href="{canonical}"><meta name="robots" content="index,follow">'
        f'<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(description)}">'
        f'<meta property="og:type" content="{kind}"><meta name="twitter:card" content="summary_large_image"><meta property="og:image" content="{BASE_URL}/assets/og-breedwise.jpg"><meta name="twitter:image" content="{BASE_URL}/assets/og-breedwise.jpg"><meta name="theme-color" content="#2f6b54">'
        f"{HEAD_TAGS}</head>"
    )


def nav(prefix: str = "../") -> str:
    return (
        '<body><header class="topbar"><nav class="nav" aria-label="Primary">'
        f'<a class="brand" href="{prefix}index.html"><span class="mark" aria-hidden="true"></span><span>BreedWise</span></a>'
        '<div class="navlinks">'
        f'<a href="{prefix}blog/index.html">Blog</a><a href="{prefix}cost/index.html">Cost Data</a><a href="{prefix}outdoor-risk/index.html">Outdoor Risk</a>'
        f'<a href="{prefix}methodology/index.html">Methodology</a><a href="{prefix}about/index.html">About</a>'
        f'<a href="{prefix}contact/index.html">Contact</a><a href="{prefix}privacy-policy/index.html">Privacy</a>'
        f'<a href="{prefix}disclosures/index.html">Disclosures</a></div></nav></header>'
    )


def footer(prefix: str = "../") -> str:
    return (
        '<footer class="footer"><div class="wrap"><span>&copy; 2026 BreedWise. Informational planning content only.</span>'
        f'<span><a href="{prefix}terms/index.html">Terms</a> &middot; <a href="{prefix}privacy-policy/index.html">Privacy Policy</a> &middot; '
        f'<a href="{prefix}disclosures/index.html">Disclosures</a> &middot; <a href="{prefix}contact/index.html">Contact</a></span></div></footer></body></html>'
    )


CALCULATOR_CARD = (
    '<a class="blog-card" href="calculator/index.html"><span class="tag">Calculator</span><h2>Dog Ownership Cost Calculator</h2>'
    '<p>Total your own monthly and first-year dog costs, then stress-test the next three years against the same BLS series.</p>'
    '<span class="read-more">Open calculator</span></a>'
)
CALCULATOR_SERIES = {"food": "pet-food-inflation", "supplies": "pet-supplies-inflation", "services": "pet-services-inflation"}


def year_earlier_value(page: dict[str, object]) -> tuple[int, str, float]:
    """The reading 12 months before the latest one, from the history or the API's own 12-month change."""
    latest = page["latest"]
    year = int(latest["year"]) - 1
    for row in page["history"]:
        if int(row["year"]) == year and row["period"] == latest["period"]:
            return year, latest["period"], float(row["value"])
    change = float(latest["pct_changes"]["12"])
    return year, latest["period"], round(float(latest["value"]) / (1 + change / 100), 3)


def refresh_calculator_cpi(html: str, dataset: dict[str, object]) -> str:
    """Keep the calculator's embedded CPI readings equal to the saved BLS snapshot."""
    lines = []
    for key, slug in CALCULATOR_SERIES.items():
        page = dataset["pages"][slug]
        latest = page["latest"]
        prior_year, prior_month, prior_value = year_earlier_value(page)
        item = page["catalog"].get("item", page["title"])
        lines.append(
            f'    {key}: {{id:{json.dumps(page["series_id"])}, item:{json.dumps(item)}, '
            f'latest:{{y:{int(latest["year"])}, m:{json.dumps(latest["period"])}, v:{float(latest["value"])}}}, '
            f'prior:{{y:{prior_year}, m:{json.dumps(prior_month)}, v:{prior_value}}}}}'
        )
    block = "var CPI = {\n" + ",\n".join(lines) + "\n  };"
    updated, found = re.subn(r"var CPI = \{.*?\n  \};", lambda _: block, html, count=1, flags=re.S)
    if not found:
        raise BLSDataError("calculator CPI block not found")
    return updated


def render_index(dataset: dict[str, object]) -> str:
    cards = []
    for slug, page in dataset["pages"].items():
        cards.append(
            f'<a class="blog-card" href="{slug}.html"><span class="tag">BLS CPI</span>'
            f"<h2>{escape(page['headline'])}</h2>"
            f"<p>{escape(page['description'])}</p><span class=\"read-more\">Read data note</span></a>"
        )
    description = "BreedWise public-data cost hub using BLS CPI series for pet food, pet supplies, and pet services."
    return (
        page_head("Dog Cost Data Hub | BLS pet CPI indicators", description, f"{BASE_URL}/cost/", "website")
        + nav("../")
        + f'<main><section class="pagehead"><div class="wrap"><p class="kicker">Public Data Cost Hub</p><h1>Dog cost planning with BLS pet CPI indicators.</h1>'
        + f'<p class="lead">{escape(description)} Updated {escape(dataset["updated"])} from the BLS Public Data API.</p></div></section>'
        + '<section class="wrap" style="padding:46px 0"><div class="blog-grid">'
        + "\n".join(cards)
        + CALCULATOR_CARD
        + '</div><div class="note" style="margin-top:28px"><strong>How to use this:</strong> CPI movement is not a personal quote. Use it to pressure-test recurring dog budgets, then confirm local prices with veterinarians, groomers, stores, trainers, and boarding providers.</div><article class="article" style="margin-top:38px"><h2>What this hub measures</h2><p>This hub groups three published U.S. Bureau of Labor Statistics Consumer Price Index series: pet food and treats, purchases of pets and pet supplies or accessories, and pet services. Each data note identifies its series ID, latest reported period, index value, and change calculations returned with that series. The pages are built from the BLS Public Data API rather than store listings or a private price survey.</p><p>An index is useful for seeing direction and change across a defined national series. It is not a dollar quote, local price list, forecast, or statement about what one dog will cost. The BLS catalogue describes these series as U.S. city average and not seasonally adjusted. A household should not convert an index level into a monthly bill or assume that it represents a nearby clinic, groomer, boarding provider, trainer, retailer, shelter, or breeder.</p><h2>How to read a data note</h2><ol><li>Start with the category that matches the decision: food for recurring feeding, supplies for setup and replacement gear, or services for support such as grooming, boarding, walking, and care assistance.</li><li>Check the reported period before using the number. The site shows the date recorded in the saved public-data snapshot; it is not a live quote.</li><li>Use the 12-month change as a budget stress test, then write down the local price evidence that would actually determine the household plan.</li><li>Keep separate lines for routine expenses, setup purchases, and an uncertainty reserve. A national CPI series cannot decide whether a particular service is necessary for a particular dog.</li></ol><h2>What to verify locally</h2><p>Collect the local facts that the public index cannot supply: food format and amount, replacement timing for crates or safety gear, grooming or boarding policies, availability of backup care, and any written rule that affects the household. For health, diet, medication, or treatment questions, use the relevant qualified professional rather than inferring an answer from CPI movement.</p><h2>Source and update record</h2><p>The underlying series are retrieved through the <a href="https://api.bls.gov/publicAPI/v2/timeseries/data/" rel="nofollow noopener">BLS Public Data API v2</a>. For definitions and release context, consult the <a href="https://www.bls.gov/cpi/" rel="nofollow noopener">BLS CPI program</a> and <a href="https://www.bls.gov/developers/api_signature_v2.htm" rel="nofollow noopener">API documentation</a>. BreedWise records the snapshot update date above each hub and data-note page. If a source changes, a series becomes unavailable, or a page overstates what the series supports, send the URL and source detail through <a href="../contact/index.html">Corrections</a>.</p><h2>Reading categories together</h2><p>Food, supplies, and services are separate series, not a breed score. Use them to ask whether the recurring food plan has room to move, whether setup assumes unrealistically cheap replacement gear, and whether a schedule depends on paid support. Compare like with like: the same series, reported period, and change window. Avoid comparing an index value from one category with a cash price from another.</p><h2>Editorial boundary</h2><p>BreedWise publishes educational planning material. This hub does not diagnose pets, recommend treatment, rank insurers, promise affordability, or decide whether a household should acquire a dog. Read the <a href="../methodology/index.html">methodology</a> for source, local-record, and professional-question boundaries.</p></article></section></main>'
        + footer("../")
    )


def render_page(slug: str, page: dict[str, object], updated: str) -> str:
    latest = page["latest"]
    rows = "\n".join(
        f"<tr><td>{escape(row['period'])} {escape(row['year'])}</td><td>{escape(row['value'])}</td></tr>"
        for row in page["history"][:12]
    )
    title = f"{page['headline']} | BLS CPI data"
    canonical = f"{BASE_URL}/cost/{slug}.html"
    schema = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": page["headline"],
        "description": page["description"],
        "url": canonical,
        "dateModified": updated,
        "creator": {"@type": "Organization", "name": "U.S. Bureau of Labor Statistics"},
        "publisher": {"@type": "Organization", "name": "BreedWise", "url": "https://dogbreedcost.com/about/"},
        "isBasedOn": "https://api.bls.gov/publicAPI/v2/timeseries/data/",
    }
    yoy = latest.get("year_over_year_same_month")
    yoy_text = "not available" if yoy is None else f"{yoy:.1f}%"
    examples = "".join(f"<li>{escape(item)}</li>" for item in page["breed_examples"])
    questions = "".join(f"<li>{escape(item)}</li>" for item in page["questions"])
    record_notes = []
    if page.get("status") == "stale":
        record_notes.append(
            "The latest BLS request did not return usable data for this series, so this page keeps the previous saved reading."
        )
    if latest.get("footnotes"):
        record_notes.append("BLS footnote for the latest reading: " + "; ".join(latest["footnotes"]) + ".")
    if page.get("missing_months"):
        record_notes.append(
            "No reading was returned for " + ", ".join(page["missing_months"]) + "; the table does not fill these months in."
        )
    record_note_html = "".join(f'<p class="note">{escape(note)}</p>' for note in record_notes)
    return (
        page_head(title, page["description"], canonical)
        .replace("</head>", f'<script type="application/ld+json">{json.dumps(schema, ensure_ascii=False)}</script></head>')
        + nav("../")
        + f'<main><section class="pagehead"><div class="wrap"><p class="breadcrumbs"><a href="../cost/index.html">Cost Data</a> / BLS CPI</p><p class="kicker">BLS CPI Series {escape(page["series_id"])}</p>'
        + f"<h1>{escape(page['headline'])}</h1><p class=\"lead\">{escape(page['description'])}</p>"
        + f'<div class="meta"><span>Latest: {escape(period_label(page))}</span><span>Index value: {escape(latest["value"])}</span><span>12-month API change: {escape(pct_text(page, "12"))}</span></div></div></section>'
        + '<div class="wrap content"><article class="article">'
        + f'<div class="callout"><strong>Short answer:</strong> The latest BLS CPI reading for {escape(page["catalog"].get("item", page["title"]))} is {escape(latest["value"])} for {escape(period_label(page))}. The BLS API reports a 12-month change of {escape(pct_text(page, "12"))}; the same-month year-over-year calculation from the downloaded series is {escape(yoy_text)}.</div>'
        + f'<h2 id="what-it-means">What this means for dog owners</h2><p>{escape(page["owner_note"])}</p><p>This page is not a price quote and does not estimate a single household bill. It turns a public inflation series into a planning signal that can be paired with breed size, grooming needs, health-risk questions, and local care access.</p>'
        + f'<h2 id="budget-use">How to use this in a dog budget</h2><ul><li>Update recurring categories before choosing a breed, especially food and service-heavy breeds.</li><li>Keep a separate local quote for veterinary care, grooming, boarding, and training because CPI is a national index.</li><li>Use the <a href="../blog/five-year-dog-ownership-cost-framework.html">five-year dog ownership cost framework</a> to turn this index into a household budget review.</li><li>Enter your own amounts in the <a href="calculator/index.html">dog ownership cost calculator</a> and it repeats your monthly lines at the pace shown on this page.</li></ul>'
        + f'<h2 id="breed-planning">Breed planning examples</h2><p>The value of this page is not the index number alone. The useful step is connecting the public-data trend to the kind of dog the household is considering. A small companion dog, a giant breed, a working dog, and a grooming-intensive breed can all face the same national CPI environment while creating very different household exposure.</p><ul>{examples}</ul>'
        + f'<h2 id="decision-checklist">Questions before choosing a breed</h2><p>Use these questions before expanding the shortlist. They help turn a general inflation signal into a concrete ownership plan.</p><ul>{questions}</ul>'
        + '<h2 id="what-not-to-infer">What not to infer from this data</h2><p>This CPI series does not say which breed is cheap, which owner should buy insurance, or what one local clinic, groomer, trainer, boarder, retailer, or shelter will charge. It also does not diagnose medical risk or predict an individual dog. Treat the data as a pressure test: if a budget only works when every recurring cost stays flat, the plan needs a larger reserve before adoption.</p>'
        + '<p>For stronger planning, combine this public-data page with written quotes, local rules, veterinary records, breeder or rescue documentation, and a realistic weekly care schedule. The index can show whether a category has been moving; only those local records can show what a specific household will actually pay.</p>'
        + f'<h2 id="recent-readings">Recent BLS readings</h2>{record_note_html}<table class="table"><thead><tr><th>Period</th><th>CPI index</th></tr></thead><tbody>{rows}</tbody></table>'
        + f'<h2 id="source">Source and limits</h2><p>Data source: U.S. Bureau of Labor Statistics Public Data API v2, CPI-U, U.S. city average, not seasonally adjusted. Series title from the API catalog: {escape(page["catalog"].get("series_title", ""))}.</p><p>BreedWise uses this as educational planning context only. It should not replace a veterinarian, insurer, groomer, trainer, retailer, landlord, or local service provider quote.</p>'
        + '</article><aside class="toc" aria-label="Article contents"><strong>Contents</strong><a href="#what-it-means">What this means</a><a href="#budget-use">Budget use</a><a href="#breed-planning">Breed planning</a><a href="#decision-checklist">Questions</a><a href="#what-not-to-infer">Limits</a><a href="#recent-readings">Recent readings</a><a href="#source">Source and limits</a><hr><strong>Next steps</strong><a href="../cost/index.html">Cost data hub</a><a href="../blog/index.html">BreedWise guides</a><a href="../methodology/index.html">Methodology</a></aside></div></main>'
        + footer("../")
    )


def update_sitemap(dataset: dict[str, object], changed_files: list[str] | None = None) -> None:
    """Bump lastmod only for pages whose HTML actually changed in this run."""
    urls = [f"{BASE_URL}/cost/"] + [f"{BASE_URL}/cost/{slug}.html" for slug in dataset["pages"]]
    if (ROOT / "cost" / "calculator" / "index.html").exists():
        urls.append(f"{BASE_URL}/cost/calculator/")
    changed = [f"{BASE_URL}/cost/{name.removesuffix('index.html')}" if name.endswith("index.html")
               else f"{BASE_URL}/cost/{name}" for name in (changed_files or [])]
    site_metadata.update_sitemap_for_changes(ROOT / "sitemap.xml", changed, urls, site_metadata.today_kst())


def load_previous() -> dict[str, object] | None:
    path = DATA_DIR / "bls_pet_cost_cpi.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def main() -> int:
    COST_DIR.mkdir(exist_ok=True)
    DATA_DIR.mkdir(exist_ok=True)
    previous = load_previous()
    if os.environ.get("BREEDWISE_USE_CACHED_DATA") == "1":
        if previous is None:
            raise BLSDataError("cached BLS snapshot is missing or unreadable")
        dataset = previous
    else:
        dataset = normalize_data(fetch_bls(), previous)
    # Validate and render everything before touching files so a bad run keeps the last good output.
    validate_dataset(dataset)
    rendered = {"index.html": render_index(dataset)}
    for slug, page in dataset["pages"].items():
        rendered[f"{slug}.html"] = render_page(slug, page, dataset["updated"])
    site_metadata.write_if_changed(DATA_DIR / "bls_pet_cost_cpi.json", json.dumps(dataset, indent=2, ensure_ascii=False))
    calculator = COST_DIR / "calculator" / "index.html"
    if calculator.exists():
        rendered["calculator/index.html"] = refresh_calculator_cpi(calculator.read_text(encoding="utf-8"), dataset)
    changed = [name for name, html in rendered.items() if site_metadata.write_if_changed(COST_DIR / name, html)]
    update_sitemap(dataset, changed)
    print(json.dumps({"ok": True, "updated": dataset["updated"], "status": dataset.get("status", "complete"), "pages": list(dataset["pages"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
