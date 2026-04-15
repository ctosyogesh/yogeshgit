"""
Adverse Media Screening - v4
Key fix: relevance filtering — article must mention the person/company
to be counted. Eliminates false positives from common name searches.

Run  : python test_fixed.py
Deps : pip install httpx beautifulsoup4 lxml
"""

import asyncio
import httpx
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
import urllib.parse


GDELT_BASE_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GNEWS_RSS_BASE = "https://news.google.com/rss/search"

HIGH_RISK_KEYWORDS = [
    "ED", "PMLA", "FEMA", "arrested", "money laundering", "fraud", "scam",
    "enforcement directorate", "CBI", "chargesheet", "FIR", "criminal",
    "convicted", "hawala", "benami", "ponzi", "embezzlement", "bribery",
    "corruption", "terror financing", "chit fund", "cyber attack", "data breach",
    "hacked", "ransomware", "financial fraud", "cheated investors"
]
MEDIUM_RISK_KEYWORDS = [
    "investigation", "probe", "notice", "defaulter", "cheating", "complaint",
    "allegation", "accused", "suspicious", "SEBI", "RBI action", "revenue shrinks",
    "tax evasion", "GST fraud", "insolvency", "NCLT", "blacklist", "losses double",
    "regulatory action", "penalty", "shutdown", "closed down", "wound up"
]
LOW_RISK_KEYWORDS = [
    "dispute", "lawsuit", "litigation", "civil case", "court", "arbitration",
    "fine", "warning", "show cause", "NPA", "loan default", "debt", "layoffs"
]
TRUSTED_DOMAINS = [
    "timesofindia.com", "thehindu.com", "economictimes.indiatimes.com",
    "ndtv.com", "hindustantimes.com", "livemint.com", "businessstandard.com",
    "indianexpress.com", "financialexpress.com", "moneycontrol.com",
    "thewire.in", "scroll.in", "theprint.in", "news18.com",
    "entrackr.com", "inc42.com", "yourstory.com", "medianama.com",
    "cnbctv18.com", "zeebiz.com"
]


# ─── RELEVANCE CHECK — core fix for false positives ──────────────────────────

def is_relevant(title: str, full_name: str, company_name: str = "") -> tuple[bool, str]:
    """
    Returns (is_relevant, reason).
    Article must mention either the person's name or company name to be counted.
    """
    title_lower   = title.lower()
    name_parts    = [p.lower() for p in full_name.strip().split() if len(p) > 2]
    company_lower = company_name.lower().strip() if company_name else ""

    # Check full name (exact)
    if full_name.lower() in title_lower:
        return True, f"full name match: '{full_name}'"

    # Check company name (exact)
    if company_lower and company_lower in title_lower:
        return True, f"company match: '{company_name}'"

    # Check first + last name together (handles middle name cases)
    if len(name_parts) >= 2:
        first = name_parts[0]
        last  = name_parts[-1]
        if first in title_lower and last in title_lower:
            return True, f"first+last name match: '{first} ... {last}'"

    return False, "no name/company match"


# ─── SCORING ──────────────────────────────────────────────────────────────────

def score_article(title: str, domain: str) -> tuple:
    t = title.lower()
    score, matched = 0, []

    for kw in HIGH_RISK_KEYWORDS:
        if kw.lower() in t:
            score += 20
            matched.append({"keyword": kw, "severity": "HIGH"})

    for kw in MEDIUM_RISK_KEYWORDS:
        if kw.lower() in t:
            score += 10
            matched.append({"keyword": kw, "severity": "MEDIUM"})

    for kw in LOW_RISK_KEYWORDS:
        if kw.lower() in t:
            score += 5
            matched.append({"keyword": kw, "severity": "LOW"})

    # Trusted source bonus
    if any(d in domain for d in TRUSTED_DOMAINS):
        score += 10

    score = min(score, 100)

    if score >= 60:   level = "HIGH"
    elif score >= 30: level = "MEDIUM"
    elif score > 0:   level = "LOW"
    else:             level = "CLEAR"

    return score, level, matched


