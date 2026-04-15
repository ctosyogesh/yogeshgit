"""
Test data for adverse media screening.
Run: python test_with_data.py

Install deps: pip install httpx
"""

import asyncio
import httpx
from datetime import datetime, timedelta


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


# ─────────────────────────────────────────────────────────────────────────────
# TEST CASES
# Mix of HIGH risk (known public fraud cases), MEDIUM risk, and CLEAR cases
# ─────────────────────────────────────────────────────────────────────────────

TEST_CASES = [

    # ── HIGH RISK — known public fraud cases (should return hits) ──────────

    {
        "label"        : "TEST-01 | Expected: HIGH RISK",
        "full_name"    : "Nirav Modi",
        "fathers_name" : "",
        "company_name" : "Firestar Diamond",
        "location"     : "Mumbai",
        "pan_number"   : "",
        "aadhaar_last4": "",
        "years_back"   : 7
    },
    {
        "label"        : "TEST-02 | Expected: HIGH RISK",
        "full_name"    : "Mehul Choksi",
        "fathers_name" : "",
        "company_name" : "Gitanjali Gems",
        "location"     : "Mumbai",
        "pan_number"   : "",
        "aadhaar_last4": "",
        "years_back"   : 7
    },
    {
        "label"        : "TEST-03 | Expected: HIGH RISK",
        "full_name"    : "Vijay Mallya",
        "fathers_name" : "",
        "company_name" : "Kingfisher Airlines",
        "location"     : "Bangalore",
        "pan_number"   : "",
        "aadhaar_last4": "",
        "years_back"   : 7
    },
    {
        "label"        : "TEST-04 | Expected: HIGH RISK",
        "full_name"    : "Subrata Roy",
        "fathers_name" : "",
        "company_name" : "Sahara Group",
        "location"     : "Lucknow",
        "pan_number"   : "",
        "aadhaar_last4": "",
        "years_back"   : 7
    },

    # ── MEDIUM RISK — regulatory/legal issues ─────────────────────────────

    {
        "label"        : "TEST-05 | Expected: MEDIUM RISK",
        "full_name"    : "Ramalinga Raju",
        "fathers_name" : "",
        "company_name" : "Satyam Computer",
        "location"     : "Hyderabad",
        "pan_number"   : "",
        "aadhaar_last4": "",
        "years_back"   : 5
    },
    {
        "label"        : "TEST-06 | Expected: MEDIUM RISK",
        "full_name"    : "Chanda Kochhar",
        "fathers_name" : "",
        "company_name" : "ICICI Bank",
        "location"     : "Mumbai",
        "pan_number"   : "",
        "aadhaar_last4": "",
        "years_back"   : 5
    },

    # ── CLEAR — common names / clean merchants (low or no hits expected) ──

    {
        "label"        : "TEST-07 | Expected: CLEAR / LOW",
        "full_name"    : "Rajesh Kumar",
        "fathers_name" : "Suresh Kumar",
        "company_name" : "Kumar Traders",
        "location"     : "Delhi",
        "pan_number"   : "ABCPK1234R",
        "aadhaar_last4": "7891",
        "years_back"   : 3
    },
    {
        "label"        : "TEST-08 | Expected: CLEAR",
        "full_name"    : "Priya Sharma",
        "fathers_name" : "Ramesh Sharma",
        "company_name" : "Sharma Enterprises",
        "location"     : "Pune",
        "pan_number"   : "BCDPS5678T",
        "aadhaar_last4": "4321",
        "years_back"   : 2
    },

    # ── EDGE CASES ─────────────────────────────────────────────────────────

    {
        "label"        : "TEST-09 | Edge: company only, no person hits expected",
        "full_name"    : "Amit Verma",
        "fathers_name" : "",
        "company_name" : "IL&FS",
        "location"     : "Mumbai",
        "pan_number"   : "",
        "aadhaar_last4": "",
        "years_back"   : 5
    },
    {
        "label"        : "TEST-10 | Edge: very common name, noise expected",
        "full_name"    : "Rahul Gandhi",
        "fathers_name" : "",
        "company_name" : "",
        "location"     : "",
        "pan_number"   : "",
        "aadhaar_last4": "",
        "years_back"   : 3
    },
]


# ─────────────────────────────────────────────────────────────────────────────
# CORE LOGIC (same as adverse_media.py, inlined for standalone testing)
# ─────────────────────────────────────────────────────────────────────────────

def build_queries(full_name, fathers_name=None, company_name=None, location=None, pan_number=None):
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
    t = title.lower()
    score, matched = 0, []
    for kw in HIGH_RISK_KEYWORDS:
        if kw.lower() in t:
            score += 20
            matched.append(kw)
    for kw in MEDIUM_RISK_KEYWORDS:
        if kw.lower() in t:
            score += 10
            matched.append(kw)
    for kw in LOW_RISK_KEYWORDS:
        if kw.lower() in t:
            score += 5
            matched.append(kw)
    if any(d in domain for d in TRUSTED_INDIAN_DOMAINS):
        score += 10
    score = min(score, 100)
    if score >= 60:   level = "HIGH"
    elif score >= 30: level = "MEDIUM"
    elif score > 0:   level = "LOW"
    else:             level = "CLEAR"
    return score, level, matched


