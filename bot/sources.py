"""Fetch raw postings from company boards and the SimplifyJobs lists.

Every source returns the same dict shape. Nothing is filtered here.
"""
import html
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests

from . import visa

UA = {"User-Agent": "robotics-jobs-bot (daily job digest)"}

STATES = {n: a for n, a in (p.split(":") for p in (
    "Alabama:AL,Alaska:AK,Arizona:AZ,Arkansas:AR,California:CA,Colorado:CO,Connecticut:CT,"
    "Delaware:DE,Florida:FL,Georgia:GA,Hawaii:HI,Idaho:ID,Illinois:IL,Indiana:IN,Iowa:IA,"
    "Kansas:KS,Kentucky:KY,Louisiana:LA,Maine:ME,Maryland:MD,Massachusetts:MA,Michigan:MI,"
    "Minnesota:MN,Mississippi:MS,Missouri:MO,Montana:MT,Nebraska:NE,Nevada:NV,"
    "New Hampshire:NH,New Jersey:NJ,New Mexico:NM,New York:NY,North Carolina:NC,"
    "North Dakota:ND,Ohio:OH,Oklahoma:OK,Oregon:OR,Pennsylvania:PA,Rhode Island:RI,"
    "South Carolina:SC,South Dakota:SD,Tennessee:TN,Texas:TX,Utah:UT,Vermont:VT,Virginia:VA,"
    "Washington:WA,West Virginia:WV,Wisconsin:WI,Wyoming:WY").split(","))}
ALIASES = {"SF": "San Francisco, CA", "NYC": "New York, NY", "LA": "Los Angeles, CA"}


def get_json(url):
    for attempt in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status()
                return r.json()
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)
    r.raise_for_status()


def clean(text):
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip()


def strip_tags(text):
    return clean(re.sub(r"<[^>]+>", " ", html.unescape(text or "")))


def tidy_location(loc):
    loc = clean(loc)
    loc = ALIASES.get(loc, loc)
    parts = [p.strip() for p in loc.split(",") if p.strip()]
    if len(parts) > 2 and parts[-1] in ("United States", "USA", "US"):
        parts.pop()
    if len(parts) >= 2 and parts[-1] in STATES:
        parts[-1] = STATES[parts[-1]]
    return ", ".join(parts)


def iso_to_ts(s):
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()) if s else 0


