import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot import classify, page, pick, publish, sources  # noqa: E402


def job(title, company="Acme", scope="title", feed=None, url=None, posted=1000, **kw):
    return sources.record("simplify:x" if feed else "ashby:x", company, scope, title,
                          url or f"https://x.com/{company}/{title}".replace(" ", "-"),
                          posted, ["Austin, TX"], feed=feed, **kw)


class Classify(unittest.TestCase):
    def verdict(self, *a, **k):
        yes, _ = classify.classify([job(*a, **k)])
        return (yes[0]["level"], yes[0]["discipline"]) if yes else None

    def test_accepts(self):
        for title, scope, want in [
            ("Robotics Engineer Intern", "title", ("intern", "robotics")),
            ("Mechanical Engineer Intern", "robotics", ("intern", "hardware")),
            ("Engineer 2 New Grad - Software - Autonomy", "title", ("new_grad", "software")),
            ("Electrical Engineer - Early Career - Robotics", "title", ("new_grad", "hardware")),
            ("SWE Intern, Platform", "robotics", ("intern", "software")),
            ("Robotics Engineer / Lab Technician Intern", "title", ("intern", "robotics")),
            ("Software Engineer I", "robotics", ("new_grad", "software")),
            ("Software Engineer Intern - Rising Senior Undergraduate - Agentic Robotics", "title",
             ("intern", "software")),
            ("2027 Engineer Intern - Infrastructure, Data", "robotics", ("intern", "software")),
        ]:
            self.assertEqual(self.verdict(title, scope=scope), want, title)

    def test_rejects(self):
        for title, scope in [
            ("Senior Robotics Engineer", "robotics"), ("Robotics Engineer", "robotics"),
            ("Commercial Operations Intern", "robotics"), ("Robotic Process Automation Intern", "title"),
            ("Software Engineer Intern", "title"), ("AI/ML Research Intern - Autonomous Agents", "title"),
            ("Robotics Data Collection Operator", "title"), ("Accounting Intern", "robotics"),
            ("Postdoctoral Researcher Intern - Robotics", "title"), ("Robotics Sales Intern", "title"),
        ]:
            self.assertIsNone(self.verdict(title, scope=scope), title)

    def test_feed_trust_and_phd(self):
        self.assertEqual(self.verdict("Robotics Software Engineer", feed="new_grad")[0], "new_grad")
        self.assertIsNone(self.verdict("Mechatronics Engineer 2", feed="new_grad"))
        phd = lambda t: classify.classify([job(t)])[0][0]["phd"]
        self.assertTrue(phd("Robotics Research Intern - PhD"))
        self.assertFalse(phd("Robotics Research Intern - MS/PhD"))


