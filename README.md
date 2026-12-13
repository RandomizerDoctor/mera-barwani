# Barwani Daily engine

Builds 3 to 4 Hindi info posts a day for the Barwani page and publishes them to Instagram,
with one approval per week.

## The week (times IST)
- **Sunday 5:00 PM** `plan`: picks next Monday to Sunday's cards from the bank, draws them into
  `docs/plan/<monday>/`, and opens one issue "Posts for week of <monday>" with every card and caption.
- **Add the label `approved` to that issue once.** That approves the whole week. Untick a line to
  skip that one post; remove the label or close the issue to stop the rest of the week.
- Slots, each run by `post --slot`:
  - **8:00 AM** Mon and Thu: weather (live data, built on the day)
  - **9:30 AM** daily: places, history, useful info or festivals; date-pinned cards go here
  - **1:00 PM**: health tip Mon, Wed, Fri (under the doctor's name); quiz on other days
  - **6:30 PM**: mandi rates Mon to Sat (live, skipped if too few fresh rates or unchanged); a bank card on Sunday
- Each post adds a comment on the week's issue; the issue closes itself after Sunday 6:30 PM.
- Instagram allows 100 API posts per 24 hours, so 4 a day is far inside the limit.
- `python run.py plan --dry --date 2026-12-21` draws a week locally without git or an issue.

The old one-a-day commands (`prepare`, `publish`) still work by hand but are no longer scheduled.

## Where the content comes from
- **Mandi (Mon) and weather (Thu):** pulled and drawn by code, no AI. Mandi rows older than 3 days
  are dropped, and with fewer than 4 fresh rates the day uses a bank post instead. Weather is Open-Meteo (free, credit shown on the card).
- **Health, places, history, useful info, festivals, quiz:** from the content bank in `bank/*.json`.
  Each item is used once. Approval happens on the weekly issue; an item with `"hold": true` is never picked.
  `check` notes on an item are shown on the issue next to that card. `pin_date` (MM-DD) or `date` (YYYY-MM-DD) pins an item
  to a day, for example Bhima Nayak on 29 December.
- **Captions:** Claude rewrites the card's facts as a short caption. If it adds any number that is
  not on the card, the engine throws that caption away and uses a plain one.
- `python build_bank.py jagah 10` drafts 10 place posts with Claude + web search, all unapproved.

## Modes (`config.json` > `mode`)
- `review` (default): every post needs the `approved` label.
- `hybrid`: mandi and weather post on their own; bank posts need the label.
- `auto`: everything posts on its own (bank items are still approved once, up front).

## One-time setup
Done: Instagram account (professional), this repo, the labels `post` and `approved`.

Still to do, about 20 minutes:
1. **Meta app and token** (developers.facebook.com, signed in with the Facebook account you use):
   - My Apps > **Create App** > use case **Other** > app type **Business** > name it (for example
     "mera barwani poster") > Create.
   - On the app's page, find **Instagram** and click **Set up**.
   - Left menu: **Instagram > API setup with Unified login** (newer apps no longer get
     "API setup with Instagram login"). Link a business portfolio when asked, then
     **Create new configuration** > **Generate access tokens** > **Add account** > `mera.barwani`
     as Instagram Tester, and accept the invite in Instagram > Settings > Apps and websites >
     Tester invites. Meta says the account must be public.
   - Click **Generate token** next to `mera.barwani` and copy it with the copy button. This token
     starts with `EAA` and never expires.
2. **Put the token in GitHub:** this repo > Settings > Secrets and variables > Actions >
   New repository secret, name `IG_ACCESS_TOKEN`, paste the token. Never paste it in chat.
   The account id for `EAA` tokens (`17841473760035150`, the number under `mera.barwani` on the
   Meta page) is in `config.json` > `ig_user_id`. A secret `IG_USER_ID` overrides it if ever needed.
3. **Captions (optional, costs money):** for Claude-written captions, make an API key in Anthropic's
   console and add it the same way as secret `ANTHROPIC_API_KEY`. Without it, posts use plain captions.
4. **Make the images public:** Settings > General > Change visibility > Public (secrets stay hidden),
   then Settings > Pages > deploy from branch `main`, folder `/docs`.
5. **Pages address:** already set in `config.json` > `public_base_url`. A variable `PUBLIC_BASE_URL`
   overrides it if the address ever changes.
6. **Test with no posting:** Actions > Barwani Daily > Run workflow > `prepare`. It opens an issue
   with the day's card and caption and posts nothing.
7. **Switch on:** remove the `#` from the three `schedule` lines in `.github/workflows/daily.yml`.
   From then on, a post goes out at 8 PM only if its issue has the `approved` label.

## Upkeep
- `EAA` system-user tokens don't expire. If you ever switch to an `IG` token, that one lasts about
  60 days and needs refreshing.
- Check that `instagram_api_version` in `config.json` is still a supported Graph API version.

## Local preview (no posting)
`python run.py preview --date 2026-12-29`
