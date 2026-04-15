"""
Standalone test for adverse media screening — no MCP server needed.
Run: python test_adverse_media.py

Install deps first:
    pip install httpx
"""

import asyncio
import json
from datetime import datetime, timedelta
from typing import Optional
import httpx


GDELT_BASE_URL = "https://api.gdeltproject.org/api/v2/doc/doc"

HIGH_RISK_KEYWORDS = [
    "ED", "PMLA", "FEMA", "arrested", "money laundering", "fraud", "scam",
    "enforcement directorate", "CBI", "chargesheet", "FIR", "criminal",
    "convicted", "hawala", "benami", "ponzi", "embezzlement", "bribery",
    "corruption", "terror financing", "chit fund"
]
MEDIUM_RISK_KEYWORDS = [
    "investigation", "probe", "notice", "defaulter", "cheating", "complaint",
    "allegation", "accused", "suspicious", "SEBI", "RBI action",
    "tax evasion", "GST fraud", "insolvency", "NCLT", "blacklist"
]
LOW_RISK_KEYWORDS = [
    "dispute", "lawsuit", "litigation", "civil case", "court", "arbitration",
    "penalty", "fine", "warning", "show cause", "NPA", "loan default"
]
TRUSTED_INDIAN_DOMAINS = [
    "timesofindia.com", "thehindu.com", "economictimes.indiatimes.com",
    "ndtv.com", "hindustantimes.com", "livemint.com", "businessstandard.com",
    "indianexpress.com", "financialexpress.com", "moneycontrol.com",
    "thewire.in", "scroll.in", "theprint.in", "news18.com"
]


def build_query_variants(full_name, fathers_name=None, company_name=None, location=None, pan_number=None):
    risk_block = (
        "fraud OR scam OR arrested OR ED OR PMLA OR FEMA OR "
        "\"money laundering\" OR CBI OR FIR OR defaulter OR cheating OR "
        "embezzlement OR corruption OR investigation OR chargesheet"
    )
    queries = []

    q1 = f'"{full_name}" ({risk_block})'
    if location:
        q1 += f' "{location}"'
    queries.append(("name_risk", q1))

    if company_name:
        queries.append(("name_company", f'"{full_name}" "{company_name}" ({risk_block})'))

    if fathers_name:
        queries.append(("name_father", f'"{full_name}" "{fathers_name}" ({risk_block})'))

    if pan_number:
        queries.append(("pan_risk", f'"{pan_number}" ({risk_block})'))

    if company_name:
        q5 = f'"{company_name}" ({risk_block})'
        if location:
            q5 += f' "{location}"'
        queries.append(("company_risk", q5))

    return queries


def score_article(title, domain):
    title_lower = title.lower()
    score = 0
    matched = []

    for kw in HIGH_RISK_KEYWORDS:
        if kw.lower() in title_lower:
            score += 20
            matched.append({"keyword": kw, "severity": "HIGH"})

    for kw in MEDIUM_RISK_KEYWORDS:
        if kw.lower() in title_lower:
            score += 10
            matched.append({"keyword": kw, "severity": "MEDIUM"})

    for kw in LOW_RISK_KEYWORDS:
        if kw.lower() in title_lower:
            score += 5
            matched.append({"keyword": kw, "severity": "LOW"})

    if any(d in domain for d in TRUSTED_INDIAN_DOMAINS):
        score += 10

    score = min(score, 100)

    if score >= 60:
        risk_level = "HIGH"
    elif score >= 30:
        risk_level = "MEDIUM"
    elif score > 0:
        risk_level = "LOW"
    else:
        risk_level = "CLEAR"

    return score, risk_level, matched


def parse_date(date_str):
    try:
        return datetime.strptime(date_str, "%Y%m%d%H%M%S").strftime("%d %b %Y")
    except Exception:
        return date_str