class Sources(unittest.TestCase):
    def test_same_posting_same_key(self):
        u = "e51cd317-2fa5-4f58-8bd7-e3cd1e6d1f8a"
        self.assertEqual(sources.job_key(f"https://jobs.ashbyhq.com/cobot/{u}"),
                         sources.job_key(f"https://jobs.ashbyhq.com/cobot/{u}/application?utm=1"))
        self.assertEqual(sources.job_key("https://boards.greenhouse.io/apptronik/jobs/62?gh_jid=62"),
                         sources.job_key("https://job-boards.greenhouse.io/apptronik/jobs/62"))

    def test_pay_is_conservative(self):
        p = sources.pay_from_text
        self.assertEqual(p("The range is $20-$25/hr."), "$20 to $25/hr")
        self.assertEqual(p("$45.50 \u2013 $62 per hour"), "$45.50 to $62/hr")
        self.assertEqual(p("between $120,000 and $150,000 a year"), "$120k to $150k/yr")
        self.assertEqual(p("$90k - $120k"), "$90k to $120k/yr")
        for t in ("a $5,000 stipend", "", None, "a gift card worth $25 - $50",
                  "Level 1: $100,000 - $120,000. Level 2: $130,000 - $160,000"):
            self.assertIsNone(p(t), t)

    def test_funding_is_not_pay(self):
        self.assertIsNone(sources.pay_from_text("raising $20 to $50 million"))

    def test_boards(self):
        gh = {"jobs": [{"title": "Robotics Intern", "id": 1, "location": {"name": "Austin, Texas"},
                        "absolute_url": "https://job-boards.greenhouse.io/a/jobs/1",
                        "first_published": "2026-12-20T10:00:00-05:00", "content": "&lt;p&gt;x&lt;/p&gt;",
                        "pay_input_ranges": [{"min_cents": 3000, "max_cents": 4500,
                                              "currency_type": "USD", "title": "Pay"}]}]}
        lv = [{"text": "Autonomy Intern", "createdAt": 1793719746402,
               "hostedUrl": "https://jobs.lever.co/a/44812007-50a8-49e6-87ed-3fac9fa6b418",
               "categories": {"commitment": "Intern", "location": "Los Altos, CA"}}]
        ash = {"jobs": [{"title": "Platform Engineer", "employmentType": "Intern", "isListed": True,
                         "location": "Santa Clara", "secondaryLocations": [{"location": "NYC"}],
                         "address": {"postalAddress": {"addressRegion": "California",
                                                       "addressLocality": "Santa Clara"}},
                         "publishedAt": "2026-12-15T21:47:36.655+00:00", "compensation": None,
                         "jobUrl": "https://jobs.ashbyhq.com/a/e51cd317-2fa5-4f58-8bd7-e3cd1e6d1f8a"},
                        {"title": "Hidden", "isListed": False}]}
        for fn, data, loc, pay in ((sources.greenhouse, gh, ["Austin, TX"], "$30 to $45/hr"),
                                   (sources.lever, lv, ["Los Altos, CA"], None),
                                   (sources.ashby, ash, ["Santa Clara, CA", "New York, NY"], None)):
            with mock.patch.object(sources, "get_json", return_value=data):
                got = fn("A", "a", "robotics")
            self.assertEqual(len(got), 1)
            self.assertEqual((got[0]["locations"], got[0]["pay"]), (loc, pay))
            self.assertGreater(got[0]["posted"], 1.7e9)
            self.assertEqual(classify.classify(got)[0][0]["level"], "intern")


class Visa(unittest.TestCase):
    def test_wording(self):
        from bot import visa
        for want, text in [
            ("us_person", "This position requires access to export-controlled information or items that "
                          "require \u201cU.S. Person\u201d status."),
            ("us_person", "Applicants must be a U.S. citizen, lawful permanent resident, or refugee."),
            ("citizen", "U.S. citizenship is required for this role."),
            ("citizen", "Must be a US Citizen."),
            ("export", "To conform to export regulations, applicant must be a (i) U.S. citizen or national, "
                       "(ii) U.S. lawful permanent resident, or be eligible to obtain the required "
                       "authorizations from the U.S. Department of State."),
            ("clearance", "Ability to obtain a Secret security clearance."),
            ("no", "We are unable to sponsor visas at this time."),
            ("no", "Visa sponsorship is not available for this position."),
            ("no", "Candidates must be authorized to work in the US without current or future sponsorship."),
            ("no", "This role does not offer sponsorship for employment visa status."),
            ("no", "We don\u2019t sponsor work visas for interns."),
            ("no_cpt", "We cannot support CPT or OPT for this internship."),
            ("cpt", "We do not offer visa sponsorship, but students on CPT or OPT are welcome."),
            ("cpt", "F-1 students with CPT/OPT are eligible."),
            # Wording seen in real postings
            ("auth", "Must have and maintain US work authorization."),
            ("no", "We want every candidate who is eligible to work in the United States. However, we are "
                   "not able to sponsor visas for this position."),
            ("no", "Must be authorized to work in the United States and not require work authorization "
                   "sponsorship by our company."),
            ("no", "Authorized to work in the U.S. (no sponsorship available)"),
            ("cpt", "If your work authorization is through CPT, please consult your school."),
            ("us_person", "This team works on projects for the government which requires U.S. Person eligibility."),
            ("us_person", "Applicants must qualify as a U.S. person under the ITAR. Some positions will "
                          "require current U.S. Citizenship due to contract requirements."),
            ("citizen", "Applicants must qualify as a U.S. person under the ITAR.\nITAR\nU.S. Citizenship required"),
            ("export", "Employment is conditioned on authorization to work and the release of these items, "
                       "which might include obtaining an export license."),
            (None, "Must complete Form I-9 to verify you are authorized to work in the US."),
            ("sponsors", "We sponsor visas for exceptional candidates."),
            ("sponsors", "Visa sponsorship is available for this role."),
            (None, "Skydio uses E-Verify to confirm employment eligibility in the United States of America."),
            (None, "We hire without regard to race, citizenship, or immigration status. US citizens and all "
                   "persons must be treated equally regardless of origin."),
            (None, "Sponsor and mentor student robotics teams as part of employment."),
            (None, "Active security clearance is a plus."),
            (None, "Familiarity with export control processes."),
            (None, "We sponsor visas. We are unable to sponsor visas for interns."),
            (None, "Opt in to our newsletter. Not all candidates will be contacted."),
            (None, ""),
        ]:
            self.assertEqual(visa.read(text), want, text)

    def test_posting_address(self):
        from bot import visa
        self.assertEqual(
            visa.api_url("https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Austin-TX/Intern_R12?x=1"),
            "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/Austin-TX/Intern_R12")
        self.assertEqual(visa.api_url("https://job-boards.greenhouse.io/acme/jobs/62?gh_jid=62"),
                         "https://boards-api.greenhouse.io/v1/boards/acme/jobs/62")
        self.assertIsNone(visa.api_url("https://acme.com/jobs/1"))

    def test_fill_reads_once_and_survives_failure(self):
        from bot import visa
        a = {"id": "a", "url": "https://x.com/a", "posted": 1000, "visa": None, "visa_read": False}
        page = "<script>var x='US citizens only required'</script><p>" + "Build robots. " * 60 \
            + "</p><li>We are unable to sponsor visas.</li>"
        with mock.patch.object(visa.requests, "get") as get:
            get.return_value = mock.Mock(text=page)
            visa.fill([a], {}, 1000)
            self.assertEqual((a["visa"], a["visa_read"]), ("no", True))
            b = {**a, "visa": None, "visa_read": False}
            visa.fill([b], {"a": a}, 1000)
            self.assertEqual((b["visa"], get.call_count), ("no", 1))
            get.side_effect = OSError
            c = {**b, "id": "c", "visa": None, "visa_read": False}
            visa.fill([c], {}, 1000)
            self.assertEqual((c["visa"], visa.label(c)), (None, visa.UNREAD))
            self.assertEqual(visa.label({"visa": None, "visa_read": True}), visa.UNKNOWN)


