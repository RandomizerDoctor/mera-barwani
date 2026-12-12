"""Review queue on GitHub Issues: one issue per post. Add the label 'approved' (two taps in the
GitHub app) and the evening job publishes it. Uses the workflow's built-in GITHUB_TOKEN."""
import os
import requests

API = "https://api.github.com"


def _h():
    return {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}


def _repo():
    return os.environ["GITHUB_REPOSITORY"]


def title_for(day):
    return f"Post for {day.isoformat()}"


def open_issue(day, image_url, caption, auto):
    labels = ["post"] + (["approved"] if auto else [])
    body = (f"![post]({image_url})\n\n**Caption**\n\n```\n{caption}\n```\n\n"
            + ("Auto-approved data post. Close this issue to stop it." if auto
               else "Add the label `approved` to publish this evening. Close the issue to skip it."))
    r = requests.post(f"{API}/repos/{_repo()}/issues", headers=_h(), timeout=30,
                      json={"title": title_for(day), "body": body, "labels": labels})
    r.raise_for_status()
    return r.json()["number"]


def find_issue(day):
    r = requests.get(f"{API}/repos/{_repo()}/issues", headers=_h(), timeout=30,
                     params={"labels": "post", "state": "open", "per_page": 50})
    r.raise_for_status()
    for issue in r.json():
        if issue["title"] == title_for(day):
            return issue
    return None


def is_approved(issue):
    return any(l["name"] == "approved" for l in issue["labels"])


def close_with_comment(number, text):
    requests.post(f"{API}/repos/{_repo()}/issues/{number}/comments", headers=_h(), timeout=30,
                  json={"body": text}).raise_for_status()
    requests.patch(f"{API}/repos/{_repo()}/issues/{number}", headers=_h(), timeout=30,
                   json={"state": "closed"}).raise_for_status()
