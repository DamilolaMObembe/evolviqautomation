"""Collect AI / automation business analyst jobs and news for evolviqautomation.com.

Runs daily on GitHub Actions. Writes data/jobs.json and data/news.json.
Job sources: Remotive (remote jobs, no key) and Adzuna (country jobs, needs
ADZUNA_APP_ID and ADZUNA_APP_KEY repository secrets; skipped if missing).
News source: Google News RSS search (headline, publication, date, link only).
"""
import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

UA = {"User-Agent": "EvolvIQ-JobRadar/1.0 (+https://evolviqautomation.com)"}
NOW = datetime.now(timezone.utc)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ROLE_PHRASES = [
    "AI business analyst",
    "automation business analyst",
    "RPA business analyst",
    "intelligent automation business analyst",
    "process automation analyst",
]
NEWS_QUERIES = [
    '"AI business analyst"',
    '"business analyst" AI automation',
    '"RPA business analyst" OR "automation business analyst"',
    '"business analysts" "AI agents"',
]


def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def clean(text):
    text = re.sub(r"<[^>]+>", "", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def role_of(title):
    t = title.lower()
    if "rpa" in t or "robotic process" in t:
        return "RPA"
    if "intelligent automation" in t:
        return "Intelligent Automation"
    if "automation" in t:
        return "Automation"
    if re.search(r"\bai\b|artificial intelligence|machine learning|\bgenai\b|\bllm\b", t):
        return "AI"
    return "Business Analyst"


def relevant(title):
    t = title.lower()
    if "analyst" not in t and "analysis" not in t:
        return False
    return bool(re.search(r"business|process|\bba\b|automation|rpa|\bai\b|systems", t))


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def remotive():
    jobs = []
    seen = set()
    for q in ["business analyst", "process analyst", "automation analyst"]:
        try:
            data = json.loads(get("https://remotive.com/api/remote-jobs?search=" + urllib.parse.quote(q)))
        except Exception as e:  # keep going if one source fails
            print("remotive failed", q, e)
            continue
        for j in data.get("jobs", []):
            title = clean(j.get("title"))
            if not relevant(title) or j.get("url") in seen:
                continue
            seen.add(j.get("url"))
            try:
                dt = datetime.fromisoformat(j["publication_date"].replace("Z", "")).replace(tzinfo=timezone.utc)
            except Exception:
                dt = NOW
            jobs.append({
                "title": title,
                "company": clean(j.get("company_name")),
                "location": clean(j.get("candidate_required_location")) or "Remote",
                "country": "Remote",
                "date": iso(dt),
                "url": j.get("url"),
                "role": role_of(title),
                "source": "Remotive",
            })
    return jobs


ADZUNA_COUNTRIES = {"us": "United States", "gb": "United Kingdom", "ca": "Canada", "za": "South Africa"}


def adzuna():
    app_id, app_key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        print("Adzuna keys not set; skipping country listings")
        return []
    jobs = []
    for cc, name in ADZUNA_COUNTRIES.items():
        for phrase in ROLE_PHRASES:
            params = urllib.parse.urlencode({
                "app_id": app_id, "app_key": app_key, "what_phrase": phrase,
                "results_per_page": 20, "max_days_old": 30, "sort_by": "date",
                "content-type": "application/json",
            })
            try:
                data = json.loads(get(f"https://api.adzuna.com/v1/api/jobs/{cc}/search/1?{params}"))
            except Exception as e:
                print("adzuna failed", cc, phrase, e)
                continue
            for j in data.get("results", []):
                title = clean(j.get("title"))
                if not relevant(title):
                    continue
                try:
                    dt = datetime.fromisoformat(j["created"].replace("Z", "")).replace(tzinfo=timezone.utc)
                except Exception:
                    dt = NOW
                jobs.append({
                    "title": title,
                    "company": clean((j.get("company") or {}).get("display_name")),
                    "location": clean((j.get("location") or {}).get("display_name")) or name,
                    "country": name,
                    "date": iso(dt),
                    "url": j.get("redirect_url"),
                    "role": role_of(title),
                    "source": "Adzuna",
                })
    return jobs


def news():
    items, seen = [], set()
    for q in NEWS_QUERIES:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": q + " when:60d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
        try:
            root = ET.fromstring(get(url))
        except Exception as e:
            print("news failed", q, e)
            continue
        for it in root.iter("item"):
            title = clean(it.findtext("title"))
            src_el = it.find("source")
            source = clean(src_el.text) if src_el is not None else ""
            if source and title.endswith(" - " + source):
                title = title[: -len(" - " + source)]
            key = re.sub(r"\W+", "", title.lower())[:80]
            if not title or key in seen:
                continue
            seen.add(key)
            try:
                dt = parsedate_to_datetime(it.findtext("pubDate"))
            except Exception:
                dt = NOW
            if dt < NOW - timedelta(days=60):
                continue
            items.append({"title": title, "source": source, "date": iso(dt), "url": it.findtext("link")})
    items.sort(key=lambda x: x["date"], reverse=True)
    return items[:40]


def write(name, payload):
    path = os.path.join(ROOT, "data", name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)


def main():
    jobs, seen = [], set()
    for j in remotive() + adzuna():
        key = (j["title"].lower(), j["company"].lower(), j["country"])
        if not j.get("url") or key in seen:
            continue
        seen.add(key)
        jobs.append(j)
    cutoff = iso(NOW - timedelta(days=45))
    jobs = sorted([j for j in jobs if j["date"] >= cutoff], key=lambda x: x["date"], reverse=True)[:200]
    write("jobs.json", {"updated": iso(NOW), "jobs": jobs})
    write("news.json", {"updated": iso(NOW), "items": news()})
    print(f"{len(jobs)} jobs written")


if __name__ == "__main__":
    main()