class Pick(unittest.TestCase):
    cfg = dict(max_age_days=7, include_phd_only=True, carousel_roles=40, reel_roles=4,
               max_per_company_in_reel=2)

    def ready(self, *jobs):
        return pick.merge(classify.classify(list(jobs))[0])

    def test_merge_and_memory(self):
        u = "https://jobs.lever.co/a/44812007-50a8-49e6-87ed-3fac9fa6b418"
        a = job("Robotics Intern", url=u + "/apply", feed="intern")
        b = job("Robotics Intern (Summer)", url=u, pay="$30 to $40/hr")
        m = self.ready(a, b)
        self.assertEqual((len(m), m[0]["url"], m[0]["pay"]), (1, u, "$30 to $40/hr"))
        self.assertEqual(len(pick.choose(m, {}, self.cfg, 1000)[1]), 1)
        self.assertEqual(pick.choose(m, {m[0]["keys"][0]: "d"}, self.cfg, 1000)[1], [])
        self.assertEqual(pick.choose(m, {}, self.cfg, 1000 + 8 * 86400)[1], [])

    def test_company_cap(self):
        m = self.ready(*[job(f"Robotics Intern {c}", "Big") for c in "ABCD"], job("Robotics Intern", "Small"))
        reel, car = pick.choose(m, {}, self.cfg, 1000)
        self.assertEqual((len(reel), len(car)), (3, 5))

    def test_numbers_are_permanent(self):
        book = {"next": 1, "numbers": {}, "latest": None}
        a, b = self.ready(job("Robotics Intern A"), job("Robotics Intern B"))
        pick.number([a, b], [a], book)
        self.assertEqual((a["n"], b["n"]), (1, None))
        pick.number([b], [b], book)  # A closed: its number is not reused
        self.assertEqual((b["n"], book["next"]), (2, 3))
        renamed = {**a, "id": "acme|new title", "n": None}
        pick.number([renamed], [renamed], book)
        self.assertEqual((renamed["n"], book["next"]), (1, 3))

    def test_blocked_roles_stay_gone(self):
        book = {"next": 1, "numbers": {}}
        a, b = self.ready(job("Robotics Intern A"), job("Robotics Intern B"))
        pick.number([a, b], [a, b], book)
        pick.update_blocked(book, "#1, ")
        self.assertEqual([j["n"] for j in pick.drop_blocked([a, b], book)], [2])
        pick.update_blocked(book, None, None)  # the next day
        retitled = {**a, "id": "acme|new title"}
        self.assertEqual(pick.drop_blocked([retitled], book), [])
        with self.assertRaises(SystemExit):
            pick.update_blocked(book, "99")
        pick.update_blocked(book, "", "1")
        self.assertEqual(len(pick.drop_blocked([a, b], book)), 2)

    def test_opening_lines_are_true(self):
        from bot import hooks
        known = ["Tesla", "Figure"]
        jobs = self.ready(job("Robotics Intern", "Figure", pay="$40 to $45/hr"),
                          job("Robotics Intern", "Tesla"), job("Robotics Intern", "Tiny Co"))
        lines = {hooks.opening(jobs, known, d) for d in range(6)}
        self.assertEqual(lines, {"Figure and Tesla are hiring for robotics",
                                 "Robotics internships paying up to $45/hr",
                                 "3 robotics internships to apply to before everyone else"})
        small = self.ready(job("Robotics Engineer New Grad", "Tiny Co", pay="$90k to $120k/yr"))
        self.assertEqual({hooks.opening(small, known, d) for d in range(6)},
                         {"1 robotics new grad jobs to apply to before everyone else"})
        title = hooks.caption_title(jobs, known, "December 2026")
        self.assertEqual(title, "Robotics internships hiring now (December 2026): Figure, Tesla, Tiny Co")

    def test_company_colors(self):
        colors = {"companies": {"Waymo": "#00E89D"}, "palette": ["#00E090", "#1F5FD6", "#E85D1F"]}
        book = {"next": 1, "numbers": {}}  # a book saved before colors existed
        jobs = self.ready(*[job("Robotics Intern", c) for c in ("Waymo", "Acme", "Beta")])
        pick.paint(jobs, colors, book)
        got = {j["company"]: j["color"] for j in jobs}
        self.assertEqual(got["Waymo"], "#00E89D")
        self.assertEqual(len(set(got.values())), 3)
        self.assertNotIn("#00E090", got.values())  # too close to Waymo's
        later = self.ready(job("Another Robotics Intern", "Beta"))
        pick.paint(later, colors, book)
        self.assertEqual(later[0]["color"], got["Beta"])

    def test_every_color_is_readable(self):
        import yaml
        from bot import render
        c = yaml.safe_load((Path(pick.__file__).parent.parent / "colors.yml").read_text())
        for h in [*c["companies"].values(), *c["palette"]]:
            bg = pick.rgb(h)
            a, b = sorted((render.light(bg), render.light(render.on(bg))))
            self.assertGreaterEqual((b + 0.05) / (a + 0.05), 4.2, h)

    def test_carousel_starts_with_reel_order(self):
        m = self.ready(*[job(f"Robotics Intern {c}", "Big") for c in "ABCD"], job("Robotics Intern", "Small"))
        reel, car = pick.choose(m, {}, self.cfg, 1000)
        self.assertEqual([j["id"] for j in car[:3]], [j["id"] for j in reel])

    def test_carry_over(self):
        prev = {j["id"]: j for j in self.ready(job("Robotics Intern"))}
        self.assertEqual(len(pick.carry_over([], prev, {"ashby:x"})), 1)
        self.assertEqual(len(pick.carry_over([], prev, set())), 0)
        # The same posting, seen today through another source under a different title.
        again = [{**j, "id": "acme|other title"} for j in prev.values()]
        self.assertEqual(len(pick.carry_over(again, prev, {"ashby:x"})), 1)