def extract_domain(url: str) -> str:
    try:
        return urllib.parse.urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


# ─── SOURCE 1: GOOGLE NEWS RSS ────────────────────────────────────────────────

async def fetch_google_news(query: str) -> list:
    encoded = urllib.parse.quote(query)
    url     = f"{GNEWS_RSS_BASE}?q={encoded}&hl=en-IN&gl=IN&ceid=IN:en"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        try:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            soup  = BeautifulSoup(resp.text, "lxml-xml")
            items = soup.find_all("item")
            articles = []

            for item in items:
                title      = item.find("title").get_text(strip=True)  if item.find("title")   else ""
                link       = item.find("link").get_text(strip=True)   if item.find("link")    else ""
                pubdate    = item.find("pubDate").get_text(strip=True) if item.find("pubDate") else ""
                source_tag = item.find("source")
                source     = source_tag.get_text(strip=True) if source_tag else ""

                try:
                    dt       = datetime.strptime(pubdate, "%a, %d %b %Y %H:%M:%S %Z")
                    date_str = dt.strftime("%d %b %Y")
                except Exception:
                    date_str = pubdate[:16] if pubdate else "-"

                articles.append({
                    "title" : title,
                    "url"   : link,
                    "domain": extract_domain(link),
                    "date"  : date_str,
                    "source": f"Google News ({source})"
                })

            return articles

        except Exception as e:
            print(f"    [Google News ERROR] {e}")
            return []


# ─── SOURCE 2: GDELT ──────────────────────────────────────────────────────────

async def fetch_gdelt_with_retry(query: str, start_date: str, end_date: str, max_retries: int = 3) -> list:
    params = {
        "query"         : query,
        "mode"          : "artlist",
        "maxrecords"    : "250",
        "startdatetime" : start_date,
        "enddatetime"   : end_date,
        "sourcecountry" : "IN",
        "sourcelang"    : "english",
        "format"        : "json"
    }

    for attempt in range(1, max_retries + 1):
        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                resp = await client.get(GDELT_BASE_URL, params=params)

                if resp.status_code == 429:
                    wait = attempt * 8
                    print(f"    [429] Rate limited. Waiting {wait}s (attempt {attempt}/{max_retries})...")
                    await asyncio.sleep(wait)
                    continue

                resp.raise_for_status()
                articles = resp.json().get("articles", [])
                print(f"    [OK] {len(articles)} articles from GDELT")
                return articles

            except Exception as e:
                print(f"    [GDELT ERROR] {e}")
                if attempt < max_retries:
                    await asyncio.sleep(attempt * 5)

    print(f"    [GDELT FAILED] Skipping.")
    return []


def gdelt_to_standard(article: dict) -> dict:
    seendate = article.get("seendate", "")
    try:
        date_str = datetime.strptime(seendate, "%Y%m%d%H%M%S").strftime("%d %b %Y")
    except Exception:
        date_str = seendate[:8] if seendate else "-"
    return {
        "title" : article.get("title", ""),
        "url"   : article.get("url", ""),
        "domain": article.get("domain", ""),
        "date"  : date_str,
        "source": "GDELT"
    }


# ─── QUERY BUILDERS ───────────────────────────────────────────────────────────

def build_gnews_queries(full_name, company_name=None, location=None):
    risk = 'fraud OR scam OR arrested OR ED OR PMLA OR FIR OR investigation OR cheating OR "cyber attack" OR "data breach" OR "money laundering"'
    queries = []

    # Q1: name + risk + location
    q1 = f'"{full_name}" ({risk})'
    if location:
        q1 += f' {location}'
    queries.append(("gnews_name_risk", q1))

    # Q2: company + risk
    if company_name:
        queries.append(("gnews_company_risk", f'"{company_name}" ({risk})'))

    # Q3: name + company (no risk filter — catches financial/regulatory news)
    if company_name:
        queries.append(("gnews_name_company_all", f'"{full_name}" "{company_name}"'))

    # Q4: company standalone (catches company news even without person's name)
    if company_name:
        queries.append(("gnews_company_all", f'"{company_name}"'))

    return queries


