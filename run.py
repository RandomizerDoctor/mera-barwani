"""Barwani Daily engine.

  python run.py prepare [--date YYYY-MM-DD]   build the day's post and put it in the review queue
  python run.py publish [--date YYYY-MM-DD]   publish it if approved (or if mode allows auto)
  python run.py preview --date YYYY-MM-DD     build locally only, no queue, no posting
  python run.py check                         confirm the Instagram token works, posts nothing
  python run.py plan [--date YYYY-MM-DD]      plan the next Mon-Sun (or the week of --date) and open one review issue
  python run.py post --slot SLOT [--date ...] post one slot (weather, subah, dopahar, shaam) if the week is approved
  python run.py plan --dry --date ...         draw the week's cards locally, no git, no issue
  python run.py reeltest [--card plan/...jpg] make a reel and have Instagram process it, posts nothing
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time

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
    url = f"{(os.environ.get('PUBLIC_BASE_URL') or cfg['public_base_url']).rstrip('/')}/posts/{day.isoformat()}.jpg"
    n = review.open_issue(day, url, record["caption"], auto_ok(cfg, record["category"]))
    print(f"Queued post for {day} as issue #{n}")


def cmd_publish(cfg, day):
    import publish
    import review
    issue = review.find_issue(day)
    if issue is None:
        print("No open review issue for today (skipped or already handled).")
        return
    with open(os.path.join(OUT, f"{day.isoformat()}.json"), encoding="utf-8") as fh:
        record = json.load(fh)
    if not review.is_approved(issue):
        review.close_with_comment(issue["number"], "Not approved in time, so it was not posted.")
        print("Not approved; skipped.")
        return
    url = f"{(os.environ.get('PUBLIC_BASE_URL') or cfg['public_base_url']).rstrip('/')}/posts/{day.isoformat()}.jpg"
    if not publish.wait_for_public(url):
        sys.exit(f"Image is not public yet at {url}")
    media_id = publish.publish_image((os.environ.get("IG_USER_ID") or cfg.get("ig_user_id")), os.environ["IG_ACCESS_TOKEN"], url,
                                     record["caption"], cfg["instagram_api_version"])
    review.close_with_comment(issue["number"], f"Published to Instagram (media id {media_id}).")
    print(f"Published {day}: {media_id}")


def base_url(cfg):
    return (os.environ.get("PUBLIC_BASE_URL") or cfg["public_base_url"]).rstrip("/")


def git_save(msg):
    """Commit docs/ and bank/ and push, retrying if another run pushed first."""
    def g(*a, check=True):
        return subprocess.run(["git", *a], cwd=HERE, check=check, capture_output=True, text=True)
    g("config", "user.name", "barwani-daily-bot")
    g("config", "user.email", "actions@users.noreply.github.com")
    g("add", "docs", "bank")
    if g("diff", "--cached", "--quiet", check=False).returncode == 0:
        return
    g("commit", "-m", msg)
    for i in range(4):
        g("pull", "--rebase", "-q", check=False)
        if g("push", check=False).returncode == 0:
            return
        time.sleep(2 ** (i + 1))
    sys.exit("git push failed")


def plan_path(monday):
    return os.path.join(HERE, "docs", "plan", f"{monday.isoformat()}.json")


def cmd_plan(cfg, monday, dry=False):
    import review
    path = plan_path(monday)
    if os.path.exists(path) and not dry:
        print(f"Week {monday} is already planned; nothing to do.")
        return
    outdir = os.path.join(HERE, "docs", "plan", monday.isoformat())
    os.makedirs(outdir, exist_ok=True)
    records = []
    if not dry:
        import clips
        for c in clips.ingest():
            print(f"New clip in the bank: {c['clip']} as {c['id']}")
    for day, slot, kind, item in posts.plan_week(cfg, monday):
        rec = {"date": day.isoformat(), "slot": slot, "time": posts.SLOTS[slot], "kind": kind}
        if kind == "bank":
            post = posts.bank_post(item, cfg, day)
            out = os.path.join(outdir, f"{day.isoformat()}-{slot}.jpg")
            if post["category"] == "video":
                import clips
                img = clips.preview(post, out)
            else:
                img = render.render(post, cfg, out)
            rec.update(category=post["category"], bank_id=item["id"],
                       title=f"{posts.TAGS[post['category']]}: {item.get('question') or post['title']}",
                       caption=captions.caption(post, cfg["claude_model"]), check=item.get("check"),
                       image_path=os.path.relpath(img, os.path.join(HERE, "docs")))
            if not dry:
                posts.mark_used(item, day)
        elif kind == "mausam":
            rec.update(category="mausam", title="मौसम: 7 दिन का पूर्वानुमान (live data)")
        else:
            rec.update(category="mandi", title="मंडी भाव (live data)")
        records.append(rec)
    with open(path if not dry else os.path.join(outdir, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(records, fh, ensure_ascii=False, indent=2)
    left = posts.bank_left()
    print(f"Planned {len(records)} posts for week of {monday}. Bank left after this week: {left}")
    if dry:
        return
    git_save(f"Plan for week of {monday}")
    first = next((r for r in records if r["kind"] == "bank"), None)
    if first:
        import publish
        publish.wait_for_public(f"{base_url(cfg)}/{first['image_path']}")
    n = review.open_week_issue(monday, records, base_url(cfg))
    # On 28 Dec he approved every card then in the bank ("Approve all the post in the bank").
    # A week made only of those cards (plus live weather/mandi) is approved by itself;
    # any newer card means the week waits for his label as usual.
    bank = {b["id"]: b for b in posts.load_bank()}
    ids = [r["bank_id"] for r in records if r["kind"] == "bank"]
    if ids and all(bank.get(i, {}).get("preapproved") for i in ids):
        review.add_label(n, "approved")
        review.comment(n, "Approved automatically: every card this week was in the bank you approved on "
                          "28 Dec. To skip one, untick it; to stop the week, remove the label.")
    if sum(left.values()) < 20:
        review.comment(n, f"Heads-up: the content bank is running low ({left}). Ask Claude to write more.")
    print(f"Opened issue #{n}")


def cmd_post(cfg, day, slot):
    import publish
    import review
    monday = day - dt.timedelta(days=day.weekday())
    path = plan_path(monday)
    if not os.path.exists(path):
        print(f"No plan for week of {monday}.")
        return
    with open(path, encoding="utf-8") as fh:
        records = json.load(fh)
    issue = review.find_week_issue(monday)
    try:
        rec = next((r for r in records if r["date"] == day.isoformat() and r["slot"] == slot), None)
        if rec is None or rec.get("media_id") or rec.get("skipped"):
            print("Nothing to post in this slot.")
            return
        if issue is None or not review.is_approved(issue):
            print("Week not approved (or issue closed); not posting.")
            return
        if not review.ticked(issue, review.key(rec)):
            print("Unticked in the review issue; skipping.")
            rec["skipped"] = "unticked"
            return
        if rec["kind"] == "bank":
            url = f"{base_url(cfg)}/{rec['image_path']}"
            cap = rec["caption"]
            item = next((b for b in posts.load_bank() if b["id"] == rec["bank_id"]), None)
            post = posts.bank_post(item, cfg, day) if item else None
        else:
            post = posts.mandi_post(cfg, day) if rec["kind"] == "mandi" else posts.weather_post(cfg, day)
            if post is None:
                print("Too few fresh mandi rates; skipping.")
                rec["skipped"] = "no data"
                return
            if rec["kind"] == "mandi":
                sig = json.dumps(post["facts"]["rows"], ensure_ascii=False)
                if any(r.get("data_sig") == sig for r in records):
                    print("Mandi rates unchanged since the last card; skipping.")
                    rec["skipped"] = "unchanged"
                    return
                rec["pending_sig"] = sig
            os.makedirs(OUT, exist_ok=True)
            img = render.render(post, cfg, os.path.join(OUT, f"{day.isoformat()}-{slot}.jpg"))
            cap = captions.caption(post, cfg["claude_model"])
            rec["caption"] = cap
            git_save(f"{rec['kind']} card for {day}")
            url = f"{base_url(cfg)}/{os.path.relpath(img, os.path.join(HERE, 'docs'))}"
        local = os.path.join(HERE, "docs", rec["image_path"]) if rec["kind"] == "bank" else img
        media_id, fmt = send(cfg, local, url, cap, f"{day.isoformat()}-{slot}", post)
        rec["media_id"] = media_id
        rec["format"] = fmt
        if rec.pop("pending_sig", None):
            rec["data_sig"] = json.dumps(post["facts"]["rows"], ensure_ascii=False)
        review.comment(issue["number"], f"Posted `{review.key(rec)}` {rec['title']} as a {fmt} (media id {media_id}).")
        print(f"Published {review.key(rec)}: {media_id}")
    finally:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(records, fh, ensure_ascii=False, indent=2)
        git_save(f"Post log {day} {slot}")
        if day.weekday() == 6 and slot == "shaam" and issue is not None:
            done = sum(1 for r in records if r.get("media_id"))
            review.close_with_comment(issue["number"], f"Week over: {done} of {len(records)} posts went out.")


def _ig(cfg):
    return (os.environ.get("IG_USER_ID") or cfg.get("ig_user_id")), os.environ["IG_ACCESS_TOKEN"], cfg["instagram_api_version"]


def _reel_file(cfg, card_path, name, post=None):
    """Make the reel (animated if a post is given, else the card with a slow zoom), push it so
    GitHub Pages serves it, and return (local path, public url)."""
    import publish
    import reel
    rel = os.path.join("reels", f"{name}.mp4")
    mp4 = os.path.join(HERE, "docs", rel)
    os.makedirs(os.path.dirname(mp4), exist_ok=True)
    if post is not None:
        import motion
        if post["category"] == "video":
            motion.make_clip(post, mp4, name)
        else:
            motion.make_for_post(post, mp4, name)
    else:
        reel.make_reel(card_path, mp4, cfg.get("reel_seconds", 10), name)
    git_save(f"Reel {name}")
    vurl = f"{base_url(cfg)}/{rel}"
    if not publish.wait_for_public(vurl):
        raise RuntimeError(f"Reel is not public yet at {vurl}")
    return mp4, vurl


def fmt_for(cfg, post):
    """His call on 28 Dec: some posts as motion reels, some as plain pictures."""
    if post and post["category"] == "video":
        return "motion"   # a clip is always a reel
    if cfg.get("post_as") == "mixed":
        return "motion" if post and post["category"] in cfg.get("motion_categories", []) else "picture"
    return cfg.get("post_as", "picture")


def send(cfg, card_path, image_url, cap, name, post=None):
    """Post as a motion reel, a zoom reel or a picture (see fmt_for). If a reel fails before
    publishing, post the picture instead so the slot isn't lost. Returns (media id, format)."""
    import publish
    ig, tok, ver = _ig(cfg)
    fmt = fmt_for(cfg, post)
    if fmt in ("reel", "motion"):
        container = None
        try:
            mp4, vurl = _reel_file(cfg, card_path, name, post if fmt == "motion" else None)
            container = publish.reel_container(ig, tok, vurl, cap, ver, cfg.get("reel_location_id") or None)
        except Exception as exc:
            print(f"Reel failed before publishing ({exc}); posting the picture instead.")
        if container:
            media_id = publish.publish_container(ig, tok, container, ver)
            os.remove(mp4)   # Instagram has its copy; keep the site small
            return media_id, fmt
    if not publish.wait_for_public(image_url):
        sys.exit(f"Image is not public yet at {image_url}")
    return publish.publish_image(ig, tok, image_url, cap, ver), "picture"