class FakeReply:
    def __init__(self, body, code=200):
        self.body, self.status_code, self.ok = body, code, code < 400

    def json(self):
        return self.body


class FakeMeta:
    """Behaves like graph.facebook.com, and can lose the reply to a publish call."""

    def __init__(self, lose_reply=False, fail_carousel=False):
        self.n, self.published, self.calls = 0, [], []
        self.accounts = [{"id": "77", "username": "t"}]
        self.lose, self.fail = lose_reply, fail_carousel

    def request(self, method, url, timeout=None, params=None, data=None):
        path, d = url.split("/v26.0/")[1], params or data
        self.calls.append((method, path, d))
        if path == "me/assigned_instagram_accounts":
            return FakeReply({"data": self.accounts})
        if path == "77/media":
            if self.fail and d.get("media_type") == "CAROUSEL":
                return FakeReply({"error": {"message": "bad children"}}, 400)
            self.n += 1
            return FakeReply({"id": f"c{self.n}"})
        if path == "77/media_publish":
            self.published.append(d["creation_id"])
            if self.lose:
                self.lose = False
                raise publish.requests.ConnectionError("lost")
            return FakeReply({"id": "m" + d["creation_id"]})
        return FakeReply({"status_code": "PUBLISHED" if path in self.published else "FINISHED"})


