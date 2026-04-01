# LightRFP — Texas ESBD Government RFP Scraper

A Python scraper that finds open government RFPs from the [Texas Electronic State Business Daily (ESBD)](https://www.txsmartbuy.gov/esbd) relevant to building maintenance and construction vendors.

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the scraper
python scraper.py

# 3. Open the output
open output.html        # macOS
# or: xdg-open output.html  (Linux)
# or: start output.html     (Windows)
```

The scraper takes approximately 5–10 minutes depending on network speed, as it respectfully rate-limits requests to the ESBD server.

## Command-Line Options

| Flag              | Default        | Description                                         |
|-------------------|----------------|-----------------------------------------------------|
| `--pages N`       | `50`           | Maximum listing pages to scrape                     |
| `--output FILE`   | `output.html`  | Output HTML file path                               |
| `--top N`         | `20`           | Number of top results to include                    |
| `--extract-pdfs`  | off            | Download and extract text from PDF bid documents    |
| `--api-key KEY`   | `$OPENAI_API_KEY` | OpenAI API key for AI summaries                  |

### Examples

```bash
# Scrape more pages for broader coverage
python scraper.py --pages 80

# Enable PDF extraction
python scraper.py --extract-pdfs

# Enable AI summaries (requires OpenAI API key)
python scraper.py --api-key sk-your-key-here

# Or set the key as an environment variable
export OPENAI_API_KEY="sk-your-key-here"
python scraper.py

# All bonus features together
python scraper.py --extract-pdfs --api-key sk-your-key-here --pages 60
```

## Output

The scraper produces a self-contained `output.html` file with:

- **Top 20 most relevant RFPs** displayed as cards with all required fields
- **Matched vendor categories** shown as color-coded tags
- **Full contact information** (name, email, phone) for each solicitation
- **Links to detail pages** and PDF attachments on the ESBD portal
- **Methodology section** explaining the approach and trade-offs

## Project Structure

```
take_home/
├── scraper.py           # Main scraper — all logic in one file
├── requirements.txt     # Python dependencies
├── output.html          # Generated HTML output (after running)
├── pdfs/                # Downloaded PDFs (if --extract-pdfs used)
└── README.md            # This file
```

## Methodology

### 1. Data Source Discovery

The ESBD portal at `txsmartbuy.gov/esbd` is a NetSuite SuiteCommerce Advanced single-page application. Through network inspection, I found that the internal SuiteLet API (`services/ESBD.Service.ss`) requires an authenticated NetSuite session and cannot be called publicly. However, the portal serves **pre-rendered HTML** for SEO purposes, and this server-rendered markup contains the full solicitation data — making it scrapeable with standard HTTP requests.

### 2. Approach: HTML Parsing over Browser Automation

I chose `requests` + `BeautifulSoup` over browser automation (Playwright/Selenium) because:

- The server-side rendered pages contain all listing and detail data
- No JavaScript execution is needed to access the content
- It's **10-50x faster** than headless browser approaches
- Fewer dependencies and simpler error handling
- More reliable across different environments

### 3. Relevance Filtering

A **two-pass strategy** efficiently identifies relevant RFPs from thousands of solicitations:

**Pass 1 — List-level filter:**
- Only "Posted" and "Addendum Posted" (open/active) solicitations are kept
- Titles are scored against a keyword dictionary covering all 50+ vendor categories plus expanded subcategory terms (e.g., HVAC → boiler, chiller, furnace, air duct; Plumbing → pipe, drain, water heater; etc.)
- Negative keywords filter out clearly irrelevant domains (IT, medical, food service, legal)

**Pass 2 — Detail-level scoring:**
- Top ~50 candidates have their detail pages fetched
- Full descriptions, NIGP class/item codes, and contact information are extracted
- Solicitations are re-scored with the richer data for final ranking
- Longer keyword matches receive higher weights (more specific = more valuable)

### 4. Limitations & Trade-offs

- **No server-side filtering**: The pre-rendered HTML ignores URL query parameters; all filtering is done in the scraper
- **Pagination depth**: Only the first ~50 pages are scraped to respect server resources. Very old open solicitations may be missed
- **Keyword matching limits**: Some relevant RFPs with unusual titles may score low. The NIGP code re-scoring in Pass 2 mitigates this
- **Rate limiting**: 0.6s delay between requests to avoid overloading the ESBD server

### 5. Bonus Features

- **PDF Extraction** (`--extract-pdfs`): Downloads attached bid documents and extracts text using `pdfplumber`. Each PDF is classified as text-based or scanned image
- **AI Summarization** (`--api-key`): Uses OpenAI's GPT-4o-mini to generate a 2-3 sentence procurement summary of each RFP based on the description and PDF content

## Requirements

- Python 3.10+
- Internet connection (to access txsmartbuy.gov)
- ~5-10 minutes runtime for default settings

## License

Built for the LightRFP Engineering Intern Take-Home Assessment.

Made with [Cursor](https://cursor.com).
