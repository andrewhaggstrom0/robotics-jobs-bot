"""python -m bot build | publish --base-url URL | whoami | check-boards"""
import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import yaml

from . import classify, hooks, page, pick, publish, render, sources, visa

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
CFG = yaml.safe_load((ROOT / "config.yml").read_text(encoding="utf-8"))
COLORS = yaml.safe_load((ROOT / "colors.yml").read_text(encoding="utf-8"))
COMPANIES = yaml.safe_load((ROOT / "companies.yml").read_text(encoding="utf-8"))


def load(name):
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


def save(name, data):
    path = ROOT / "data" / name
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def caption(jobs, now, recent):
    head = (f"{hooks.caption_title(jobs, COLORS['companies'], now['month'])}\n\n"
            "Send this to a friend applying for robotics jobs.\n\n"
            "To apply, tap the link in our bio and search the role's number.\n")
    tail = (f"\n{recent} open roles from the last 30 days are on the full list.\n"
            "Visa notes come from each posting. If a role has none, we did not find any, so ask the "
            "recruiter. Confirm details before you apply.\n\n" + " ".join(CFG["hashtags"]))
    lines = []
    for i, j in enumerate(jobs):
        # Brackets, not "#214": Instagram would treat that as a hashtag, and it caps those.
        line = f"\n[{j['n']}] {j['company']}: {j['title']} ({render.places(j, 1)})"
        if j.get("visa"):
            line += f" - {visa.label(j)}"
        more = f"\n...and {len(jobs) - i} more"
        if len(head) + len("".join(lines)) + len(line) + len(more) + len(tail) > 2100:
            lines.append(more)
            break
        lines.append(line)
    return head + "".join(lines) + "\n" + tail


def github(name, text):
    if os.environ.get(name):
        with open(os.environ[name], "a", encoding="utf-8") as f:
            f.write(text + "\n")


