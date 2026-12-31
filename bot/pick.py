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
            if not g["visa_read"]:
                g["visa"], g["visa_read"] = j["visa"], j["visa_read"]
        by_key[j["key"]] = gid
        if j["key"] not in g["keys"]:
            g["keys"].append(j["key"])
    return list(groups.values())


def carry_over(current, previous, failed):
    """If a source was down today, keep yesterday's roles from it instead of closing them."""
    have = {k for j in current for k in [j["id"], *j["keys"]]}
    return current + [j for j in previous.values() if j["source"] in failed
                      and not have & {j["id"], *j["keys"]}]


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
    # The carousel and the page open with the Reel's roles, in the Reel's order.
    shown = {j["id"] for j in out}
    return out, out + [j for j in carousel if j["id"] not in shown]


def number(jobs, chosen, book):
    """Give each chosen role a permanent number and attach known numbers to all roles.

    `book` maps every id of a role to its number, so a number survives a changed title or
    link. Numbers are never reused, even after a role closes.
    """
    known = lambda j: next((book["numbers"][k] for k in [j["id"], *j["keys"]]
                            if k in book["numbers"]), None)
    for j in chosen:
        n = known(j)
        if n is None:
            n = book["next"]
            book["next"] += 1
        for k in [j["id"], *j["keys"]]:
            book["numbers"].setdefault(k, n)
    for j in [*jobs, *chosen]:
        j["n"] = known(j)


def update_blocked(book, block="", unblock=""):
    """Add or remove role numbers typed by a person, such as "29 19" or "#29, #19"."""
    blocked = set(book.get("blocked", []))
    given = set(book["numbers"].values())
    for text, change in ((block, blocked.add), (unblock, blocked.discard)):
        for n in map(int, re.findall(r"\d+", text or "")):
            if n not in given:
                raise SystemExit(f"There is no role #{n}. Check the number on its card.")
            change(n)
    book["blocked"] = sorted(blocked)


def drop_blocked(jobs, book):
    blocked = set(book["blocked"])
    return [j for j in jobs
            if not blocked & {book["numbers"].get(k) for k in [j["id"], *j["keys"]]}]


def rgb(hex_color):
    return tuple(int(hex_color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))


def paint(chosen, colors, book):
    """Give each chosen role its company's color: listed, already assigned, or newly assigned.

    New assignments avoid the colors already in today's post, then the most used ones.
    """
    listed = {norm(c): h for c, h in colors["companies"].items()}
    saved = book.setdefault("colors", {})
    names = list(dict.fromkeys(norm(j["company"]) for j in chosen))
    today = [listed.get(n) or saved.get(n) for n in names]
    today = [h for h in today if h]
    gap = lambda h: min((sum((a - b) ** 2 for a, b in zip(rgb(h), rgb(t))) ** 0.5 for t in today),
                        default=999)
    for n in names:
        if n not in listed and n not in saved:
            used = list(saved.values())
            saved[n] = min(colors["palette"], key=lambda h: (gap(h) < 70, used.count(h), -gap(h)))
            today.append(saved[n])
    for j in chosen:
        n = norm(j["company"])
        j["color"] = listed.get(n) or saved[n]
