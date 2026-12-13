"""Barwani Daily engine.

  python run.py prepare [--date YYYY-MM-DD]   build the day's post and put it in the review queue
  python run.py publish [--date YYYY-MM-DD]   publish it if approved (or if mode allows auto)
  python run.py preview --date YYYY-MM-DD     build locally only, no queue, no posting
  python run.py check                         confirm the Instagram token works, posts nothing
"""
import argparse
import datetime as dt
import json
import os
import sys

import captions
import posts
import render

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "docs", "posts")


def load_cfg():
    with open(os.path.join(HERE, "config.json"), encoding="utf-8") as fh:
        return json.load(fh)


def today_ist(cfg):
    return (dt.datetime.utcnow() + dt.timedelta(minutes=cfg["timezone_offset_minutes"])).date()


def build(cfg, day):
    post, item = posts.pick(cfg, day)
    if post is None:
        print(f"No approved content for {day}; skipping.")
        return None, None
    os.makedirs(OUT, exist_ok=True)
    img = render.render(post, cfg, os.path.join(OUT, f"{day.isoformat()}.jpg"))
    cap = captions.caption(post, cfg["claude_model"])
    record = {"date": day.isoformat(), "category": post["category"], "caption": cap,
              "image": os.path.relpath(img, HERE), "bank_id": post.get("bank_id")}
    with open(os.path.join(OUT, f"{day.isoformat()}.json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)
    return record, item


def auto_ok(cfg, category):
    return cfg["mode"] == "auto" or (cfg["mode"] == "hybrid" and category in cfg["auto_approve_categories"])


def cmd_prepare(cfg, day):
    import review
    record, item = build(cfg, day)
    if not record:
        return
    if item:
        posts.mark_used(item, day)
    url = f"{os.environ['PUBLIC_BASE_URL'].rstrip('/')}/posts/{day.isoformat()}.jpg"
    n = review.open_issue(day, url, record["caption"], auto_ok(cfg, record["category"]))
    print(f"Queued post for {day} as issue #{n}")


def cmd_publish(cfg, day):
    import publish
    import review
    with open(os.path.join(OUT, f"{day.isoformat()}.json"), encoding="utf-8") as fh:
        record = json.load(fh)
    issue = review.find_issue(day)
    if issue is None:
        print("No open review issue for today (skipped or already handled).")
        return
    if not review.is_approved(issue):
        review.close_with_comment(issue["number"], "Not approved in time, so it was not posted.")
        print("Not approved; skipped.")
        return
    url = f"{os.environ['PUBLIC_BASE_URL'].rstrip('/')}/posts/{day.isoformat()}.jpg"
    if not publish.wait_for_public(url):
        sys.exit(f"Image is not public yet at {url}")
    media_id = publish.publish_image(os.environ.get("IG_USER_ID"), os.environ["IG_ACCESS_TOKEN"], url,
                                     record["caption"], cfg["instagram_api_version"])
    review.close_with_comment(issue["number"], f"Published to Instagram (media id {media_id}).")
    print(f"Published {day}: {media_id}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["prepare", "publish", "preview", "check"])
    ap.add_argument("--date")
    args = ap.parse_args()
    cfg = load_cfg()
    day = dt.date.fromisoformat(args.date) if args.date else today_ist(cfg)
    if args.command == "check":
        import publish
        token = os.environ.get("IG_ACCESS_TOKEN")
        if not token:
            sys.exit("IG_ACCESS_TOKEN secret is missing.")
        r = publish.requests.get(f"{publish.BASE}/{cfg['instagram_api_version']}/me", timeout=30,
                                 params={"fields": "user_id,username,account_type", "access_token": token})
        body = r.json()
        if r.status_code != 200:
            sys.exit(f"Token check failed: {body.get('error', {}).get('message', body)}")
        print(f"Token works for @{body.get('username')} (account type: {body.get('account_type')}). Nothing was posted.")
        return
    if args.command == "preview":
        record, _ = build(cfg, day)
        print(json.dumps(record, ensure_ascii=False, indent=2))
    elif args.command == "prepare":
        cmd_prepare(cfg, day)
    else:
        cmd_publish(cfg, day)


if __name__ == "__main__":
    main()