async def fetch_gdelt(query, start_date, end_date):
    params = {
        "query": query,
        "mode": "artlist",
        "maxrecords": "250",
        "startdatetime": start_date,
        "enddatetime": end_date,
        "sourcecountry": "IN",
        "sourcelang": "english",
        "format": "json"
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            resp = await client.get(GDELT_BASE_URL, params=params)
            resp.raise_for_status()
            return resp.json().get("articles", [])
        except Exception as e:
            print(f"  [ERROR] GDELT fetch failed: {e}")
            return []


async def run_screening(
    full_name: str,
    fathers_name: str = "",
    company_name: str = "",
    location: str = "",
    pan_number: str = "",
    aadhaar_last4: str = "",
    years_back: int = 5
):
    print(f"\n{'='*60}")
    print(f"  ADVERSE MEDIA SCREENING")
    print(f"{'='*60}")
    print(f"  Name         : {full_name}")
    print(f"  Father's Name: {fathers_name or '-'}")
    print(f"  Company      : {company_name or '-'}")
    print(f"  Location     : {location or '-'}")
    print(f"  PAN          : {pan_number or '-'}")
    print(f"  Aadhaar Last4: {aadhaar_last4 or '-'}")
    print(f"  Years Back   : {years_back}")
    print(f"{'='*60}\n")

    years_back = min(max(years_back, 1), 10)
    end_dt     = datetime.utcnow()
    start_dt   = end_dt - timedelta(days=365 * years_back)
    start_date = start_dt.strftime("%Y%m%d%H%M%S")
    end_date   = end_dt.strftime("%Y%m%d%H%M%S")

    query_variants = build_query_variants(
        full_name    = full_name.strip(),
        fathers_name = fathers_name.strip() or None,
        company_name = company_name.strip() or None,
        location     = location.strip() or None,
        pan_number   = pan_number.strip() or None
    )

    print(f"  Running {len(query_variants)} query variant(s)...")

    tasks   = [fetch_gdelt(q, start_date, end_date) for (_, q) in query_variants]
    results = await asyncio.gather(*tasks)

    all_articles = [a for batch in results for a in batch]

    # Deduplicate
    seen, unique = set(), []
    for a in all_articles:
        url = a.get("url", "")
        if url and url not in seen:
            seen.add(url)
            unique.append(a)

    print(f"  Total fetched : {len(all_articles)}")
    print(f"  After dedup   : {len(unique)}\n")

    # Score
    scored = []
    for article in unique:
        title    = article.get("title", "")
        url      = article.get("url", "")
        domain   = article.get("domain", "")
        seendate = article.get("seendate", "")
        score, risk_level, matched = score_article(title, domain)

        if score > 0:
            scored.append({
                "title"           : title,
                "url"             : url,
                "domain"          : domain,
                "published_date"  : parse_date(seendate),
                "risk_score"      : score,
                "risk_level"      : risk_level,
                "matched_keywords": matched
            })

    scored.sort(key=lambda x: x["risk_score"], reverse=True)

    # Overall risk
    high_hits   = sum(1 for a in scored if a["risk_level"] == "HIGH")
    medium_hits = sum(1 for a in scored if a["risk_level"] == "MEDIUM")
    low_hits    = sum(1 for a in scored if a["risk_level"] == "LOW")

    if high_hits >= 3:
        overall_score = 90
    elif high_hits >= 1:
        overall_score = min(70 + high_hits * 5, 90)
    elif medium_hits >= 3:
        overall_score = 55
    elif medium_hits >= 1:
        overall_score = min(35 + medium_hits * 5, 60)
    elif low_hits >= 1:
        overall_score = 20
    else:
        overall_score = 0

    if overall_score >= 70:
        overall_risk = "HIGH"
    elif overall_score >= 40:
        overall_risk = "MEDIUM"
    elif overall_score >= 10:
        overall_risk = "LOW"
    else:
        overall_risk = "CLEAR"

    # Print results
    print(f"  ── RISK SUMMARY ──────────────────────────────────")
    print(f"  Overall Score : {overall_score}/100")
    print(f"  Risk Level    : {overall_risk}")
    print(f"  Relevant Hits : {len(scored)}  (HIGH: {high_hits}, MEDIUM: {medium_hits}, LOW: {low_hits})")
    print(f"  ──────────────────────────────────────────────────\n")

    if scored:
        print(f"  ── TOP ARTICLES ──────────────────────────────────")
        for i, a in enumerate(scored[:10], 1):
            kw_list = ", ".join(k["keyword"] for k in a["matched_keywords"][:3])
            print(f"\n  [{i}] [{a['risk_level']}] Score: {a['risk_score']}")
            print(f"       {a['title']}")
            print(f"       {a['domain']}  |  {a['published_date']}")
            print(f"       Keywords: {kw_list}")
            print(f"       URL: {a['url']}")
    else:
        print("  No adverse media found for this entity.")

    print(f"\n{'='*60}\n")

    return {
        "screening_id"  : f"SCR-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
        "overall_score" : overall_score,
        "overall_risk"  : overall_risk,
        "relevant_hits" : len(scored),
        "high_hits"     : high_hits,
        "medium_hits"   : medium_hits,
        "low_hits"      : low_hits,
        "articles"      : scored
    }


# ─── EDIT YOUR TEST CASES HERE ───────────────────────────────
TEST_CASES = [
    {
        "full_name"    : "Rajesh Kumar Sharma",
        "fathers_name" : "",
        "company_name" : "",
        "location"     : "Mumbai",
        "pan_number"   : "",
        "aadhaar_last4": "",
        "years_back"   : 5
    },
    # Add more test cases below:
    # {
    #     "full_name"    : "Nirav Modi",
    #     "company_name" : "Firestar Diamond",
    #     "location"     : "Mumbai",
    #     "years_back"   : 7
    # },
]


async def main():
    for tc in TEST_CASES:
        await run_screening(**tc)


if __name__ == "__main__":
    asyncio.run(main())