def cmd_reeltest(cfg, card_rel, bank_id=None):
    """End-to-end Reel test that posts nothing: make a reel (animated if a bank id is given),
    upload it to Instagram as an unpublished container, wait for Instagram to process it, stop."""
    import publish
    ig, tok, ver = _ig(cfg)
    card = os.path.join(HERE, "docs", card_rel)
    post = None
    if bank_id:
        item = next(b for b in posts.load_bank() if b["id"] == bank_id)
        post = posts.bank_post(item, cfg, today_ist(cfg))
    mp4, vurl = _reel_file(cfg, card, "test-" + (bank_id or os.path.splitext(os.path.basename(card))[0]), post)
    print(f"Reel is public at {vurl} ({os.path.getsize(mp4)} bytes)")
    container = publish.reel_container(ig, tok, vurl, "test, not published", ver, cfg.get("reel_location_id") or None)
    print(f"Instagram processed the reel (container {container}). NOT published; it expires by itself.")
    os.remove(mp4)
    git_save("Remove test reel")


def cmd_oneoff(cfg, day, bank_id):
    """Post one bank card right now (outside the weekly plan), on his explicit yes."""
    import publish
    item = next((b for b in posts.load_bank() if b["id"] == bank_id), None)
    if item is None or item.get("used_on"):
        sys.exit(f"{bank_id} not found or already used")
    post = posts.bank_post(item, cfg, day)
    os.makedirs(OUT, exist_ok=True)
    img = render.render(post, cfg, os.path.join(OUT, f"{day.isoformat()}-{bank_id}.jpg"))
    cap = captions.caption(post, cfg["claude_model"])
    posts.mark_used(item, day)
    git_save(f"One-off card {bank_id}")
    url = f"{base_url(cfg)}/{os.path.relpath(img, os.path.join(HERE, 'docs'))}"
    if not publish.wait_for_public(url):
        sys.exit(f"Image is not public yet at {url}")
    media_id, fmt = send(cfg, img, url, cap, f"{day.isoformat()}-{bank_id}", post)
    print(f"Published one-off {bank_id} as a {fmt}: {media_id}")
    try:
        print("Permalink:", publish.permalink(media_id, os.environ["IG_ACCESS_TOKEN"], cfg["instagram_api_version"]))
    except Exception as exc:
        print(f"Could not read permalink: {exc}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["prepare", "publish", "preview", "check", "plan", "post", "oneoff", "reeltest", "discover", "audio"])
    ap.add_argument("--users", help="for discover: comma-separated Instagram usernames")
    ap.add_argument("--card", help="for reeltest: card image path under docs/")
    ap.add_argument("--bank-id")
    ap.add_argument("--date")
    ap.add_argument("--slot", choices=list(posts.SLOTS))
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()
    cfg = load_cfg()
    day = dt.date.fromisoformat(args.date) if args.date else today_ist(cfg)
    if args.command == "plan":
        # with no date: the coming Monday (run on Sunday evening); with a date: that date's week
        monday = day - dt.timedelta(days=day.weekday()) if args.date else day + dt.timedelta(days=7 - day.weekday())
        cmd_plan(cfg, monday, args.dry)
        return
    if args.command == "audio":
        import publish
        ig, tok, ver = _ig(cfg)
        for kind, q in (("music", None), ("music", "hindi"), ("music", "lofi"), ("original_sound", None)):
            try:
                items = publish.trending_audio(ig, tok, ver, q, kind)
                print(f"{kind} {q or 'trending'}: {len(items)} tracks")
                for a in items[:3]:
                    print(" -", a.get("title"), "|", a.get("display_artist"), "|", a.get("duration_in_ms"))
            except Exception as exc:
                print(f"{kind} {q}: not available: {exc}")
        return
    if args.command == "discover":
        import publish
        ig, tok, ver = _ig(cfg)
        out = [publish.discover(ig, tok, u.strip(), ver) for u in (args.users or "").split(",") if u.strip()]
        os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
        with open(os.path.join(HERE, "out", "discover.json"), "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        for a in out:   # short summary only; the detail goes in the run's artifact
            print(a.get("username"), a.get("followers_count"), a.get("media_count"), a.get("error", ""))
        return
    if args.command == "reeltest":
        cmd_reeltest(cfg, args.card or "plan/2026-12-14/2026-12-17-subah.jpg", args.bank_id)
        return
    if args.command == "oneoff":
        cmd_oneoff(cfg, day, args.bank_id)
        return
    if args.command == "post":
        if not args.slot:
            sys.exit("post needs --slot")
        cmd_post(cfg, day, args.slot)
        return
    if args.command == "check":
        import publish
        token = os.environ.get("IG_ACCESS_TOKEN")
        if not token:
            sys.exit("IG_ACCESS_TOKEN secret is missing.")
        ok, msg = publish.check((os.environ.get("IG_USER_ID") or cfg.get("ig_user_id")), token, cfg["instagram_api_version"])
        if not ok:
            sys.exit(msg)
        print(msg)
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