class Publish(unittest.TestCase):
    m = dict(date="2026-12-22", dir="media/x", reel=True, reel_caption="r", carousel_caption="c",
             slides=[{"file": "1.jpg", "alt": "a"}, {"file": "2.jpg", "alt": "b"}],
             reel_keys=["a"], all_keys=["a", "b"])
    cfg = dict(post_reel=True, post_carousel=True, handle="@T")

    def go(self, meta, posted):
        ig = publish.Instagram("SECRET", "https://graph.facebook.com/v26.0", sleep=lambda s: 0)
        ig.http.request = meta.request
        saves = []
        with mock.patch.object(publish, "wait_until_live"):
            publish.run(self.m, "https://p/", self.cfg, posted,
                        lambda d: saves.append(json.loads(json.dumps(d))), 1766000000, client=ig)
        return saves

    def test_posts_once_per_day(self):
        meta, posted = FakeMeta(), {"jobs": {}, "posts": {}}
        self.go(meta, posted)
        self.assertEqual(len(meta.published), 2)
        self.assertEqual(set(posted["jobs"]), {"a", "b"})
        self.go(meta, posted)
        self.assertEqual(len(meta.published), 2)
        reel = next(d for _, p, d in meta.calls if p == "77/media")
        self.assertEqual((reel["media_type"], reel["video_url"]), ("REELS", "https://p/media/x/reel.mp4"))
        self.assertNotIn("SECRET", json.dumps(meta.calls))

    def test_picks_the_right_account(self):
        meta = FakeMeta()
        meta.accounts = [{"id": "1", "username": "personal"}, {"id": "77", "username": "t"}]
        self.go(meta, {"jobs": {}, "posts": {}})
        self.assertEqual(len(meta.published), 2)
        for wrong in ([], [{"id": "1", "username": "a"}, {"id": "2", "username": "b"}]):
            meta = FakeMeta()
            meta.accounts = wrong
            with self.assertRaises(RuntimeError):
                self.go(meta, {"jobs": {}, "posts": {}})
            self.assertEqual(meta.published, [])

    def test_lost_reply_does_not_double_post(self):
        meta = FakeMeta(lose_reply=True)
        self.go(meta, {"jobs": {}, "posts": {}})
        self.assertEqual(len(meta.published), len(set(meta.published)))

    def test_reel_is_remembered_when_carousel_fails(self):
        posted = {"jobs": {}, "posts": {}}
        with self.assertRaises(RuntimeError):
            self.go(FakeMeta(fail_carousel=True), posted)
        self.assertEqual((set(posted["jobs"]), list(posted["posts"]["2026-12-22"])), ({"a"}, ["reel"]))
        meta = FakeMeta()
        self.go(meta, posted)  # a rerun posts only the carousel
        self.assertEqual(len(meta.published), 1)


class Page(unittest.TestCase):
    def test_hostile_title_and_link(self):
        import tempfile
        jobs = Pick().ready(job("</script><script>alert(1)</script> Robotics Intern"),
                            job("Robotics Intern B", url="javascript:alert(1)"))
        with tempfile.TemporaryDirectory() as t:
            page.write_index(jobs, {"brand": "A & B"}, {"label": "x"}, Path(t))
            s = (Path(t) / "index.html").read_text()
        self.assertNotIn("<script>alert", s)
        self.assertNotIn("javascript:", s)
        self.assertEqual(len(json.loads(re.search(r'id="d">(.*?)</script>', s)[1])["jobs"]), 1)


if __name__ == "__main__":
    unittest.main()