async def fetch_gdelt(query, start_date, end_date):
    params = {
        "query": query, "mode": "artlist", "maxrecords": "250",
        "startdatetime": start_date, "enddatetime": end_date,
        "sourcecountry": "IN", "sourcelang": "english", "format": "json"
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            r = await client.get(GDELT_BASE_URL, params=params)
            r.raise_for_status()
            return r.json().get("articles", [])
        except Exception as e:
            print(f"    [GDELT ERROR] {e}")
            return []


async def run_single(tc):
    label        = tc.get("label", "")
    full_name    = tc["full_name"]
    fathers_name = tc.get("fathers_name", "")
    company_name = tc.get("company_name", "")
    location     = tc.get("location", "")
    pan_number   = tc.get("pan_number", "")
    aadhaar_last4= tc.get("aadhaar_last4", "")
    years_back   = tc.get("years_back", 5)

    print(f"\n{'='*65}")
    print(f"  {label}")
    print(f"{'='*65}")
    print(f"  Name     : {full_name}  |  Company: {company_name or '-'}")
    print(f"  Location : {location or '-'}  |  PAN: {pan_number or '-'}  |  Years: {years_back}")

    end_dt     = datetime.utcnow()
    start_dt   = end_dt - timedelta(days=365 * years_back)
    start_date = start_dt.strftime("%Y%m%d%H%M%S")
    end_date   = end_dt.strftime("%Y%m%d%H%M%S")

    queries = build_queries(
        full_name    = full_name.strip(),
        fathers_name = fathers_name.strip() or None,
        company_name = company_name.strip() or None,
        location     = location.strip() or None,
        pan_number   = pan_number.strip() or None
    )

    print(f"  Queries  : {len(queries)} variant(s) → fetching from GDELT...")

    results     = await asyncio.gather(*[fetch_gdelt(q, start_date, end_date) for (_, q) in queries])
    all_articles = [a for batch in results for a in batch]

    seen, unique = set(), []
    for a in all_articles:
        url = a.get("url", "")
        if url and url not in seen:
            seen.add(url)
            unique.append(a)

    scored = []
    for a in unique:
        s, level, matched = score_article(a.get("title", ""), a.get("domain", ""))
        if s > 0:
            scored.append({
                "title"   : a.get("title", ""),
                "url"     : a.get("url", ""),
                "domain"  : a.get("domain", ""),
                "date"    : a.get("seendate", "")[:8],
                "score"   : s,
                "level"   : level,
                "keywords": matched
            })

    scored.sort(key=lambda x: x["score"], reverse=True)

    high   = sum(1 for a in scored if a["level"] == "HIGH")
    medium = sum(1 for a in scored if a["level"] == "MEDIUM")
    low    = sum(1 for a in scored if a["level"] == "LOW")

    if high >= 3:        overall_score, overall_risk = 90, "🔴 HIGH"
    elif high >= 1:      overall_score, overall_risk = min(70 + high * 5, 90), "🔴 HIGH"
    elif medium >= 3:    overall_score, overall_risk = 55, "🟡 MEDIUM"
    elif medium >= 1:    overall_score, overall_risk = min(35 + medium * 5, 60), "🟡 MEDIUM"
    elif low >= 1:       overall_score, overall_risk = 20, "🟢 LOW"
    else:                overall_score, overall_risk = 0,  "✅ CLEAR"

    print(f"\n  ┌─ RESULT ──────────────────────────────────────────┐")
    print(f"  │  Risk     : {overall_risk:<45}│")
    print(f"  │  Score    : {overall_score}/100{'':<40}│")
    print(f"  │  Hits     : {len(scored)} total  (HIGH:{high}  MEDIUM:{medium}  LOW:{low}){'':<14}│")
    print(f"  └───────────────────────────────────────────────────┘")

    if scored:
        print(f"\n  Top 5 articles:")
        for i, a in enumerate(scored[:5], 1):
            kws = ", ".join(a["keywords"][:3])
            print(f"\n  [{i}] {a['level']} | Score: {a['score']} | {a['date']}")
            print(f"       {a['title'][:80]}")
            print(f"       {a['domain']}  |  Keywords: {kws}")
    else:
        print(f"\n  No adverse media found.")

    return {
        "label"        : label,
        "overall_score": overall_score,
        "overall_risk" : overall_risk,
        "hits"         : len(scored),
        "high"         : high,
        "medium"       : medium,
        "low"          : low
    }


async def main():
    print("\n" + "█"*65)
    print("  ADVERSE MEDIA SCREENING — BATCH TEST")
    print("  GDELT | India | English News")
    print("█"*65)

    summary = []
    for tc in TEST_CASES:
        result = await run_single(tc)
        summary.append(result)
        await asyncio.sleep(1)  # polite delay between GDELT calls

    # Final summary table
    print(f"\n\n{'='*65}")
    print(f"  BATCH SUMMARY")
    print(f"{'='*65}")
    print(f"  {'Label':<35} {'Risk':<12} {'Score':<8} {'Hits'}")
    print(f"  {'-'*60}")
    for r in summary:
        label_short = r["label"].split("|")[0].strip()
        print(f"  {label_short:<35} {r['overall_risk']:<12} {r['overall_score']:<8} {r['hits']}")
    print(f"{'='*65}\n")


if __name__ == "__main__":
    asyncio.run(main())