#!/usr/bin/env python3
"""
LightRFP — Texas ESBD Government RFP Scraper

Scrapes open solicitations from the Texas Electronic State Business Daily (ESBD)
and identifies the ones most relevant to building maintenance and construction
vendor categories.

Usage:
    python scraper.py                          # Basic run
    python scraper.py --pages 60               # Scrape more listing pages
    python scraper.py --api-key sk-...         # Enable AI summaries via OpenAI
    python scraper.py --extract-pdfs           # Download and extract PDF attachments
    python scraper.py --output results.html    # Custom output filename
"""

import argparse
import html as html_lib
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_URL = "https://www.txsmartbuy.gov"
ESBD_LIST_URL = f"{BASE_URL}/esbd"
RESULTS_PER_PAGE = 24
DEFAULT_MAX_PAGES = 50
REQUEST_DELAY = 0.6  # seconds between requests
MAX_RETRIES = 3
DETAIL_FETCH_LIMIT = 50  # max detail pages to fetch
TOP_N = 20

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("esbd-scraper")

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class Solicitation:
    title: str = ""
    solicitation_id: str = ""
    description: str = ""
    agency: str = ""
    category: str = ""
    date_posted: str = ""
    due_date: str = ""
    due_time: str = ""
    status: str = ""
    contact_name: str = ""
    contact_email: str = ""
    contact_phone: str = ""
    nigp_codes: str = ""
    detail_url: str = ""
    relevance_score: float = 0.0
    matched_categories: list = field(default_factory=list)
    pdf_urls: list = field(default_factory=list)
    pdf_text: str = ""
    ai_summary: str = ""


# ---------------------------------------------------------------------------
# Vendor category keyword engine
# ---------------------------------------------------------------------------

