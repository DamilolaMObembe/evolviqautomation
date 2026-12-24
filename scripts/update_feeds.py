"""Collect AI / automation business analyst jobs and news for evolviqautomation.com.

Runs daily on GitHub Actions. Writes data/jobs.json and data/news.json.
Job sources: Remotive (remote jobs, no key) and Adzuna (country jobs, needs
ADZUNA_APP_ID and ADZUNA_APP_KEY repository secrets; skipped if missing).
News source: Google News RSS search (headline, publication, date, link only).
"""
import html
import time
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
    '"business analyst" AI',
    '"business analysts" automation',
    '"RPA business analyst" OR "automation business analyst"',
    '"business analysis" AI',
    '"intelligent automation" OR "process automation" analyst',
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


SIGNAL = re.compile(
    r"\bai\b|artificial intelligence|\bgenai\b|generative ai|\bllm|machine learning|agentic|ai agent|"
    r"automation|automate|\brpa\b|robotic process|intelligent automation|hyperautomation|"
    r"uipath|blue prism|automation anywhere|power automate|workflow automation|process mining", re.I)
ANALYST = re.compile(
    r"business (systems |process |technical |data )?analyst|business analysis|\bba\b|process analyst|"
    r"automation analyst|rpa (business )?analyst|ai (business )?analyst|requirements analyst|"
    r"process (improvement|excellence) analyst|intelligent automation (analyst|consultant|lead)", re.I)


def relevant(title, desc=""):
    t = title.lower()
    if re.search(r"werkstudent|working student|\bintern\b|internship|praktik|trainee|co-op|\bjunior\b", t):
        return False
    if re.search(r"credit|cyber|security|accountant|engineer|entwickler|developer", t) and "business analyst" not in t:
        return False
    if not ANALYST.search(t):
        return False
    # AI / automation / RPA signal in the title, or clearly in the job description
    if SIGNAL.search(t):
        return True
    d = clean(desc)[:6000]
    return len(SIGNAL.findall(d)) >= 2


def role_from(title, desc=""):
    r = role_of(title)
    if r != "Business Analyst":
        return r
    d = clean(desc).lower()
    if re.search(r"\brpa\b|robotic process|uipath|blue prism|automation anywhere", d):
        return "RPA"
    if re.search(r"intelligent automation", d):
        return "Intelligent Automation"
    if re.search(r"\bai\b|artificial intelligence|genai|machine learning|agentic|llm", d):
        return "AI"
    return "Automation"


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def remotive():
    jobs = []
    seen = set()
    for q in ["business analyst", "automation", "rpa", "process analyst"]:
        try:
            data = json.loads(get("https://remotive.com/api/remote-jobs?search=" + urllib.parse.quote(q)))
        except Exception as e:  # keep going if one source fails
            print("remotive failed", q, e)
            continue
        print("remotive", q, len(data.get("jobs", [])))
        for j in data.get("jobs", []):
            title = clean(j.get("title"))
            desc = j.get("description") or ""
            if not relevant(title, desc) or j.get("url") in seen:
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
                "role": role_from(title, desc),
                "source": "Remotive",
            })
    return jobs


def _job(title, company, location, country, dt, url, source, desc=""):
    return {"title": title, "company": company, "location": location or country, "country": country,
            "date": iso(dt), "url": url, "role": role_from(title, desc), "source": source}


def _ts(v):
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v if v < 1e12 else v / 1000, tz=timezone.utc)
        return datetime.fromisoformat(str(v).replace("Z", "").replace(" ", "T")[:19]).replace(tzinfo=timezone.utc)
    except Exception:
        return NOW


