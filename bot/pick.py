"""Merge duplicates, remember what was posted, choose today's roles."""
import re


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def merge(jobs):
    """One entry per company + title. Extra postings only add their locations and ids."""
    by_key, groups = {}, {}
    # Company boards first, so their link, date and pay win over the aggregator's copy.
    for j in sorted(jobs, key=lambda j: j["source"].startswith("simplify")):
        gid = by_key.get(j["key"]) or f"{norm(j['company'])}|{norm(j['title'])}"
        g = groups.get(gid)
        if g is None:
            g = groups[gid] = {**j, "id": gid, "keys": []}
        else:
            g["locations"] = list(dict.fromkeys(g["locations"] + j["locations"]))
            g["pay"] = g["pay"] or j["pay"]
            g["phd"] = g["phd"] or j["phd"]
        by_key[j["key"]] = gid
        if j["key"] not in g["keys"]:
            g["keys"].append(j["key"])
    return list(groups.values())


def carry_over(current, previous, failed):
    """If a source was down today, keep yesterday's roles from it instead of closing them."""
    have = {j["id"] for j in current}
    return current + [j for i, j in previous.items() if i not in have and j["source"] in failed]


def was_posted(job, posted):
    return job["id"] in posted or any(k in posted for k in job["keys"])


def score(job, now):
    age = max(0, (now - job["posted"]) / 86400)
    return (-age
            + (1.5 if job["pay"] else 0)
            + (1.0 if job["scope"] == "robotics" else 0)
            + (1.0 if re.search(r"robot|autonom", job["title"], re.I) else 0)
            - (2.0 if job["phd"] else 0))


def choose(jobs, posted, cfg, now):
    fresh = [j for j in jobs
             if now - j["posted"] <= cfg["max_age_days"] * 86400
             and not was_posted(j, posted)
             and (cfg["include_phd_only"] or not j["phd"])]
    fresh.sort(key=lambda j: (-score(j, now), j["id"]))
    carousel = fresh[:cfg["carousel_roles"]]
    reel, per = [], {}
    for j in carousel:
        c = norm(j["company"])
        if per.get(c, 0) < cfg["max_per_company_in_reel"] and len(reel) < cfg["reel_roles"]:
            per[c] = per.get(c, 0) + 1
            reel.append(j)
    # Do not show the same company twice in a row when it can be avoided.
    out = []
    while reel:
        i = next((i for i, j in enumerate(reel) if not out or j["company"] != out[-1]["company"]), 0)
        out.append(reel.pop(i))
    return out, carousel