VENDOR_CATEGORIES = {
    "Appliances": [
        "appliance", "refrigerator", "oven", "dishwasher", "washer", "dryer",
        "microwave", "stove", "range hood", "garbage disposal",
    ],
    "Architecture and Design": [
        "architecture", "architectural", "design-build", "building design",
        "construction design", "drafting", "blueprint",
    ],
    "Asphalt": [
        "asphalt", "paving", "pavement", "blacktop", "sealcoat", "resurfac",
        "overlay", "striping", "parking lot",
    ],
    "Basement": [
        "basement", "waterproofing", "foundation repair", "crawl space",
        "sump pump",
    ],
    "Bathroom": [
        "bathroom", "restroom", "lavatory", "shower", "bathtub", "toilet",
        "vanity", "bath renovation",
    ],
    "Cabinets": [
        "cabinet", "cabinetry", "countertop", "millwork", "casework",
    ],
    "Carpentry / Glaziery": [
        "carpentry", "carpenter", "glazier", "glazing", "woodwork", "framing",
        "trim work", "finish carpentry", "door install", "door replac",
    ],
    "Carpeting": [
        "carpet", "carpeting", "floor covering", "rug",
    ],
    "Concrete": [
        "concrete", "masonry", "cement", "flatwork", "slab", "curb",
        "sidewalk", "foundation",
    ],
    "Decks and Porches": [
        "deck", "porch", "patio", "pergola", "gazebo", "outdoor living",
    ],
    "Electrical": [
        "electric", "electrical", "electrician", "wiring", "lighting",
        "light fixture", "panel upgrade", "circuit", "generator install",
        "elevator", "elevator repair", "elevator maintenance",
    ],
    "Equipment Rental": [
        "equipment rental", "heavy equipment", "tool rental", "crane rental",
        "lift rental", "scaffold",
    ],
    "Excavating": [
        "excavat", "grading", "earthwork", "trenching", "site prep",
        "demolition", "land clearing",
    ],
    "Exterior Cleaning": [
        "exterior cleaning", "pressure wash", "power wash", "building wash",
        "facade clean",
    ],
    "Exterior Installation": [
        "exterior install", "siding", "stucco", "exterior panel",
        "cladding", "exterior finish",
    ],
    "Exterior Maintenance": [
        "exterior mainten", "building exterior", "exterior repair",
        "facade repair", "building envelope",
    ],
    "Fencing": [
        "fencing", "fence", "chain link", "wrought iron fence", "gate install",
        "perimeter fenc",
    ],
    "Flooring": [
        "flooring", "floor install", "tile", "hardwood floor", "vinyl floor",
        "laminate floor", "epoxy floor", "terrazzo", "floor refinish",
    ],
    "Garage": [
        "garage", "garage door", "carport", "parking structure",
    ],
    "Gas": [
        "gas line", "gas piping", "natural gas", "gas install", "gas service",
    ],
    "General Contractors": [
        "general contract", "construction", "renovation", "remodel",
        "building renovation", "tenant improvement", "build-out",
        "construction management", "building improvement", "facility renovation",
        "rehab", "rehabilitation",
    ],
    "Generators": [
        "generator", "backup power", "emergency power", "standby power",
        "power generation",
    ],
    "Gutters": [
        "gutter", "downspout", "rain gutter", "drainage system",
    ],
    "HVAC": [
        "hvac", "heating", "ventilat", "air condition", "a/c", "boiler",
        "chiller", "furnace", "heat pump", "air handler", "ductwork",
        "air duct", "hvac filter", "thermostat", "cooling system",
        "mechanical system",
    ],
    "Hazard Abatement": [
        "hazard abate", "asbestos", "lead abatement", "mold remedia",
        "environmental remedia", "hazmat", "hazardous material",
        "lead paint", "abatement",
    ],
    "Hearth and Chimney": [
        "chimney", "fireplace", "hearth", "flue",
    ],
    "Insulation": [
        "insulation", "insulating", "weatheriz", "thermal barrier",
        "spray foam",
    ],
    "Interior Cleaning": [
        "janitorial", "custodial", "interior cleaning", "cleaning service",
        "housekeeping", "sanitation", "janitor", "clean", "maid service",
    ],
    "Interior Decoration": [
        "interior decorat", "interior design", "furnishing", "furniture",
        "window treatment", "blinds", "drapes",
    ],
    "Interior Installation": [
        "interior install", "drywall install", "ceiling install",
        "partition install", "interior build",
    ],
    "Interior Maintenance": [
        "interior mainten", "facility mainten", "building mainten",
        "maintenance service", "preventive mainten", "repair service",
        "handyman", "maintenance and repair",
    ],
    "Lawn and Landscaping": [
        "landscap", "lawn", "mowing", "irrigation", "sprinkler",
        "tree service", "tree trimming", "turf", "grounds maintenance",
        "grounds keeping", "horticultur", "xeriscap",
    ],
    "Life Safety": [
        "fire alarm", "fire protect", "fire suppression", "sprinkler system",
        "fire extinguish", "life safety", "smoke detect", "fire safety",
        "emergency light",
    ],
    "Metalwork": [
        "metalwork", "welding", "steel fabricat", "metal fabricat",
        "structural steel", "iron work", "handrail", "railing",
    ],
    "Moving": [
        "moving", "relocation", "moving service", "freight", "hauling",
    ],
    "Paint": [
        "paint", "painting", "coat", "primer", "wall finish",
        "interior paint", "exterior paint",
    ],
    "Plaster": [
        "plaster", "stucco repair", "plastering", "drywall",
    ],
    "Plumbing": [
        "plumbing", "plumber", "pipe", "piping", "drain", "sewer",
        "water line", "water heater", "backflow", "fixture install",
        "water supply", "water system",
    ],
    "Roofing": [
        "roof", "roofing", "re-roof", "reroof", "shingle", "membrane roof",
        "roof repair", "roof replace", "roof coating", "roof maintenance",
    ],
    "Security": [
        "security system", "access control", "surveillance", "cctv",
        "security camera", "alarm system", "intrusion detect",
        "security install",
    ],
    "Structural Work": [
        "structural", "structural repair", "foundation", "load bearing",
        "structural steel", "structural engineer",
    ],
    "Surveys and Appraisal": [
        "survey", "appraisal", "property assessment", "building inspection",
        "site survey", "land survey",
    ],
    "Wall-Making": [
        "wall construct", "partition wall", "retaining wall", "masonry wall",
        "block wall", "drywall",
    ],
    "Wallpaper": [
        "wallpaper", "wall covering",
    ],
    "Waste Management": [
        "waste management", "waste disposal", "trash", "refuse",
        "solid waste", "dumpster", "waste collect", "recycling",
        "debris removal", "junk removal",
    ],
    "Windows": [
        "window", "window install", "window replac", "window repair",
        "glass replac", "storefront glass",
    ],
}

# Terms that signal a solicitation is NOT relevant to our vendors
NEGATIVE_KEYWORDS = [
    "software", "saas", "cloud computing", "it consult", "cybersecurity",
    "medical supplies", "pharmaceutical", "laboratory", "clinical",
    "food service", "catering", "meal", "dietary",
    "legal service", "attorney", "litigation",
    "accounting service", "audit service", "financial consult",
    "advertising", "marketing campaign",
    "staffing", "temp agency", "recruiting",
    "courier", "mail service",
    "vehicle", "fleet", "automobile", "bus ",
    "training course", "seminar", "workshop facilit",
    "office supplies", "copy paper", "toner",
    "executive search",
]

