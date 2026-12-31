# Robotics jobs bot

Every morning it finds new robotics internships and new grad roles, renders a Reel,
updates a link-in-bio jobs page, waits for your approval, then posts to Instagram.

    company boards + SimplifyJobs lists -> filter -> dedupe -> video, slides, page
      -> GitHub Pages (hosts the media) -> you approve -> Instagram

Runs on GitHub Actions and Pages, which are free for public repos.

## Setup

**1. Name it.** Edit `brand` and `handle` in `config.yml`.

**2. Put it on GitHub.** This creates a public repo, turns on Pages, adds the approval step and
starts a first run. It posts nothing.

    cd ~/code/robotics-jobs-bot
    bash setup.sh

When the run finishes, open `preview.html` on your Pages site to see that day's post.

**3. Get an Instagram token.**
1. In the Instagram app, switch the account to Professional (Creator or Business).
2. At https://developers.facebook.com/apps create an app with the use case
   "Manage messaging & content on Instagram", owned by a business portfolio. Choose Customize,
   then "API setup with Unified login".
3. Under "Configure your app", create a configuration that includes `instagram_basic` and
   `instagram_content_publish`, with a token that never expires. Any HTTPS page of yours works as
   the redirect URL, such as your Pages site.
4. Under "Generate access tokens", add your account, accept the invite on instagram.com
   (Settings > Website permissions > Apps and websites > Tester invites), then generate the token.
5. Store it, then check it. The check posts nothing.

       gh secret set IG_ACCESS_TOKEN
       gh workflow run check-token.yml

**4. Turn posting on.**

    gh variable set PUBLISH_ENABLED --body true
    gh workflow run daily.yml

Open the run, check the preview, then choose Review deployments > Approve.

**5. Put the Pages URL in your Instagram bio.**

## Role numbers

Each posted role gets a permanent number, shown in the video, slides and caption. Typing it into
the search box on the jobs page finds that role and its apply link. Captions use `[214]` rather
than `#214`, because Instagram treats the latter as a hashtag.

## Day to day

- **Skip a day:** do not approve. The roles stay in line until they are 7 days old.
- **Remove a role:** before approving, run `gh workflow run daily.yml -f block="29 19"` with the
  numbers from the cards. It rebuilds the post without them, and they never come back, on the jobs
  page either. Undo with `-f unblock="29"`.
- **Go fully automatic:** repo Settings > Environments > instagram, remove yourself as reviewer.
- **Stop posting:** `gh variable set PUBLISH_ENABLED --body false`
- **Retry a failed post:** use "Re-run failed jobs" on that run. It sends only what is missing.
- **Add a company:** add a line to `companies.yml`, then run `python -m bot check-boards`.
- **Change the filter:** the patterns are at the top of `bot/classify.py`.

Optional: `gh secret set ANTHROPIC_API_KEY` lets Claude judge ambiguous titles such as "Embedded
Intern". Without it those are left out. This is paid API usage.

## Run it locally

    python3 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    python -m bot build
    open site/preview.html
    python -m unittest discover -s tests

## Files

| File | Job |
|---|---|
| `config.yml` | Name, handle, limits, hashtags |
| `colors.yml` | Each company's background color |
| `companies.yml` | Which boards to read |
| `bot/sources.py` | Reads Greenhouse, Lever, Ashby and SimplifyJobs |
| `bot/classify.py` | Is it robotics, technical, and early career? |
| `bot/visa.py` | What each posting says about visas and citizenship |
| `bot/pick.py` | Merges duplicates and picks today's roles |
| `bot/hooks.py` | Opening line of the Reel and first line of the caption |
| `bot/render.py` | Draws the Reel and slides, makes the music |
| `bot/page.py` | Jobs page and preview page |
| `bot/publish.py` | Instagram API |
| `data/numbers.json` | Permanent role numbers. Do not delete it, or numbers start over |
| `data/posted.json` | What has been posted. Do not delete it, or roles repeat |

## Known limits

- Only a clear pay range in the posting is shown. Anything ambiguous is left blank.
- Companies on Workday, iCIMS or their own site come only through SimplifyJobs.
- Titles are judged by pattern, so a few wrong ones will get through. That is what approval is for.
- The font is Barlow Condensed (SIL Open Font License, in `assets/fonts`). The music is generated
  by `render.py`. SimplifyJobs is credited on the jobs page.
