"""Instagram API with Instagram Login: create a media container from a public image URL, wait
until it is ready, then publish it. Docs: Meta developers > Instagram Platform > Content Publishing."""
import time
import requests

BASE = "https://graph.instagram.com"


def my_user_id(token, version="v23.0"):
    """Look up the Instagram user id that the token belongs to, so it needs no secret of its own."""
    r = requests.get(f"{BASE}/{version}/me", timeout=30,
                     params={"fields": "user_id,username", "access_token": token})
    r.raise_for_status()
    return r.json()["user_id"]


def publish_image(ig_user_id, token, image_url, caption, version="v23.0"):
    ig_user_id = ig_user_id or my_user_id(token, version)
    r = requests.post(f"{BASE}/{version}/{ig_user_id}/media", timeout=60,
                      data={"image_url": image_url, "caption": caption, "access_token": token})
    r.raise_for_status()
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
    r.raise_for_status()
    return r.json()["id"]


def wait_for_public(url, tries=20):
    """GitHub Pages takes a minute or two to serve a newly pushed file."""
    for _ in range(tries):
        if requests.head(url, timeout=20).status_code == 200:
            return True
        time.sleep(15)
    return False