# Terms that reduce (but don't eliminate) relevance — these are adjacent
# industries that usually fall outside building maintenance/construction
PENALTY_KEYWORDS = [
    ("state let construction contract", -1.5),
    ("highway", -1.0),
    ("resurfac", -0.5),
    ("bridge replacement", -1.0),
    ("bridge maintenance", -0.8),
    ("widen road", -1.0),
    ("add lanes", -1.0),
    ("construct new road", -1.0),
    ("traffic signal", -0.8),
    ("guardrail", -0.8),
    ("pavement marking", -0.5),
    ("ferry", -0.8),
    ("dredg", -0.8),
]


def score_text_relevance(text: str) -> tuple[float, list[str]]:
    """Score a text string against vendor categories. Returns (score, matched_categories)."""
    if not text:
        return 0.0, []

    text_lower = text.lower()

    for neg in NEGATIVE_KEYWORDS:
        if neg in text_lower:
            return -1.0, []

    score = 0.0
    matched = []

    for category, keywords in VENDOR_CATEGORIES.items():
        cat_score = 0.0
        for kw in keywords:
            if kw in text_lower:
                weight = 1.0 + len(kw) / 20.0
                cat_score = max(cat_score, weight)

        if cat_score > 0:
            matched.append(category)
            score += cat_score

    # Apply penalties for highway/transportation work
    for term, penalty in PENALTY_KEYWORDS:
        if term in text_lower:
            score += penalty

    return score, matched


# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------


def create_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })
    return session


def fetch_with_retry(session: requests.Session, url: str, retries: int = MAX_RETRIES) -> Optional[str]:
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, timeout=30)
            resp.raise_for_status()
            return resp.text
        except requests.RequestException as e:
            log.warning("Attempt %d/%d failed for %s: %s", attempt, retries, url, e)
            if attempt < retries:
                time.sleep(2 ** attempt)
    return None


# ---------------------------------------------------------------------------
# List page parser
# ---------------------------------------------------------------------------


def parse_list_page(html_content: str) -> list[Solicitation]:
    """Parse a single ESBD listing page and return solicitations."""
    soup = BeautifulSoup(html_content, "lxml")
    results = []

    for row in soup.select("div.esbd-result-row"):
        sol = Solicitation()

        title_el = row.select_one("div.esbd-result-title a")
        if title_el:
            sol.title = title_el.get_text(strip=True)
            href = title_el.get("href", "")
            sol.detail_url = urljoin(BASE_URL, href)
            # Extract solicitation ID from the href (last path segment)
            sol.solicitation_id = href.rstrip("/").split("/")[-1] if href else ""

        for p_tag in row.select("p"):
            text = p_tag.get_text(strip=True)
            if text.startswith("Solicitation ID:"):
                sol.solicitation_id = text.replace("Solicitation ID:", "").strip()
            elif text.startswith("Due Date:"):
                sol.due_date = text.replace("Due Date:", "").strip()
            elif text.startswith("Due Time:"):
                sol.due_time = text.replace("Due Time:", "").strip()
            elif text.startswith("Agency/Texas SmartBuy Member Number:"):
                sol.agency = text.replace("Agency/Texas SmartBuy Member Number:", "").strip()
            elif text.startswith("Status:"):
                sol.status = text.replace("Status:", "").strip()
            elif text.startswith("Posting Date:"):
                sol.date_posted = text.replace("Posting Date:", "").strip()

        if sol.solicitation_id:
            results.append(sol)

    return results


def scrape_list_pages(session: requests.Session, max_pages: int) -> list[Solicitation]:
    """Scrape paginated ESBD listing pages and return open solicitations."""
    all_solicitations = []
    seen_ids = set()
    consecutive_low_yield = 0

    for page_num in range(1, max_pages + 1):
        url = f"{ESBD_LIST_URL}?page={page_num}"
        log.info("Scraping list page %d/%d: %s", page_num, max_pages, url)

        html_content = fetch_with_retry(session, url)
        if not html_content:
            log.error("Failed to fetch page %d, stopping.", page_num)
            break

        page_results = parse_list_page(html_content)
        if not page_results:
            log.info("No results on page %d, stopping.", page_num)
            break

        open_count = 0
        for sol in page_results:
            if sol.solicitation_id in seen_ids:
                continue
            seen_ids.add(sol.solicitation_id)

            if sol.status in ("Posted", "Addendum Posted"):
                all_solicitations.append(sol)
                open_count += 1

        log.info(
            "  Page %d: %d results, %d open → total open: %d",
            page_num, len(page_results), open_count, len(all_solicitations),
        )

        # Adaptive stopping: if few open results on recent pages, stop early
        if open_count < 5:
            consecutive_low_yield += 1
        else:
            consecutive_low_yield = 0
        if consecutive_low_yield >= 5:
            log.info("Low yield for %d consecutive pages, stopping early.", consecutive_low_yield)
            break

        time.sleep(REQUEST_DELAY)

    log.info("Collected %d open solicitations from %d pages.", len(all_solicitations), page_num)
    return all_solicitations