def build_gdelt_queries(full_name, company_name=None, location=None):
    risk_block = (
        "fraud OR scam OR arrested OR ED OR PMLA OR FEMA OR "
        "\"money laundering\" OR CBI OR FIR OR corruption OR chargesheet"
    )
    queries = []

    q1 = f'"{full_name}" ({risk_block})'
    if location:
        q1 += f' "{location}"'
    queries.append(("gdelt_name", q1))

    if company_name:
        queries.append(("gdelt_company", f'"{company_name}" ({risk_block})'))

    return queries


# ─── DEDUP ────────────────────────────────────────────────────────────────────

def deduplicate(articles: list) -> list:
    seen, unique = set(), []
    for a in articles:
        url = a.get("url", "")
        if url and url not in seen:
            seen.add(url)
            unique.append(a)
    return unique


# ─── RISK COMPUTE ─────────────────────────────────────────────────────────────

def compute_risk(scored: list) -> tuple:
    high   = sum(1 for a in scored if a["level"] == "HIGH")
    medium = sum(1 for a in scored if a["level"] == "MEDIUM")
    low    = sum(1 for a in scored if a["level"] == "LOW")

    if high >= 3:        s, r = 90, "🔴 HIGH"
    elif high >= 1:      s, r = min(70 + high * 5, 90), "🔴 HIGH"
    elif medium >= 3:    s, r = 55, "🟡 MEDIUM"
    elif medium >= 1:    s, r = min(35 + medium * 5, 60), "🟡 MEDIUM"
    elif low >= 1:       s, r = 20, "🟢 LOW"
    else:                s, r = 0,  "✅ CLEAR"

    return s, r, high, medium, low


# ─── MAIN SCREENING ───────────────────────────────────────────────────────────

