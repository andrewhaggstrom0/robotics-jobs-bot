"""The words that open the Reel and its caption. Every claim comes from the roles shown."""
import re

from .pick import norm


def kind(jobs):
    levels = {j["level"] for j in jobs}
    return ("internships" if levels == {"intern"} else
            "new grad jobs" if levels == {"new_grad"} else "internships and new grad jobs")


def names(jobs, known, n=3):
    """Up to n companies, best known first."""
    known = {norm(k) for k in known}
    order = list(dict.fromkeys(j["company"] for j in jobs))
    return sorted(order, key=lambda c: norm(c) not in known)[:n]


def join(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def opening(jobs, known, day):
    """Pick a line that is true today. `day` rotates them, so they do not repeat daily."""
    known_set = {norm(k) for k in known}
    famous = [c for c in names(jobs, known) if norm(c) in known_set]
    hourly = [float(re.findall(r"\$([\d.]+)", j["pay"])[-1]) for j in jobs
              if j["level"] == "intern" and (j["pay"] or "").endswith("/hr")]
    word = kind(jobs) if len(kind(jobs)) < 14 else "jobs"
    options = []
    if len(famous) >= 2:
        options.append(f"{join(famous)} are hiring for robotics")
    if hourly and max(hourly) >= 35:
        options.append(f"Robotics internships paying up to ${max(hourly):g}/hr")
    options.append(f"{len(jobs)} robotics {word} to apply to before everyone else")
    return options[day % len(options)]


def caption_title(jobs, known, month):
    """First line of the caption: plain words people type into search."""
    k = kind(jobs)
    return f"Robotics {k} hiring now ({month}): {', '.join(names(jobs, known))}"