# ---------------------------------------------------------------------------
# Detail page parser
# ---------------------------------------------------------------------------


def parse_detail_page(html_content: str, sol: Solicitation) -> Solicitation:
    """Parse a solicitation detail page and enrich the Solicitation object."""
    soup = BeautifulSoup(html_content, "lxml")
    main = soup.select_one("main#content") or soup

    # Normalize all whitespace including &nbsp; (\xa0)
    text_content = main.get_text(" ", strip=True)
    text_content = text_content.replace("\xa0", " ")
    text_content = re.sub(r"\s+", " ", text_content)

    # Ordered field boundaries for greedy-safe extraction
    field_patterns = {
        "contact_name": r"Contact Name:\s*(.*?)(?=Contact Number:|Contact Email:|Bid Response|Response Due Date:|$)",
        "contact_phone": r"Contact Number:\s*(.*?)(?=Contact Email:|Bid Response|Response Due Date:|$)",
        "contact_email": r"Contact Email:\s*(.*?)(?=Bid Response Email:|Response Due Date:|$)",
        "description": r"Solicitation Description:\s*(.*?)(?=Awards|Attachments|$)",
        "nigp_codes": r"Class/Item Code:\s*(.*?)(?=Attachment URL:|Highway Districts:|Solicitation Description:|$)",
        "agency": r"Agency/Texas SmartBuy Member Number:\s*(.*?)(?=Posting Requirement:|$)",
        "date_posted": r"Solicitation Posting Date:\s*(.*?)(?=Last Modified:|$)",
        "due_date": r"Response Due Date:\s*(.*?)(?=Response Due Time:|$)",
        "due_time": r"Response Due Time:\s*(.*?)(?=Agency/Texas SmartBuy|$)",
    }

    for field_name, pattern in field_patterns.items():
        match = re.search(pattern, text_content, re.IGNORECASE | re.DOTALL)
        if match:
            value = match.group(1).strip()
            value = re.sub(r"\s+", " ", value)
            if field_name == "description" and len(value) > 300:
                value = value[:297] + "..."
            if value:
                setattr(sol, field_name, value)

    # Extract PDF attachment URLs
    for link in main.select("a[href]"):
        href = link.get("href", "")
        if href.lower().endswith(".pdf"):
            full_url = urljoin(BASE_URL, href)
            if full_url not in sol.pdf_urls:
                sol.pdf_urls.append(full_url)

    # Also capture .txt attachments (TxDOT uses these for bid ads)
    for link in main.select("a[href]"):
        href = link.get("href", "")
        if href.lower().endswith(".txt") and "ESBD" in href:
            full_url = urljoin(BASE_URL, href)
            if full_url not in sol.pdf_urls:
                sol.pdf_urls.append(full_url)

    # Category from NIGP codes
    if sol.nigp_codes and not sol.category:
        sol.category = sol.nigp_codes.split(";")[0].strip()

    return sol


def scrape_detail_pages(
    session: requests.Session, solicitations: list[Solicitation], limit: int = DETAIL_FETCH_LIMIT
) -> list[Solicitation]:
    """Fetch detail pages for the top candidates and enrich them."""
    to_fetch = solicitations[:limit]
    log.info("Fetching %d detail pages...", len(to_fetch))

    for i, sol in enumerate(to_fetch, 1):
        if not sol.detail_url:
            continue

        log.info("  [%d/%d] Detail: %s", i, len(to_fetch), sol.solicitation_id)
        html_content = fetch_with_retry(session, sol.detail_url)
        if html_content:
            parse_detail_page(html_content, sol)
        time.sleep(REQUEST_DELAY)

    return to_fetch


# ---------------------------------------------------------------------------
# Relevance ranking
# ---------------------------------------------------------------------------


def rank_solicitations(solicitations: list[Solicitation]) -> list[Solicitation]:
    """Score and rank solicitations by relevance to vendor categories."""
    for sol in solicitations:
        combined_text = f"{sol.title} {sol.description} {sol.nigp_codes} {sol.category}"
        score, matched = score_text_relevance(combined_text)

        # Boost for due dates that haven't passed
        try:
            due = datetime.strptime(sol.due_date.strip(), "%m/%d/%Y")
            if due >= datetime.now():
                score += 0.5
        except (ValueError, AttributeError):
            pass

        sol.relevance_score = score
        sol.matched_categories = matched

    ranked = [s for s in solicitations if s.relevance_score > 0]
    ranked.sort(key=lambda s: s.relevance_score, reverse=True)

    log.info("Ranked %d relevant solicitations out of %d total.", len(ranked), len(solicitations))
    return ranked


# ---------------------------------------------------------------------------
# PDF extraction (bonus)
# ---------------------------------------------------------------------------


