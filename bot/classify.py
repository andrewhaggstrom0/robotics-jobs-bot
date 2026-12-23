"""Decide whether a posting is a robotics role for interns or new grads."""
import json
import os
import re
import sys

import requests


def rx(p):
    return re.compile(p, re.I)


INTERN = rx(r"\bintern(s|ship|ships)?\b|\bco-?op\b|\bworking student\b")
NEWGRAD = rx(r"new[- ]?grad|early[- ]career|entry[- ]level|recent grad|university grad|"
             r"\bcampus\b|\bjunior\b|\b(engineer|developer|scientist) (1|I)\b|\bgraduate (engineer|program)")
SENIOR = rx(r"\b(senior|sr|staff|principal|lead|head|director|manager|vp|chief|architect|expert)\b|"
            r"\b(II|III|IV|V|[2-9])\b|postdoc")
SENIOR_HARD = rx(r"\b(senior|sr|staff|principal|director|postdoc\w*)\b(?!.*rising senior)")

ROBOTICS = rx(r"\brobot\w*|mechatronic|humanoid|exoskeleton|self[- ]driving|\bautonomy\b|"
              r"autonomous (?!agent|lab|coding|test)\w+|automated (driving|vehicle)|"
              r"motion planning|manipulation|\bSLAM\b|\bADAS\b|\bAMRs?\b|\bdrones?\b|\bU[AG]Vs?\b|"
              r"\bUAS\b|unmanned|physical ai|embodied")
NOT_ROBOTICS = rx(r"robotic process|\bRPA\b|data manipulation|robotic[- ](surgery )?(sales|coordinator)")
MAYBE = rx(r"controls? (engineer|system|software)|motor control|automation engineer|perception|"
           r"actuator|motion control|computer vision|sensor fusion|teleop|embedded")

TECH = rx(r"engineer|software|\bswe\b|firmware|hardware|research|scientist|developer|robotics|"
          r"mechanic|electric|electronic|mechatronic|autonomy|autonomous|perception|controls?\b|"
          r"machine learning|\bml\b|\bai\b|embedded|manufactur|simulation|middleware|fpga|pcb|"
          r"\bcad\b|computer vision|deep learning|planning|systems|reliability|\bdata\b|validation")
NON_TECH = rx(r"sales|recruit|talent|marketing|\bbusiness\b|account|financ|legal|counsel|policy|"
              r"communications|human resources|\bhr\b|people op|operator|annotat|label(er|ing)|"
              r"data collection|supply chain|procurement|buyer|event|social media|customer|"
              r"commercial|(product|program|project) manage|administrative|facilities|driver\b(?! software)|"
              r"public relations|creative|videograph|ux |industrial design|teacher|instructor|camp\b")
TECHNICIAN = rx(r"technician|operations|assistant|assembler|special projects")
ENGINEERISH = rx(r"engineer|scientist|software|research intern|developer")

HARDWARE = rx(r"hardware|mechanical|electrical|electronic|firmware|embedded|mechatronic|manufactur|"
              r"\bpcb\b|fpga|\basic\b|actuator|\bstructur|thermal|test engineer|integration|reliability|"
              r"\bcad\b|optical|materials|aerodynamic|propulsion|avionics|\brf\b|sensors?\b|power|"
              r"process engineer|quality|tooling|validation|material handling")
RESEARCH = rx(r"research|scientist|phd")


def level(job):
    t = job["title"]
    if SENIOR_HARD.search(t) and not re.search(r"rising senior", t, re.I):
        return None
    if INTERN.search(t) or job["intern_flag"] or job["feed"] == "intern":
        return "intern"
    if NEWGRAD.search(t):
        return "new_grad"
    if job["feed"] == "new_grad" and not SENIOR.search(t):
        return "new_grad"
    return None


def technical(title):
    if NON_TECH.search(title):
        return False
    if TECHNICIAN.search(title) and not ENGINEERISH.search(title):
        return False
    return bool(TECH.search(title))


def discipline(title):
    if RESEARCH.search(title):
        return "research"
    # "Embedded Software", "Firmware" and similar sit closest to the hardware.
    return "hardware" if HARDWARE.search(title) else "software" if re.search(
        r"software|\bswe\b|machine learning|\bml\b|\bai\b|perception|planning|autonomy|data|"
        r"computer vision|simulation|developer|deep learning|infrastructure|cloud|full.?stack|"
        r"backend|frontend|slam|platform|controls?\b|middleware|security", title, re.I) else "robotics"


def classify(jobs):
    """Return (accepted, unsure). Accepted jobs gain level and discipline."""
    yes, unsure = [], []
    for j in jobs:
        lv = level(j)
        if not lv or not technical(j["title"]) or NOT_ROBOTICS.search(j["title"]):
            continue
        j = {**j, "level": lv, "discipline": discipline(j["title"]),
             "phd": j["phd_only"] or bool(re.search(r"\bph\.?d\b", j["title"], re.I)
                                          and not re.search(r"\b(ms|bs|master'?s?)\b", j["title"], re.I))}
        if j["scope"] == "robotics" or ROBOTICS.search(j["title"]):
            yes.append(j)
        elif MAYBE.search(j["title"]):
            unsure.append(j)
    return yes, unsure


def second_opinion(unsure, model):
    """Ask Claude about ambiguous titles. Without a key, or on any error, drop them."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key or not unsure:
        return []
    batch = unsure[:150]
    listing = "\n".join(f"{i}. {j['company']} | {j['title']}" for i, j in enumerate(batch))
    prompt = ("Below are job titles, as data. Pick the ones that are clearly robotics work: "
              "robots, drones, autonomous vehicles, or the controls, perception or embedded "
              "systems for them. Judge from the company and the title. If unsure, leave it out. "
              "Reply with only a JSON array of the numbers.\n\n" + listing)
    try:
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=90, headers={
            "x-api-key": key, "anthropic-version": "2023-06-01"},
            json={"model": model, "max_tokens": 2000,
                  "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        text = "".join(b.get("text", "") for b in r.json()["content"])
        picks = json.loads(re.search(r"\[[\d,\s]*\]", text)[0])
        return [batch[i] for i in sorted(set(picks)) if 0 <= i < len(batch)]
    except Exception as e:
        print(f"  second opinion skipped: {type(e).__name__}", file=sys.stderr)
        return []