async def run_screening(
    full_name     : str,
    fathers_name  : str = "",
    company_name  : str = "",
    location      : str = "",
    pan_number    : str = "",
    aadhaar_last4 : str = "",
    years_back    : int = 5
):
    print(f"\n{'='*65}")
    print(f"  ADVERSE MEDIA SCREENING")
    print(f"{'='*65}")
    print(f"  Name     : {full_name}")
    if company_name : print(f"  Company  : {company_name}")
    if location     : print(f"  Location : {location}")
    if pan_number   : print(f"  PAN      : {pan_number}")
    print(f"  Period   : Last {years_back} year(s)")
    print(f"{'='*65}")

    all_raw = []

    # ── STEP 1: Google News RSS ────────────────────────────────────────────
    print(f"\n  [1/2] Google News RSS...")
    gnews_queries = build_gnews_queries(
        full_name    = full_name.strip(),
        company_name = company_name.strip() or None,
        location     = location.strip() or None
    )

    for i, (label, query) in enumerate(gnews_queries, 1):
        print(f"    Query {i}/{len(gnews_queries)} [{label}]")
        print(f"    → {query[:95]}")
        articles = await fetch_google_news(query)
        print(f"    → {len(articles)} raw articles fetched")
        all_raw.extend(articles)
        if i < len(gnews_queries):
            await asyncio.sleep(1)

    # ── STEP 2: GDELT historical ───────────────────────────────────────────
    print(f"\n  [2/2] GDELT historical archive...")
    years_back = min(max(years_back, 1), 10)
    end_dt     = datetime.utcnow()
    start_dt   = end_dt - timedelta(days=365 * years_back)
    start_date = start_dt.strftime("%Y%m%d%H%M%S")
    end_date   = end_dt.strftime("%Y%m%d%H%M%S")

    gdelt_queries = build_gdelt_queries(
        full_name    = full_name.strip(),
        company_name = company_name.strip() or None,
        location     = location.strip() or None
    )

    for i, (label, query) in enumerate(gdelt_queries, 1):
        print(f"    Query {i}/{len(gdelt_queries)} [{label}]")
        print(f"    → {query[:95]}")
        articles = await fetch_gdelt_with_retry(query, start_date, end_date)
        all_raw.extend([gdelt_to_standard(a) for a in articles])
        if i < len(gdelt_queries):
            print(f"    Waiting 8s before next GDELT query...")
            await asyncio.sleep(8)

    # ── Dedup ──────────────────────────────────────────────────────────────
    unique = deduplicate(all_raw)
    print(f"\n  Total raw     : {len(all_raw)}")
    print(f"  After dedup   : {len(unique)}")

    # ── Relevance filter — KEY FIX ─────────────────────────────────────────
    relevant_articles = []
    filtered_out      = []

    for a in unique:
        relevant, reason = is_relevant(
            title        = a.get("title", ""),
            full_name    = full_name.strip(),
            company_name = company_name.strip()
        )
        if relevant:
            a["relevance_reason"] = reason
            relevant_articles.append(a)
        else:
            filtered_out.append(a.get("title", "")[:70])

    print(f"  Relevant hits : {len(relevant_articles)}  (filtered out {len(filtered_out)} unrelated articles)")

    if filtered_out:
        print(f"\n  Filtered out (false positives):")
        for t in filtered_out[:5]:
            print(f"    ✗ {t}")
        if len(filtered_out) > 5:
            print(f"    ... and {len(filtered_out) - 5} more")

    # ── Score ──────────────────────────────────────────────────────────────
    scored = []
    for a in relevant_articles:
        s, level, matched = score_article(a.get("title", ""), a.get("domain", ""))

        # Even if score=0 (no risk keywords), still flag it as LOW
        # because it passed the relevance filter — any news is worth noting
        if s == 0:
            s     = 5
            level = "LOW"
            matched = [{"keyword": "general mention", "severity": "LOW"}]

        scored.append({
            **a,
            "score"   : s,
            "level"   : level,
            "keywords": [m["keyword"] for m in matched]
        })

    scored.sort(key=lambda x: x["score"], reverse=True)
    overall_score, overall_risk, high, medium, low = compute_risk(scored)

    # ── Print result ───────────────────────────────────────────────────────
    print(f"\n  ┌─ RESULT ──────────────────────────────────────────────┐")
    print(f"  │  Risk    : {overall_risk:<52}│")
    print(f"  │  Score   : {overall_score}/100{'':<50}│")
    print(f"  │  Hits    : {len(scored)} relevant  (HIGH:{high}  MEDIUM:{medium}  LOW:{low}){'':<20}│")
    print(f"  └───────────────────────────────────────────────────────┘")

    if scored:
        print(f"\n  {'#':<4} {'RISK':<8} {'SC':<5} {'DATE':<14} {'SOURCE':<30} KEYWORDS")
        print(f"  {'-'*90}")
        for i, a in enumerate(scored, 1):
            kws   = ", ".join(a["keywords"][:3])
            src   = a["domain"][:28]
            title = a["title"][:72]
            print(f"  [{i:<2}] {a['level']:<8} {a['score']:<5} {a['date']:<14} {src:<30} {kws}")
            print(f"       {title}")
            print(f"       {a['url']}")
            print()
    else:
        print(f"\n  No adverse media found for this entity.")

    print(f"\n{'='*65}\n")

    return {
        "overall_score": overall_score,
        "overall_risk" : overall_risk,
        "hits"         : len(scored),
        "articles"     : scored
    }


# ─── EDIT MERCHANT HERE ──────────────────────────────────────────────────────

MERCHANT = {
    "full_name"    : "Ravi Gupta",
    "fathers_name" : "",
    "company_name" : "Safexpay Technologies",
    "location"     : "Mumbai",
    "pan_number"   : "",
    "aadhaar_last4": "",
    "years_back"   : 4
}

if __name__ == "__main__":
    asyncio.run(run_screening(**MERCHANT))