def extract_pdf_text(session: requests.Session, sol: Solicitation, download_dir: str = "pdfs") -> str:
    """Download and extract text from PDF attachments."""
    if not sol.pdf_urls:
        return ""

    try:
        import pdfplumber
    except ImportError:
        log.warning("pdfplumber not installed — skipping PDF extraction. Install with: pip install pdfplumber")
        return ""

    os.makedirs(download_dir, exist_ok=True)
    all_text = []

    for pdf_url in sol.pdf_urls[:2]:  # limit to first 2 PDFs per solicitation
        filename = re.sub(r"[^\w.\-]", "_", pdf_url.split("/")[-1])
        filepath = os.path.join(download_dir, filename)

        try:
            if not os.path.exists(filepath):
                log.info("    Downloading PDF: %s", filename)
                resp = session.get(pdf_url, timeout=60)
                resp.raise_for_status()
                with open(filepath, "wb") as f:
                    f.write(resp.content)
                time.sleep(0.5)

            with pdfplumber.open(filepath) as pdf:
                page_texts = []
                is_scanned = True
                for page in pdf.pages[:10]:  # limit pages read
                    text = page.extract_text() or ""
                    if len(text.strip()) > 50:
                        is_scanned = False
                    page_texts.append(text)

                extracted = "\n".join(page_texts).strip()
                doc_type = "scanned image" if is_scanned else "text-based"
                if extracted:
                    all_text.append(f"[{doc_type} PDF: {filename}]\n{extracted[:2000]}")
                else:
                    all_text.append(f"[{doc_type} PDF: {filename}] (no extractable text)")

        except Exception as e:
            log.warning("    PDF extraction failed for %s: %s", pdf_url, e)

    combined = "\n\n".join(all_text)
    sol.pdf_text = combined
    return combined


# ---------------------------------------------------------------------------
# AI summarization (bonus)
# ---------------------------------------------------------------------------


def summarize_with_ai(sol: Solicitation, api_key: str) -> str:
    """Use OpenAI to generate a brief summary of the solicitation."""
    try:
        import openai
    except ImportError:
        log.warning("openai package not installed — skipping AI summaries. Install with: pip install openai")
        return ""

    context_parts = [f"Title: {sol.title}"]
    if sol.description:
        context_parts.append(f"Description: {sol.description}")
    if sol.nigp_codes:
        context_parts.append(f"Category codes: {sol.nigp_codes}")
    if sol.pdf_text:
        context_parts.append(f"Bid document excerpt:\n{sol.pdf_text[:3000]}")

    context = "\n".join(context_parts)

    try:
        client = openai.OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a procurement analyst. Summarize this government RFP "
                        "in 2-3 concise sentences for a building maintenance/construction "
                        "vendor. Focus on: what work is needed, scope, and key requirements."
                    ),
                },
                {"role": "user", "content": context},
            ],
            max_tokens=200,
            temperature=0.3,
        )
        summary = response.choices[0].message.content.strip()
        sol.ai_summary = summary
        return summary
    except Exception as e:
        log.warning("AI summarization failed for %s: %s", sol.solicitation_id, e)
        return ""


# ---------------------------------------------------------------------------
# HTML output
# ---------------------------------------------------------------------------


