"""Publish to Instagram: create a media container from a public image URL, wait until it is
ready, then publish it. Docs: Meta developers > Instagram Platform > Content Publishing.

Two kinds of token work:
  - "IG..." tokens (API setup with Instagram login) talk to graph.instagram.com and can look up
    their own user id.
  - "EAA..." tokens (API setup with Unified login / Facebook login, including system-user tokens
    that never expire) talk to graph.facebook.com and need IG_USER_ID set."""
import time
import requests

IG_BASE = "https://graph.instagram.com"
FB_BASE = "https://graph.facebook.com"


def clean(token):
    """Drop spaces and line breaks that come along when a token is pasted."""
    return "".join((token or "").split())


def base_for(token):
    return IG_BASE if clean(token).startswith("IG") else FB_BASE


def my_user_id(token, version="v23.0"):
    """Look up the Instagram user id that an IG token belongs to. EAA tokens can't do this."""
    if base_for(token) == FB_BASE:
        raise RuntimeError("This token starts with EAA, so set the IG_USER_ID secret "
                           "(the number shown under mera.barwani on the Meta app page).")
    r = requests.get(f"{IG_BASE}/{version}/me", timeout=30,
                     params={"fields": "user_id,username", "access_token": clean(token)})
    r.raise_for_status()
    return r.json()["user_id"]


def check(ig_user_id, token, version="v23.0"):
    """Read-only call that proves the token works. Returns (ok, message)."""
    token = clean(token)
    if base_for(token) == IG_BASE:
        r = requests.get(f"{IG_BASE}/{version}/me", timeout=30,
                         params={"fields": "user_id,username,account_type", "access_token": token})
    else:
        if not ig_user_id:
            return False, ("Token starts with EAA (Unified/Facebook login), so IG_USER_ID is needed. "
                           "Add it as a repository secret.")
        r = requests.get(f"{FB_BASE}/{version}/{ig_user_id}", timeout=30,
                         params={"fields": "id,username", "access_token": token})
    body = r.json()
    if r.status_code != 200:
        return False, f"Token check failed: {body.get('error', {}).get('message', body)}"
    kind = "Instagram login" if base_for(token) == IG_BASE else "Unified/Facebook login"
    return True, f"Token works for @{body.get('username')} ({kind} token). Nothing was posted."


def publish_image(ig_user_id, token, image_url, caption, version="v23.0"):
    token = clean(token)
    BASE = base_for(token)
    ig_user_id = ig_user_id or my_user_id(token, version)
    r = requests.post(f"{BASE}/{version}/{ig_user_id}/media", timeout=60,
                      data={"image_url": image_url, "caption": caption, "access_token": token})
    if r.status_code != 200:
        raise RuntimeError(f"Instagram refused the image: {r.text[:500]}")
    container = r.json()["id"]
    for _ in range(20):
        s = requests.get(f"{BASE}/{version}/{container}", timeout=30,
                         params={"fields": "status_code", "access_token": token}).json()
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram rejected the image: {s}")
        time.sleep(6)
    r = requests.post(f"{BASE}/{version}/{ig_user_id}/media_publish", timeout=60,
                      data={"creation_id": container, "access_token": token})
    if r.status_code != 200:
        raise RuntimeError(f"Instagram refused to publish: {r.text[:500]}")
    return r.json()["id"]


def reel_container(ig_user_id, token, video_url, caption, version="v23.0", location_id=None):
    """Upload a Reel and wait until Instagram has processed it. Returns the container id.
    Nothing is public until publish_container() is called on it."""
    token = clean(token)
    BASE = base_for(token)
    ig_user_id = ig_user_id or my_user_id(token, version)
    data = {"media_type": "REELS", "video_url": video_url, "caption": caption,
            "share_to_feed": "true", "thumb_offset": "1000", "access_token": token}
    if location_id:
        data["location_id"] = location_id
    r = requests.post(f"{BASE}/{version}/{ig_user_id}/media", timeout=60, data=data)
    if r.status_code != 200:
        raise RuntimeError(f"Instagram refused the reel: {r.text[:500]}")
    container = r.json()["id"]
    for _ in range(40):                       # video takes longer than a picture; up to ~6 min
        s = requests.get(f"{BASE}/{version}/{container}", timeout=30,
                         params={"fields": "status_code,status", "access_token": token}).json()
        if s.get("status_code") == "FINISHED":
            return container
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the reel: {s}")
        time.sleep(9)
    raise RuntimeError("Instagram was still processing the reel after 6 minutes")


def publish_container(ig_user_id, token, container, version="v23.0"):
    token = clean(token)
    BASE = base_for(token)
    ig_user_id = ig_user_id or my_user_id(token, version)
    r = requests.post(f"{BASE}/{version}/{ig_user_id}/media_publish", timeout=60,
                      data={"creation_id": container, "access_token": token})
    if r.status_code != 200:
        raise RuntimeError(f"Instagram refused to publish: {r.text[:500]}")
    return r.json()["id"]


def permalink(media_id, token, version="v23.0"):
    token = clean(token)
    r = requests.get(f"{base_for(token)}/{version}/{media_id}", timeout=30,
                     params={"fields": "permalink", "access_token": token})
    return r.json().get("permalink")


def wait_for_public(url, tries=20):
    """GitHub Pages takes a minute or two to serve a newly pushed file."""
    for _ in range(tries):
        if requests.head(url, timeout=20).status_code == 200:
            return True
        time.sleep(15)
    return False


def discover(ig_user_id, token, username, version="v23.0", n=30):
    """Read-only look at another public business/creator account (Instagram business discovery):
    followers, post count and its recent posts' type, likes and comments. Changes nothing."""
    token = clean(token)
    fields = (f"business_discovery.username({username}){{username,name,followers_count,media_count,"
              f"media.limit({n}){{media_type,media_product_type,like_count,comments_count,timestamp,caption}}}}")
    r = requests.get(f"{base_for(token)}/{version}/{ig_user_id}", timeout=60,
                     params={"fields": fields, "access_token": token})
    body = r.json()
    if r.status_code != 200:
        return {"username": username, "error": body.get("error", {}).get("message", str(body))[:160]}
    return body["business_discovery"]


def trending_audio(ig_user_id, token, version="v23.0", query=None, kind="music"):
    """Read-only: audio that Instagram allows third-party apps to attach to Reels (trending when
    no query). Returns a list of dicts with audio_id, title, display_artist, duration_in_ms."""
    token = clean(token)
    params = {"audio_type": kind, "user_id": ig_user_id, "access_token": token}
    if query:
        params["search_query"] = query
    r = requests.get(f"{FB_BASE}/{version}/ig_audio", params=params, timeout=60)
    body = r.json()
    if r.status_code != 200:
        raise RuntimeError(body.get("error", {}).get("message", str(body))[:200])
    return body.get("data", [])
