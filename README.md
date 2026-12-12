# Barwani Daily engine

Builds one Hindi info post a day for the Barwani page and publishes it to Instagram.

## What it does each day (times IST)
- **5:30 PM** `prepare`: picks the day's slot from `config.json` > `calendar`, builds the card, writes
  the caption, saves the image to `docs/posts/`, and opens a GitHub issue with the image and caption.
- **8:00 PM** `publish`: if that issue has the label `approved`, it posts to Instagram and closes the
  issue. If not, it skips the day.

## Where the content comes from
- **Mandi (Mon) and weather (Thu):** pulled and drawn by code, no AI. Mandi rows older than 2 days
  are dropped. Weather is Open-Meteo (free, credit shown on the card).
- **Health, places, history, festivals, quiz:** from the content bank in `bank/*.json`. Only items
  with `"approved": true` are ever posted. `pin_date` (MM-DD) or `date` (YYYY-MM-DD) pins an item
  to a day, for example Bhima Nayak on 29 December.
- **Captions:** Claude rewrites the card's facts as a short caption. If it adds any number that is
  not on the card, the engine throws that caption away and uses a plain one.
- `python build_bank.py jagah 10` drafts 10 place posts with Claude + web search, all unapproved.

## Modes (`config.json` > `mode`)
- `review` (default): every post needs the `approved` label.
- `hybrid`: mandi and weather post on their own; bank posts need the label.
- `auto`: everything posts on its own (bank items are still approved once, up front).

## One-time setup
1. Create the Instagram account and switch it to a professional account.
2. developers.facebook.com: create an app, add the "Instagram API with Instagram Login" product,
   add your account as a tester, and generate a long-lived token with
   `instagram_business_basic` and `instagram_business_content_publish`. Note your Instagram user id.
3. Create a **public** GitHub repo with these files (the images have to be public for Instagram to
   fetch them; secrets stay hidden). Settings > Pages: deploy from branch `main`, folder `/docs`.
4. Settings > Secrets and variables > Actions:
   - secrets `IG_USER_ID`, `IG_ACCESS_TOKEN`, `ANTHROPIC_API_KEY` (optional; plain captions without it)
   - variable `PUBLIC_BASE_URL` = `https://<github-user>.github.io/<repo>`
5. Create the labels `post` and `approved` in the repo's Issues tab.
6. Actions tab > Barwani Daily > Run workflow > `prepare`, to test.

## Upkeep
- The Instagram token lasts about 60 days. Refresh it before then and update the secret.
- Check that `instagram_api_version` in `config.json` is still a supported Graph API version.

## Local preview (no posting)
`python run.py preview --date 2026-12-29`