def generate_html(solicitations: list[Solicitation], output_path: str, run_meta: dict) -> None:
    """Generate a self-contained HTML report of the top solicitations."""

    def esc(text: str) -> str:
        return html_lib.escape(str(text)) if text else "N/A"

    cards_html = []
    for i, sol in enumerate(solicitations, 1):
        category_tags = "".join(
            f'<span class="tag">{esc(c)}</span>' for c in sol.matched_categories[:4]
        )

        pdf_links = ""
        if sol.pdf_urls:
            links = " ".join(
                f'<a href="{esc(u)}" target="_blank" rel="noopener" class="pdf-link">PDF {j}</a>'
                for j, u in enumerate(sol.pdf_urls[:3], 1)
            )
            pdf_links = f'<div class="pdf-row"><strong>Attachments:</strong> {links}</div>'

        ai_block = ""
        if sol.ai_summary:
            ai_block = f"""
            <div class="ai-summary">
                <strong>AI Summary:</strong> {esc(sol.ai_summary)}
            </div>"""

        cards_html.append(f"""
        <div class="card">
            <div class="card-header">
                <span class="rank">#{i}</span>
                <h2 class="card-title">
                    <a href="{esc(sol.detail_url)}" target="_blank" rel="noopener">{esc(sol.title)}</a>
                </h2>
            </div>
            <div class="tags">{category_tags}</div>
            <div class="card-body">
                <div class="field-grid">
                    <div class="field">
                        <span class="label">Solicitation ID</span>
                        <span class="value">{esc(sol.solicitation_id)}</span>
                    </div>
                    <div class="field">
                        <span class="label">Agency</span>
                        <span class="value">{esc(sol.agency)}</span>
                    </div>
                    <div class="field">
                        <span class="label">Date Posted</span>
                        <span class="value">{esc(sol.date_posted)}</span>
                    </div>
                    <div class="field">
                        <span class="label">Due Date</span>
                        <span class="value due-date">{esc(sol.due_date)} {esc(sol.due_time)}</span>
                    </div>
                    <div class="field">
                        <span class="label">Status</span>
                        <span class="value status-badge">{esc(sol.status)}</span>
                    </div>
                    <div class="field">
                        <span class="label">Category / NIGP</span>
                        <span class="value">{esc(sol.category or sol.nigp_codes)}</span>
                    </div>
                </div>
                <div class="description">
                    <strong>Description:</strong> {esc(sol.description) if sol.description else '<em>See detail page for full description.</em>'}
                </div>
                <div class="contact-row">
                    <div class="contact-item">
                        <strong>Contact:</strong> {esc(sol.contact_name)}
                    </div>
                    <div class="contact-item">
                        <strong>Email:</strong> <a href="mailto:{esc(sol.contact_email)}">{esc(sol.contact_email)}</a>
                    </div>
                    <div class="contact-item">
                        <strong>Phone:</strong> {esc(sol.contact_phone)}
                    </div>
                </div>
                {pdf_links}
                {ai_block}
            </div>
        </div>""")

    cards_str = "\n".join(cards_html)
    generated_at = datetime.now().strftime("%B %d, %Y at %I:%M %p")

    html_output = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>LightRFP — Texas ESBD Relevant Solicitations</title>
    <style>
        :root {{
            --primary: #1a56db;
            --primary-light: #e8edfb;
            --accent: #059669;
            --accent-light: #d1fae5;
            --bg: #f8fafc;
            --card-bg: #ffffff;
            --text: #1e293b;
            --text-muted: #64748b;
            --border: #e2e8f0;
            --radius: 12px;
        }}

        * {{ margin: 0; padding: 0; box-sizing: border-box; }}

        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            background: var(--bg);
            color: var(--text);
            line-height: 1.6;
        }}

        .container {{ max-width: 960px; margin: 0 auto; padding: 24px 16px; }}

        header {{
            text-align: center;
            padding: 48px 16px 32px;
            background: linear-gradient(135deg, #1e3a5f 0%, #1a56db 100%);
            color: white;
            margin-bottom: 32px;
        }}
        header h1 {{ font-size: 2rem; font-weight: 700; margin-bottom: 8px; }}
        header p {{ font-size: 1.05rem; opacity: 0.9; max-width: 640px; margin: 0 auto; }}
        .meta {{ margin-top: 16px; font-size: 0.85rem; opacity: 0.75; }}

        .card {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: var(--radius);
            padding: 24px;
            margin-bottom: 20px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.04);
            transition: box-shadow 0.2s;
        }}
        .card:hover {{ box-shadow: 0 4px 12px rgba(0,0,0,0.08); }}

        .card-header {{ display: flex; align-items: flex-start; gap: 12px; margin-bottom: 8px; }}
        .rank {{
            background: var(--primary);
            color: white;
            font-size: 0.75rem;
            font-weight: 700;
            padding: 4px 10px;
            border-radius: 20px;
            white-space: nowrap;
            margin-top: 3px;
        }}
        .card-title {{ font-size: 1.15rem; font-weight: 600; line-height: 1.4; }}
        .card-title a {{ color: var(--primary); text-decoration: none; }}
        .card-title a:hover {{ text-decoration: underline; }}

        .tags {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 16px; }}
        .tag {{
            background: var(--accent-light);
            color: var(--accent);
            font-size: 0.75rem;
            font-weight: 600;
            padding: 3px 10px;
            border-radius: 20px;
        }}

        .field-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
            gap: 12px;
            margin-bottom: 16px;
        }}
        .field .label {{
            display: block;
            font-size: 0.7rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--text-muted);
            margin-bottom: 2px;
        }}
        .field .value {{ font-size: 0.92rem; }}
        .due-date {{ color: #b45309; font-weight: 600; }}
        .status-badge {{
            display: inline-block;
            background: var(--primary-light);
            color: var(--primary);
            padding: 2px 8px;
            border-radius: 6px;
            font-size: 0.82rem;
            font-weight: 600;
        }}

        .description {{
            background: var(--bg);
            padding: 12px 16px;
            border-radius: 8px;
            margin-bottom: 12px;
            font-size: 0.9rem;
            color: var(--text);
        }}
        .description em {{ color: var(--text-muted); }}

        .contact-row {{
            display: flex;
            flex-wrap: wrap;
            gap: 16px;
            font-size: 0.88rem;
            margin-bottom: 8px;
        }}
        .contact-item a {{ color: var(--primary); text-decoration: none; }}
        .contact-item a:hover {{ text-decoration: underline; }}

        .pdf-row {{ font-size: 0.88rem; margin-top: 8px; }}
        .pdf-link {{
            display: inline-block;
            background: #fef2f2;
            color: #dc2626;
            padding: 2px 10px;
            border-radius: 6px;
            font-size: 0.8rem;
            font-weight: 600;
            text-decoration: none;
            margin-left: 4px;
        }}
        .pdf-link:hover {{ background: #fee2e2; }}

        .ai-summary {{
            margin-top: 12px;
            padding: 12px 16px;
            background: #fefce8;
            border-radius: 8px;
            font-size: 0.88rem;
            border-left: 3px solid #eab308;
        }}

        /* Methodology */
        .methodology {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: var(--radius);
            padding: 32px;
            margin-top: 48px;
        }}
        .methodology h2 {{ font-size: 1.4rem; margin-bottom: 16px; color: var(--primary); }}
        .methodology h3 {{ font-size: 1.05rem; margin: 20px 0 8px; }}
        .methodology p, .methodology li {{ font-size: 0.92rem; margin-bottom: 8px; }}
        .methodology ul {{ padding-left: 24px; }}
        .methodology code {{
            background: var(--bg);
            padding: 2px 6px;
            border-radius: 4px;
            font-size: 0.85rem;
        }}

        footer {{ text-align: center; padding: 32px; color: var(--text-muted); font-size: 0.85rem; }}

        @media (max-width: 640px) {{
            .field-grid {{ grid-template-columns: 1fr 1fr; }}
            .contact-row {{ flex-direction: column; gap: 4px; }}
            header h1 {{ font-size: 1.5rem; }}
        }}
    </style>
</head>
<body>
    <header>
        <h1>LightRFP &mdash; Texas ESBD</h1>
        <p>Top {len(solicitations)} government RFPs relevant to building maintenance &amp; construction vendors</p>
        <div class="meta">
            Generated {generated_at} &bull;
            Source: <a href="https://www.txsmartbuy.gov/esbd" style="color:#93c5fd">Texas ESBD</a> &bull;
            {run_meta.get('pages_scraped', '?')} pages scanned &bull;
            {run_meta.get('open_found', '?')} open solicitations analyzed
        </div>
    </header>

    <div class="container">
        {cards_str}

        <div class="methodology">
            <h2>Methodology</h2>

            <h3>1. Data Source Discovery</h3>
            <p>
                The Texas Electronic State Business Daily (ESBD) at
                <code>txsmartbuy.gov/esbd</code> is built on NetSuite's SuiteCommerce
                Advanced platform &mdash; a JavaScript single-page application. Inspecting
                the network layer revealed that the internal SuiteLet API
                (<code>services/ESBD.Service.ss</code>) requires an authenticated NetSuite
                session, making direct API calls impractical for public scraping.
            </p>
            <p>
                However, the portal serves <strong>pre-rendered HTML</strong> (for SEO
                via a Prerender.io-style service), and this server-side rendered markup
                contains the full solicitation listing data. This became our primary data
                source.
            </p>

            <h3>2. Approach: HTML Parsing over Browser Automation</h3>
            <p>
                Rather than using heavyweight browser automation (Playwright/Selenium),
                this scraper uses <code>requests</code> + <code>BeautifulSoup</code> to
                parse the pre-rendered HTML directly. This is significantly faster, more
                reliable, and requires fewer dependencies. Each listing page contains
                ~24 results sorted by most-recently-updated, and detail pages at
                <code>/esbd/&lt;id&gt;</code> provide full solicitation metadata.
            </p>

            <h3>3. Relevance Filtering</h3>
            <p>
                A two-pass filtering strategy is used to efficiently identify relevant RFPs
                from thousands of solicitations:
            </p>
            <ul>
                <li><strong>Pass 1 — List-level filter:</strong> Only solicitations with
                    status "Posted" or "Addendum Posted" are kept (active/open). Titles
                    are scored against a keyword dictionary built from the 50+ vendor
                    categories plus expanded subcategory terms (e.g., HVAC &rarr; boiler,
                    chiller, furnace, air duct; Electrical &rarr; electrician, lighting,
                    elevator; etc.). Negative keywords filter out clearly irrelevant domains
                    (IT, medical, food service, legal).</li>
                <li><strong>Pass 2 — Detail-level scoring:</strong> The top ~50 candidates
                    have their detail pages fetched for full descriptions, NIGP class/item
                    codes, and contact information. These are re-scored with the richer
                    data for final ranking.</li>
            </ul>

            <h3>4. Limitations &amp; Trade-offs</h3>
            <ul>
                <li>The server-rendered HTML does not support query-parameter-based
                    filtering; all filtering happens client-side in our scraper.</li>
                <li>Scraping is limited to the first ~{run_meta.get('pages_scraped', 50)} pages to be
                    respectful of server resources. Very old open solicitations deep in
                    pagination may be missed.</li>
                <li>Keyword matching has inherent limits &mdash; some relevant RFPs with
                    unusual titles may score low, while borderline matches may score high.
                    The NIGP code re-scoring in Pass 2 mitigates this.</li>
                <li>Rate limiting (0.6s between requests) is enforced to avoid
                    overloading the ESBD server.</li>
            </ul>

            <h3>5. Bonus: PDF Extraction &amp; AI Summaries</h3>
            <p>
                With the <code>--extract-pdfs</code> flag, attached bid documents are
                downloaded and their text content extracted using <code>pdfplumber</code>.
                Each PDF is classified as text-based or scanned. With
                <code>--api-key</code>, OpenAI's GPT-4o-mini generates a 2-3 sentence
                summary of each RFP using the description and PDF content.
            </p>
        </div>
    </div>

    <footer>
        LightRFP &mdash; ESBD Scraper &bull; Built for the LightRFP Engineering Intern Assessment
    </footer>
</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_output)

    log.info("HTML output written to %s", output_path)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description="Scrape Texas ESBD for relevant building maintenance & construction RFPs.",
    )
    parser.add_argument(
        "--pages", type=int, default=DEFAULT_MAX_PAGES,
        help=f"Maximum listing pages to scrape (default: {DEFAULT_MAX_PAGES})",
    )
    parser.add_argument(
        "--output", type=str, default="output.html",
        help="Output HTML file path (default: output.html)",
    )
    parser.add_argument(
        "--extract-pdfs", action="store_true",
        help="Download and extract text from PDF attachments",
    )
    parser.add_argument(
        "--api-key", type=str, default=os.environ.get("OPENAI_API_KEY", ""),
        help="OpenAI API key for AI summaries (or set OPENAI_API_KEY env var)",
    )
    parser.add_argument(
        "--top", type=int, default=TOP_N,
        help=f"Number of top results to include (default: {TOP_N})",
    )
    args = parser.parse_args()

    log.info("=" * 60)
    log.info("LightRFP — Texas ESBD Scraper")
    log.info("=" * 60)

    session = create_session()

    # Step 1: Scrape list pages
    log.info("[Step 1/5] Scraping ESBD listing pages...")
    open_solicitations = scrape_list_pages(session, args.pages)

    if not open_solicitations:
        log.error("No open solicitations found. Exiting.")
        sys.exit(1)

    # Step 2: Initial relevance scoring on titles
    log.info("[Step 2/5] Scoring relevance from listing titles...")
    for sol in open_solicitations:
        score, matched = score_text_relevance(sol.title)
        sol.relevance_score = score
        sol.matched_categories = matched

    # Sort by initial relevance; keep candidates
    candidates = [s for s in open_solicitations if s.relevance_score > 0]
    candidates.sort(key=lambda s: s.relevance_score, reverse=True)

    # Also include some unscored ones (they might become relevant from detail text)
    unscored = [s for s in open_solicitations if s.relevance_score == 0][:20]
    candidates_to_detail = candidates[:DETAIL_FETCH_LIMIT] + unscored
    candidates_to_detail = candidates_to_detail[:DETAIL_FETCH_LIMIT]

    log.info("  %d candidates matched by title, fetching details for %d",
             len(candidates), len(candidates_to_detail))

    # Step 3: Fetch detail pages
    log.info("[Step 3/5] Fetching solicitation detail pages...")
    detailed = scrape_detail_pages(session, candidates_to_detail)

    # Step 4: Re-rank with full data
    log.info("[Step 4/5] Final relevance ranking...")
    ranked = rank_solicitations(detailed)

    top_results = ranked[:args.top]

    if not top_results:
        log.warning("No relevant solicitations found. Generating output with best available data.")
        top_results = sorted(detailed, key=lambda s: s.relevance_score, reverse=True)[:args.top]

    # Bonus: PDF extraction
    if args.extract_pdfs:
        log.info("[Bonus] Extracting PDF attachments...")
        for sol in top_results:
            extract_pdf_text(session, sol)

    # Bonus: AI summaries
    if args.api_key:
        log.info("[Bonus] Generating AI summaries...")
        for sol in top_results:
            summarize_with_ai(sol, args.api_key)
            time.sleep(0.5)

    # Step 5: Generate HTML
    log.info("[Step 5/5] Generating HTML output...")
    run_meta = {
        "pages_scraped": args.pages,
        "open_found": len(open_solicitations),
        "candidates": len(candidates),
        "detailed": len(detailed),
    }
    generate_html(top_results, args.output, run_meta)

    log.info("=" * 60)
    log.info("Done! Open %s in your browser to view results.", args.output)
    log.info("=" * 60)


if __name__ == "__main__":
    main()