def jobicy():
    out = []
    for tag in ["business analyst", "automation", "rpa", "ai"]:
        try:
            data = json.loads(get("https://jobicy.com/api/v2/remote-jobs?count=50&tag=" + urllib.parse.quote(tag)))
        except Exception as e:
            print("jobicy failed", tag, e); continue
        raw = data.get("jobs", [])
        print("jobicy", tag, len(raw))
        for j in raw:
            t = clean(j.get("jobTitle"))
            d = (j.get("jobDescription") or "") + " " + (j.get("jobExcerpt") or "")
            if relevant(t, d):
                out.append(_job(t, clean(j.get("companyName")), clean(j.get("jobGeo")) or "Remote", "Remote",
                                _ts(j.get("pubDate")), j.get("url"), "Jobicy", d))
    return out


def himalayas():
    out = []
    for q in ["business analyst", "automation analyst", "rpa", "ai business analyst", "process analyst"]:
        try:
            data = json.loads(get("https://himalayas.app/jobs/api/search?q=" + urllib.parse.quote(q)))
        except Exception as e:
            print("himalayas failed", q, e); continue
        raw = data.get("jobs", [])
        print("himalayas", q, len(raw))
        for j in raw:
            t = clean(j.get("title"))
            d = (j.get("description") or "") + " " + (j.get("excerpt") or "")
            if relevant(t, d):
                loc = j.get("locationRestrictions") or []
                loc = ", ".join(loc[:3]) if isinstance(loc, list) else clean(str(loc))
                out.append(_job(t, clean(j.get("companyName")), loc or "Remote", "Remote",
                                _ts(j.get("pubDate")), j.get("applicationLink") or j.get("guid"), "Himalayas", d))
    return out


def arbeitnow():
    out = []
    for page in range(1, 6):
        try:
            data = json.loads(get("https://www.arbeitnow.com/api/job-board-api?page=%d" % page))
        except Exception as e:
            print("arbeitnow failed", page, e); break
        raw = data.get("data", [])
        print("arbeitnow page", page, len(raw))
        for j in raw:
            t = clean(j.get("title"))
            d = j.get("description") or ""
            if relevant(t, d):
                remote = j.get("remote")
                out.append(_job(t, clean(j.get("company_name")), clean(j.get("location")),
                                "Remote" if remote else "Europe", _ts(j.get("created_at")), j.get("url"), "Arbeitnow", d))
    return out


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
                desc = j.get("description") or ""
                if not relevant(title, desc):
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
                    "role": role_from(title, desc),
                    "source": "Adzuna",
                })
    return jobs


def news():
    items, seen = [], set()
    for q in NEWS_QUERIES:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": q + " when:60d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
        root = None
        for attempt in range(3):
            try:
                root = ET.fromstring(get(url))
                break
            except Exception as e:
                print("news retry", q, e)
                time.sleep(8 * (attempt + 1))
        time.sleep(3)
        if root is None:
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
    core = re.compile(r"business analyst|business analysis|\brpa\b|robotic process automation|intelligent automation|"
                      r"process automation|requirements|agentic process", re.I)
    junk = re.compile(r"market size|forecast|stock|shares|revenue model|battery|manufacturers|\bcagr\b|research analyst", re.I)
    picked = [i for i in items if core.search(i["title"]) and not junk.search(i["title"])]
    print("news", len(items), "kept", len(picked))
    return picked[:40]


def write(name, payload):
    path = os.path.join(ROOT, "data", name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)


def main():
    jobs, seen = [], set()
    for j in remotive() + jobicy() + himalayas() + arbeitnow() + adzuna():
        key = (j["title"].lower(), j["company"].lower(), j["country"])
        if not j.get("url") or key in seen:
            continue
        seen.add(key)
        jobs.append(j)
    cutoff = iso(NOW - timedelta(days=45))
    jobs = sorted([j for j in jobs if j["date"] >= cutoff], key=lambda x: x["date"], reverse=True)[:200]
    if jobs:
        write("jobs.json", {"updated": iso(NOW), "jobs": jobs})
    else:
        print("no jobs collected; keeping previous list")
    items = news()
    if items:
        write("news.json", {"updated": iso(NOW), "items": items})
    else:
        print("no news collected; keeping previous list")
    print(f"{len(jobs)} jobs written")


if __name__ == "__main__":
    main()
