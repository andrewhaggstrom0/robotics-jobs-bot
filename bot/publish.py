"""Publish through Instagram's official API (Unified Login, graph.facebook.com).

Meta downloads the media itself, so every file must already be live at a public URL.
The token travels in a header, never in a URL, so it cannot end up in a log.
"""
import os
import time

import requests


class Instagram:
    def __init__(self, token, api, sleep=time.sleep):
        self.api, self.sleep = api, sleep
        self.http = requests.Session()
        self.http.headers["Authorization"] = f"Bearer {token}"

    def call(self, method, path, **params):
        r = self.http.request(method, f"{self.api}/{path}", timeout=90,
                              **({"params": params} if method == "GET" else {"data": params}))
        try:
            body = r.json()
        except ValueError:
            body = {}
        if not r.ok or "error" in body:
            e = body.get("error", {})
            raise RuntimeError(f"Instagram said {r.status_code} on {method} {path.split('/')[-1]}: "
                               f"{e.get('error_user_msg') or e.get('message') or 'no details'}")
        return body

    def account(self, handle):
        """The Instagram account this token may post to. With Unified Login, /me is a system user."""
        found = self.call("GET", "me/assigned_instagram_accounts", fields="id,username").get("data", [])
        if not found:
            raise RuntimeError("The token works but has no Instagram account attached. Generate it "
                               "again and choose your account when Meta asks.")
        if len(found) == 1:
            return found[0]
        want = handle.lstrip("@").lower()
        match = [a for a in found if a.get("username", "").lower() == want]
        if not match:
            names = ", ".join(a.get("username", "?") for a in found)
            raise RuntimeError(f"The token covers several accounts ({names}). Set handle in config.yml "
                               "to the one to post from.")
        return match[0]

    def status(self, container):
        d = self.call("GET", container, fields="status_code,status")
        return d.get("status_code"), d.get("status")

    def wait(self, container, tries=40):
        for _ in range(tries):
            code, detail = self.status(container)
            if code in ("FINISHED", "PUBLISHED"):
                return
            if code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram could not process the media: {detail}")
            self.sleep(15)
        raise RuntimeError("Instagram took more than 10 minutes to process the media.")

    def publish(self, user, container):
        """Publish once. If the reply is lost, ask Instagram before trying again."""
        self.wait(container)
        for attempt in range(3):
            try:
                return self.call("POST", f"{user}/media_publish", creation_id=container)["id"]
            except (requests.RequestException, RuntimeError) as err:
                self.sleep(20)
                if self.status(container)[0] == "PUBLISHED":
                    return f"container:{container}"
                if attempt == 2:
                    raise err

    def reel(self, user, video, cover, caption):
        c = self.call("POST", f"{user}/media", media_type="REELS", video_url=video,
                      cover_url=cover, caption=caption, share_to_feed="true")["id"]
        return self.publish(user, c)

    def carousel(self, user, images, caption):
        kids = [self.call("POST", f"{user}/media", image_url=u, alt_text=alt,
                          is_carousel_item="true")["id"] for u, alt in images]
        for k in kids:
            self.wait(k)
        c = self.call("POST", f"{user}/media", media_type="CAROUSEL",
                      children=",".join(kids), caption=caption)["id"]
        return self.publish(user, c)


def wait_until_live(urls, sleep=time.sleep):
    """GitHub Pages can take a minute to serve a new deployment."""
    for url in urls:
        for attempt in range(30):
            r = requests.get(url, stream=True, timeout=30)
            r.close()
            if r.status_code == 200:
                break
            sleep(10)
        else:
            raise SystemExit(f"Not reachable after 5 minutes: {url}")


def run(manifest, base, cfg, posted, save, now, dry_run=False, client=None):
    """Publish what is still missing for this date. `save` runs after every success."""
    m, base = manifest, base.rstrip("/")
    done = posted["posts"].setdefault(m["date"], {})
    root = f"{base}/{m['dir']}"
    want_reel = m["reel"] and cfg["post_reel"] and "reel" not in done
    want_car = m["slides"] and cfg["post_carousel"] and "carousel" not in done
    if not (want_reel or want_car):
        print(f"Nothing left to post for {m['date']}.")
        return
    slides = [(f"{root}/{s['file']}", s["alt"]) for s in m["slides"]]
    wait_until_live(([f"{root}/reel.mp4", f"{root}/cover.jpg"] if want_reel else [])
                    + ([u for u, _ in slides] if want_car else []))
    if dry_run:
        print("Dry run: media is live, nothing was sent to Instagram.")
        return
    ig = client or Instagram(os.environ["IG_ACCESS_TOKEN"].strip(), cfg["graph_api"])
    who = ig.account(cfg["handle"])
    user = who["id"]
    print(f"Posting as @{who.get('username')}")

    def record(kind, media_id, keys):
        done[kind] = media_id
        posted["jobs"].update({k: m["date"] for k in keys})
        cutoff = now - 120 * 86400  # old enough that max_age_days already excludes them
        old = time.strftime("%Y-%m-%d", time.gmtime(cutoff))
        posted["jobs"] = {k: d for k, d in posted["jobs"].items() if d >= old}
        save(posted)
        print(f"Posted {kind}: {media_id}")

    if want_reel:
        record("reel", ig.reel(user, f"{root}/reel.mp4", f"{root}/cover.jpg", m["reel_caption"]),
               m["reel_keys"])
    if want_car:
        record("carousel", ig.carousel(user, slides, m["carousel_caption"]), m["all_keys"])

