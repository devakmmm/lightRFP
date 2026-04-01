# ESBD Government RFP Scraper — Approach & Design

## Data Source Discovery

The Texas ESBD portal (`txsmartbuy.gov/esbd`) is a **NetSuite SuiteCommerce Advanced SPA**. Key findings from investigation:

- The SuiteLet API (`services/ESBD.Service.ss`) requires authenticated NetSuite sessions — unusable for public scraping
- The **server-rendered HTML** (for SEO/prerender) contains full listing data at each page — this is our data source
- Each listing page has **24 results**, sorted by most recently updated
- Detail pages (`/esbd/{id}`) are also server-rendered with full solicitation data
- Total 2300+ pages exist, but the first ~50 pages have a high density of "Posted" (open) solicitations

## Architecture

```
┌──────────────────────────┐
│  1. List Page Scraper    │
│  esbd?page=1..N          │
└──────────┬───────────────┘
           │
           ▼
┌──────────────────────────┐
│  2. Status Filter        │
│  Keep Posted +           │
│  Addendum Posted         │
└──────────┬───────────────┘
           │
           ▼
┌──────────────────────────┐
│  3. Relevance Scorer     │
│  Keyword match vs        │
│  vendor categories       │
└──────────┬───────────────┘
           │
           ▼
┌──────────────────────────┐
│  4. Detail Page Scraper  │
│  /esbd/solicitation-id   │
└──────────┬───────────────┘
           │
           ▼
┌──────────────────────────┐
│  5. Rank by Score        │
│  Top 20                  │
└──────────┬───────────────┘
           │
           ▼
┌──────────────────────────┐
│  6. HTML Output          │
│  Self-contained page     │
└──────────────────────────┘
```

## Implementation Details

### Step 1: List Scraping (`requests` + `BeautifulSoup`)

- Paginate through `https://www.txsmartbuy.gov/esbd?page=N`
- Parse each `div.esbd-result-row` for: Title, Solicitation ID, Due Date/Time, Agency Number, Status, Posting Date
- Scrape until we collect ~200+ open solicitations or hit 50 pages (configurable via `--pages`)
- Respect rate limits: 0.6s delay between requests, retry with exponential backoff on failure

### Step 2: Status Filtering

- Keep only `status in ("Posted", "Addendum Posted")` — these are open/active
- Discard "Closed", "Awarded", "Posting Cancelled", "No Award"

### Step 3: Relevance Scoring

- Build keyword sets from the 50+ vendor categories plus common subcategories (e.g., HVAC → boiler, air-duct, furnace; Electrical → electrician, lighting, elevator; Plumbing → pipe, drain, water heater; etc.)
- Score each solicitation title against these keywords; longer keyword matches receive higher weights (more specific = more valuable)
- Negative keywords filter out clearly irrelevant domains (IT software, medical, food services, legal, etc.)
- Penalty keywords reduce score for adjacent-but-unlikely domains (highway construction, bridge work, traffic signals)

### Step 4: Detail Scraping

- For the top ~50 candidates by title relevance, fetch `/esbd/{solicitation_id}`
- Extract additional fields: Description (1–2 sentences), Contact Name/Email/Phone, Class/Item Codes (NIGP), full Posting Date, Response Due Date/Time
- Re-score using description + NIGP codes for final ranking

### Step 5: Output Generation

- Self-contained HTML file (inline CSS, no external dependencies)
- Card-based layout for each RFP with all required fields
- Responsive design, clean typography
- Color-coded relevance/category tags
- Methodology section embedded at the bottom

## File Structure

```
take_home/
├── scraper.py           # Single-file scraper (command: python scraper.py)
├── requirements.txt     # requests, beautifulsoup4, lxml (+ optional pdfplumber, openai)
├── output.html          # Generated HTML output from a recent run
├── approach.md          # This file — design approach & architecture
└── README.md            # Setup instructions + methodology write-up
```

## Bonus Features

- **PDF extraction** (`--extract-pdfs`): Download attached bid documents, extract text with `pdfplumber`, classify as text-based vs scanned image
- **AI summarization** (`--api-key`): Optional OpenAI integration to summarize RFP descriptions + PDF content using GPT-4o-mini
- Clean separation so the scraper works fully without an API key or optional dependencies

## Key Design Decisions

### HTML scraping over Playwright/Selenium

The SSR (server-side rendered) pages contain all listing and detail data in the DOM. No JavaScript execution is needed. This means `requests` + `BeautifulSoup` is:
- **10–50x faster** than headless browser automation
- Simpler error handling and fewer moving parts
- Fewer dependencies (no Chromium binary)
- More reliable across environments (CI, Docker, different OSes)

### Two-pass relevance filtering

Rather than fetching detail pages for all ~540 open solicitations (which would take 5+ minutes of HTTP requests), a two-pass strategy is used:
1. **Pass 1 (cheap)**: Score titles from list pages against keyword dictionary — narrows to ~50 candidates
2. **Pass 2 (expensive)**: Fetch detail pages only for candidates — enriches with descriptions, NIGP codes, contacts

This reduces detail page fetches by ~90% while maintaining result quality.

### Penalty-based scoring over hard filtering

Instead of strictly excluding highway/road construction terms (which could miss legitimate building construction contracts), a penalty system reduces their score. This keeps the ranking flexible — a highway contract that also involves building renovation can still surface if it's relevant enough.

### Rate limiting + retries

- 0.6s delay between all HTTP requests to avoid overloading the ESBD server
- Exponential backoff on failure (2s, 4s, 8s)
- Maximum 3 retries per request
- Adaptive stopping: if open solicitation yield drops below 5 per page for 5 consecutive pages, scraping stops early
