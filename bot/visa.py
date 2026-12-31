"""What a posting says about visas and citizenship. Silence is reported as silence.

Only clear statements count. Anything else is "not stated", because a wrong label costs an
international student an application, or an opportunity.
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor

import requests

LABEL = {
    "citizen": "US citizens only",
    "us_person": "US citizen or green card only",
    "clearance": "Needs a security clearance",
    "no_cpt": "No CPT, OPT or sponsorship",
    "export": "Export rules apply, ask first",
    "no": "No visa sponsorship",
    "cpt": "CPT or OPT accepted",
    "sponsors": "Visa sponsorship offered",
    "auth": "US work authorization needed",
}
UNKNOWN = "Not stated, ask first"
UNREAD = "Not known, check posting"  # the bot could not open the text
OPEN = ("cpt", "sponsors")
CLOSED = ("citizen", "us_person", "clearance", "no_cpt", "no")


def rx(p, flags=re.I):
    return re.compile(p, flags)


US = r"(?:u\.?\s?s\.?a?\.?|united states|american)"
CITIZEN = rx(rf"\b{US}\s+citizen(?:s|ship)?\b")
PERSON = rx(rf"\b{US}\s+persons?\b")
ALSO_RESIDENT = rx(r"permanent resident|green card|lawful(?:ly)? (?:admitted|permanent)|refugee|asyl")
NEEDED = rx(r"\bmust\b|\brequir\w*|\bonly\b|\bneed(?:s|ed)? to be\b|limited to|restricted to")
CAN_LICENSE = rx(r"eligible to (?:obtain|receive)|(?:obtain|able to get)[^.]{0,40}(?:authoriz|licen[sc]e)|"
                 r"export (?:licen[sc]e|authoriz)|\bmay (?:be |also )?requir|if (?:you are )?not a u")
EEO = rx(r"without regard|regardless of|discriminat|equal (?:employment )?opportunity|protected (?:class|status)")
SOFT = rx(r"prefer|nice to have|\bplus\b|bonus|desired|not required|no .{0,20}requir|some (?:positions|roles|jobs)")
CLEARANCE = rx(r"(?:security|secret|ts/sci|dod|government) clearance")
ABOUT_VISA = rx(r"\bvisas?\b|immigration|work authori[sz]ation|authori[sz]ed to work|\bh-?1b\b|\bf-?1\b|"
                r"employment|candidates?|applicants?|\bopt\b|\bcpt\b|work permit")
VISA_WORD = rx(r"\bvisas?\b|immigration|\bh-?1b\b|work permit")
NOT_SPONSOR = rx(r"(?:\bnot\b|n[\u2019']t\b|\bunable\b|\bcannot\b|\bno\b|\bneither\b)[^.]{0,70}\bsponsor|"
                 r"\bsponsorship\b[^.]{0,40}\b(?:not|unavailable)\b|"
                 r"without[^.]{0,60}\bsponsor|"
                 r"not[^.]{0,20}requir\w*[^.]{0,30}sponsor")
DOES_SPONSOR = rx(r"\b(?:we|will|do|does|can|able to|happy to|happily|company)\b[^.]{0,30}\bsponsor\b|"
                  r"\bsponsorship\b[^.]{0,30}\b(?:available|offered|provided|possible|supported)\b|"
                  r"\b(?:offers?|provides?)\b[^.]{0,20}\bsponsorship\b")
HAS_AUTH = rx(r"(?:\bmust\b|\brequires?\b|\bneed)[^.]{0,60}(?:work authori[sz]ation|authori[sz]ed to work|"
              r"authori[sz]ation to work|eligible to work)[^.]*")
LICENSE = rx(r"(?:conditional|conditioned|contingent)[^.]{0,200}export licen[sc]e")
VIA_STUDENT = rx(r"authori[sz]ation is (?:through|via|under|based on) (?:your )?(?:CPT|OPT)")
STUDENT = rx(r"\b(?:CPT|OPT)\b", 0)
STUDENT_YES = rx(r"\b(?:accept\w*|welcome\w*|eligible|consider\w*|support\w*|encourage\w*|open to)\b")
NEGATIVE = rx(r"\bnot\b|n[\u2019']t\b|\bunable\b|\bcannot\b|\bno\b|\bnor\b|ineligible")


def sentences(text):
    text = re.sub(r"\bU\.\s?S\.(?:\s?A\.)?", "US", text or "")
    return [s for s in re.split(r"(?<=[.!?;])\s+|\n+|\u2022", text) if s.strip()]


def read(text):
    """Return a key of LABEL, or None when the posting does not say."""
    found = set()
    for s in sentences(text):
        if EEO.search(s):
            continue
        if (CITIZEN.search(s) or PERSON.search(s)) and NEEDED.search(s) and not SOFT.search(s):
            if CAN_LICENSE.search(s):
                found.add("export")
            elif PERSON.search(s) or ALSO_RESIDENT.search(s):
                found.add("us_person")
            else:
                found.add("citizen")
        if CLEARANCE.search(s) and not SOFT.search(s) and re.search(
                r"\bmust\b|\brequire|\bability to (?:obtain|get)|\beligib|\bactive\b|\bobtain", s, re.I):
            found.add("clearance")
        if LICENSE.search(s):
            found.add("export")
        if HAS_AUTH.search(s) and re.search(rf"\b{US}\b", s, re.I) and "verif" not in s.lower():
            found.add("auth")
        if VIA_STUDENT.search(s):
            found.add("cpt")
        elif STUDENT.search(s):
            if NEGATIVE.search(s) and not re.search(r"\b(?:but|however|although)\b", s, re.I):
                found.add("no_cpt")
            elif STUDENT_YES.search(s):
                found.add("cpt")
        if "sponsor" in s.lower() and ABOUT_VISA.search(s) and not (
                CLEARANCE.search(s) and not VISA_WORD.search(s)):
            if NOT_SPONSOR.search(s):
                found.add("no")
            elif DOES_SPONSOR.search(s) and VISA_WORD.search(s):
                found.add("sponsors")
    # "US person, or able to get an export licence" can be split over two sentences.
    if "us_person" in found and "export" in found:
        found.discard("us_person")
    if "sponsors" in found and found & {"no", "no_cpt"}:
        return None  # the posting contradicts itself
    if "cpt" in found and "no_cpt" in found:
        return None
    if "cpt" in found and not found & {"citizen", "us_person", "clearance"}:
        return "cpt"
    return next((k for k in LABEL if k in found), None)


def label(job):
    return LABEL.get(job.get("visa"), UNKNOWN if job.get("visa_read") else UNREAD)


# --- roles that came from a list, so their text has to be fetched ---------------

UA = {"User-Agent": "Mozilla/5.0 (compatible; robotics-jobs-bot; daily job digest)"}


def plain(markup):
    import html
    markup = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup or "")
    markup = re.sub(r"(?i)<(?:br|/p|/li|/div|/h\d)[^>]*>", "\n", markup)
    return html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(markup)))


def api_url(url):
    """The JSON address behind a posting, where the page itself is drawn by a script."""
    m = re.match(r"https://([\w-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?]+)/(job/[^?#]+)", url)
    if m:
        t, wd, site, path = m.groups()
        path = re.sub(r"/apply.*$", "", path)
        return f"https://{t}.{wd}.myworkdayjobs.com/wday/cxs/{t}/{site}/{path}"
    m = re.match(r"https://(?:job-)?boards\.greenhouse\.io/([\w-]+)/jobs/(\d+)", url)
    if m:
        return f"https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}"
    return None


def posting_text(url):
    api = api_url(url)
    r = requests.get(api or url, headers=UA, timeout=20)
    r.raise_for_status()
    if api:
        d = r.json()
        return plain(d.get("content") or (d.get("jobPostingInfo") or {}).get("jobDescription"))
    page = r.text[:2_000_000]
    parts = [plain(page)]
    for block in re.findall(r"(?is)<script[^>]+ld\+json[^>]*>(.*?)</script>", page):
        try:
            d = json.loads(block)
        except ValueError:
            continue
        for item in d if isinstance(d, list) else [d]:
            if isinstance(item, dict) and item.get("description"):
                parts.append(plain(str(item["description"])))
    return "\n".join(parts)


def fill(jobs, previous, now, days=30, limit=80):
    """Look up recent roles that have not been read yet. Past answers are reused."""
    for j in jobs:
        old = previous.get(j["id"], {})
        if not j.get("visa_read") and old.get("visa_read"):
            j["visa"], j["visa_read"] = old.get("visa"), True
    todo = [j for j in sorted(jobs, key=lambda j: -j["posted"])
            if not j.get("visa_read") and now - j["posted"] <= days * 86400
            and j["url"].startswith("https://")][:limit]

    def look(j):
        try:
            text = posting_text(j["url"])
        except Exception:  # blocked or gone: stays "not stated", tried again tomorrow
            return
        if len(text) > 600:
            j["visa"], j["visa_read"] = read(text), True

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(look, todo))
    return len(todo), sum(bool(j.get("visa_read")) for j in todo)