def build(_):
    book = load("numbers.json")
    # Checked first, so a mistyped number stops the run before any work is done.
    pick.update_blocked(book, os.environ.get("BLOCK"), os.environ.get("UNBLOCK"))
    ts = sources.now_ts()
    tz = ZoneInfo(CFG["timezone"])
    t = datetime.fromtimestamp(ts, tz)
    raw, failed = sources.collect(COMPANIES)
    yes, unsure = classify.classify(raw)
    yes += classify.second_opinion(unsure, CFG["llm_model"])
    before = load("jobs.json")
    jobs = pick.carry_over(pick.merge(yes), before, set(failed))
    jobs = pick.drop_blocked(jobs, book)
    tried, read = visa.fill(jobs, before, ts)
    print(f"Visa details: read {read} of {tried} extra postings; "
          f"{sum(bool(j.get('visa')) for j in jobs)} of {len(jobs)} roles state something")
    reel, carousel = pick.choose(jobs, load("posted.json")["jobs"], CFG, ts)
    if not CFG["post_carousel"]:
        carousel = reel  # only roles that are shown get a number; the rest wait their turn
    # A second run on a day that already posted refreshes the site but asks for no approval.
    done = load("posted.json")["posts"].get(f"{t:%Y-%m-%d}", {})
    posted_today = all(k in done for k in ("reel", "carousel") if CFG[f"post_{k}"])
    ready = len(carousel) >= CFG["min_new_roles"] and not posted_today
    pick.number(jobs, carousel if ready else [], book)
    if ready:
        pick.paint(carousel, COLORS, book)
    now = {"ts": ts, "tz": tz, "label": f"{t:%a, %b} {t.day}", "all_new": carousel, "month": f"{t:%B %Y}"}
    if ready:
        now["hook"] = hooks.opening(reel, COLORS["companies"], t.toordinal())
    recent = sum(ts - j["posted"] <= 30 * 86400 for j in jobs)
    print(f"{len(raw)} postings read, {len(jobs)} robotics roles open ({recent} from the last 30 days), {len(carousel)} new to post, "
          f"{len(failed)} sources failed")

    shutil.rmtree(SITE, ignore_errors=True)
    folder = f"media/{t:%Y-%m-%d-%H%M}"
    out = SITE / folder
    out.mkdir(parents=True)
    m = {"date": f"{t:%Y-%m-%d}", "dir": folder, "reel": False, "slides": [],
         "reel_caption": "", "carousel_caption": "", "reel_keys": [], "all_keys": []}
    if ready:
        if CFG["post_reel"]:
            render.reel(reel, recent, CFG, now, out)
            m["reel"] = True
        if CFG["post_carousel"]:
            names = render.slides(carousel, recent, CFG, now, out)
            per = render.PER_SLIDE
            for i, n in enumerate(names):
                part = carousel[(i - 1) * per:i * per] if 0 < i < len(names) - 1 else []
                alt = ("; ".join(f"#{j['n']} {j['company']}, {j['title']}, {render.places(j)}" for j in part)
                       or (f"{len(carousel)} new robotics roles, {now['label']}" if i == 0
                           else "Apply links are in the bio"))
                m["slides"].append({"file": n, "alt": alt[:900]})
        keys = lambda js: sorted({k for j in js for k in [j["id"], *j["keys"]]})
        m.update(reel_caption=caption(reel, now, recent), reel_keys=keys(reel), all_keys=keys(carousel),
                 carousel_caption=caption(carousel, now, recent) if CFG["post_carousel"] else "")
        page.write_preview(m, SITE)
        book["latest"] = {"label": now["label"], "numbers": [j["n"] for j in carousel]}
    page.write_index(jobs, CFG, now, SITE, book["latest"])  # keeps the last post on quiet days
    (SITE / "manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    save("numbers.json", book)
    save("jobs.json", {j["id"]: j for j in jobs})

    github("GITHUB_OUTPUT", f"ready={'true' if ready else 'false'}\ndir={folder}")
    github("GITHUB_STEP_SUMMARY", f"## {now['label']}: {len(carousel)} new roles\n\n"
           + ("" if ready else "Today's post is already out.\n\n" if posted_today else
              f"Fewer than {CFG['min_new_roles']}, so nothing is posted today.\n\n")
           + "| No. | Company | Role | Where | Level | Visa |\n|---|---|---|---|---|---|\n"
           + "\n".join("| " + " | ".join(x.replace("|", "/") for x in (
               str(j["n"] or ""), j["company"], f"[{j['title'].replace('[', '(').replace(']', ')')}]({j['url']})",
               render.places(j), j["level"], visa.label(j))) + " |" for j in carousel)
           + (f"\n\nSources that failed: {', '.join(sorted(failed))}" if failed else ""))


def do_publish(a):
    base = a.base_url.rstrip("/")
    for _ in range(30):
        r = requests.get(f"{base}/manifest.json", params={"t": int(time.time())}, timeout=30)
        if r.ok and (not a.dir or r.json()["dir"] == a.dir):
            break
        time.sleep(10)
    else:
        raise SystemExit("The live site does not hold this run's media. A newer run replaced it, so "
                         "approve that one instead.")
    publish.run(r.json(), base, CFG, load("posted.json"), lambda d: save("posted.json", d),
                sources.now_ts(), a.dry_run)


def whoami(_):
    ig = publish.Instagram(os.environ["IG_ACCESS_TOKEN"].strip(), CFG["graph_api"])
    who = ig.account(CFG["handle"])
    limit = ig.call("GET", f"{who['id']}/content_publishing_limit", fields="quota_usage")
    print(f"Token works. Posts will go to @{who.get('username')}. "
          f"Used today: {(limit.get('data') or [{}])[0].get('quota_usage', 0)}")


def check_boards(_):
    bad = 0
    for scope, boards in COMPANIES["boards"].items():
        for company, ref in boards.items():
            ats, board = ref.split(":", 1)
            try:
                found = sources.FETCH[ats](company, board, scope)
                yes = pick.merge(classify.classify(found)[0])
                print(f"ok    {ref:45} {len(found):4} open, {len(yes):3} match")
            except Exception as e:
                bad += 1
                print(f"FAIL  {ref:45} {str(e)[:90]}")
    sys.exit(1 if bad else 0)


p = argparse.ArgumentParser(prog="python -m bot")
s = p.add_subparsers(required=True)
s.add_parser("build").set_defaults(f=build)
q = s.add_parser("publish")
q.add_argument("--base-url", required=True)
q.add_argument("--dir", default="")
q.add_argument("--dry-run", action="store_true")
q.set_defaults(f=do_publish)
s.add_parser("whoami").set_defaults(f=whoami)
s.add_parser("check-boards").set_defaults(f=check_boards)
if __name__ == "__main__":
    args = p.parse_args()
    args.f(args)