def job_key(url):
    """Stable id shared by a board posting and an aggregator link to the same posting."""
    m = re.search(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", url, re.I)
    if m:
        return m[0].lower()
    m = re.search(r"gh_jid=(\d+)", url) or re.search(r"greenhouse\.io/.*?/jobs/(\d+)", url)
    if m:
        return "gh-" + m[1]
    return re.sub(r"^https?://(www\.)?", "", url).split("?")[0].split("#")[0].rstrip("/").lower()


# Only a clear "$low to $high" range counts. A single dollar figure in a job ad is
# too often a bonus, a stipend or a funding round.
_AMT = r"\$\s?(\d{1,3}(?:,\d{3})+|\d{2,3}(?:\.\d{1,2})?)\s?([kK])?"
_RANGE = re.compile(
    _AMT + r"(?:\s?(?:USD|/\s?(?:hr|hour)|per hour|an hour))?\s*(?:-|\u2013|\u2014|to|and)\s*" + _AMT)


def pay_label(lo, hi):
    if 15 <= lo <= hi <= 200:
        f = lambda v: f"{v:.2f}" if v % 1 else f"{v:.0f}"
        body = f"${f(lo)}" + (f" to ${f(hi)}" if hi > lo else "")
        return body + "/hr"
    if 30000 <= lo <= hi <= 500000:
        k = lambda v: f"${v / 1000:.0f}k"
        return k(lo) + (f" to {k(hi)}" if hi > lo else "") + "/yr"
    return None  # monthly, weekly or a stipend: do not guess


def pay_from_text(text):
    found = set()
    for m in _RANGE.finditer(text or ""):
        lo, hi = (float(m[i].replace(",", "")) * (1000 if m[i + 1] else 1) for i in (1, 3))
        if m[4] and not m[2] and lo < 1000:
            lo *= 1000  # "$90-120k"
        after = text[m.end():m.end() + 30]
        if re.match(r"\s?(m|mm|b|bn|million|billion)\b", after, re.I):
            continue
        if hi < 1000 and not re.search(r"/\s?h|hour|\bhr\b", m[0] + after, re.I):
            continue  # small numbers count only when the text says they are hourly
        label = pay_label(lo, hi)
        if label:
            found.add(label)
    # Several different ranges usually means several levels or cities. Say nothing.
    return found.pop() if len(found) == 1 else None


def record(source, company, scope, title, url, posted, locations, **kw):
    return {
        "key": job_key(url), "source": source, "company": clean(company), "scope": scope,
        "title": re.sub(r"\s*[\u2013\u2014]\s*", " - ", clean(title)), "url": url, "posted": int(posted),
        "locations": list(dict.fromkeys(filter(None, map(tidy_location, locations)))),
        "pay": kw.get("pay"), "intern_flag": kw.get("intern_flag", False),
        "feed": kw.get("feed"), "phd_only": kw.get("phd_only", False),
        "visa": visa.read(kw["text"]) if kw.get("text") else None, "visa_read": bool(kw.get("text")),
    }


def greenhouse(company, board, scope):
    d = get_json(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
                 "?content=true&pay_transparency=true")
    out = []
    for j in d["jobs"]:
        labels = {pay_label(p["min_cents"] / 100, p["max_cents"] / 100)
                  for p in j.get("pay_input_ranges") or []
                  if p.get("currency_type") == "USD" and p.get("min_cents") and p.get("max_cents")}
        labels.discard(None)
        pay = labels.pop() if len(labels) == 1 else (
            None if labels else pay_from_text(strip_tags(j.get("content"))))
        out.append(record(f"greenhouse:{board}", company, scope, j["title"], j["absolute_url"],
                          iso_to_ts(j.get("first_published") or j.get("updated_at")),
                          re.split(r"\s*[;|]\s*", (j.get("location") or {}).get("name") or ""),
                          pay=pay, text=visa.plain(j.get("content"))))
    return out


def lever(company, board, scope):
    out = []
    for j in get_json(f"https://api.lever.co/v0/postings/{board}?mode=json"):
        c = j.get("categories") or {}
        s = j.get("salaryRange") or {}
        pay = (pay_label(s["min"], s["max"])
               if s.get("currency") == "USD" and s.get("min") and s.get("max") else None)
        out.append(record(f"lever:{board}", company, scope, j["text"], j["hostedUrl"],
                          j.get("createdAt", 0) / 1000,
                          c.get("allLocations") or [c.get("location")],
                          pay=pay or pay_from_text((j.get("descriptionPlain") or "") + " "
                                                   + (j.get("additionalPlain") or "")),
                          text="\n".join([j.get("descriptionPlain") or "", j.get("additionalPlain") or ""]
                                         + [visa.plain(x.get("content")) for x in j.get("lists") or []]),
                          intern_flag="intern" in (c.get("commitment") or "").lower()))
    return out


def ashby(company, board, scope):
    d = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true")
    out = []
    for j in d["jobs"]:
        if not j.get("isListed", True):
            continue
        a = (j.get("address") or {}).get("postalAddress") or {}
        loc = j.get("location")
        if a.get("addressLocality") and a["addressLocality"] == loc and a.get("addressRegion"):
            loc = f"{loc}, {a['addressRegion']}"
        comp = j.get("compensation") or {}
        out.append(record(
            f"ashby:{board}", company, scope, j["title"], j["jobUrl"],
            iso_to_ts(j.get("publishedAt")),
            [loc] + [s.get("location") for s in j.get("secondaryLocations") or []],
            pay=pay_from_text(comp.get("scrapeableCompensationSalarySummary") or "")
            or pay_from_text(j.get("descriptionPlain")),
            text=j.get("descriptionPlain") or visa.plain(j.get("descriptionHtml")),
            intern_flag=j.get("employmentType") == "Intern"))
    return out


def simplify(feed, url, robotics_names):
    out = []
    for j in get_json(url):
        if not j.get("active") or not j.get("is_visible", True):
            continue
        out.append(record(f"simplify:{feed}", j["company_name"],
                          "robotics" if clean(j["company_name"]) in robotics_names else "title",
                          j["title"], j["url"], j["date_posted"], j.get("locations") or [],
                          feed=feed, phd_only=j.get("degrees") == ["PhD"]))
    return out


FETCH = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}


def collect(companies):
    """Return (raw_jobs, failed_source_names)."""
    tasks = []
    names = set(companies["robotics_companies"]) | set(companies["boards"]["robotics"])
    for scope, boards in companies["boards"].items():
        for company, ref in boards.items():
            ats, board = ref.split(":", 1)
            tasks.append((ref, lambda f=FETCH[ats], a=(company, board, scope): f(*a)))
    for feed, url in companies["simplify_feeds"].items():
        tasks.append((f"simplify:{feed}", lambda f=feed, u=url: simplify(f, u, names)))

    jobs, failed = [], []

    def run(task):
        try:
            return task[0], task[1](), None
        except Exception as e:  # one broken board must not stop the day
            return task[0], [], f"{type(e).__name__}: {str(e)[:160]}"

    with ThreadPoolExecutor(8) as pool:
        for name, found, err in pool.map(run, tasks):
            if err:
                failed.append(name)
                print(f"  source failed: {name}: {err}", file=sys.stderr)
            jobs += found
    if len(failed) == len(tasks):
        raise SystemExit("Every source failed. Not touching today's data.")
    return jobs, failed


def now_ts():
    return int(datetime.now(timezone.utc).timestamp())
