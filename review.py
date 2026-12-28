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


# ---------- weekly batch: one issue, one 'approved' label for the whole week ----------
import re

DAY_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
LINE_RE = re.compile(r"^- \[( |x|X)\] `(\d{4}-\d{2}-\d{2} \w+)`", re.M)


def week_title(monday):
    return f"Posts for week of {monday.isoformat()}"


def key(rec):
    return f"{rec['date']} {rec['slot']}"


def week_body(monday, records, base_url):
    import datetime as dt
    end = monday + dt.timedelta(days=6)
    out = [f"**{len(records)} posts, {monday:%d %b} to {end:%d %b}.** Nothing goes out until you add the label "
           "`approved` to this issue. One label approves the whole week.",
           "",
           "- To skip one post, untick its line below. You can do that any time before its slot.",
           "- To stop everything left this week, remove the label or close the issue.",
           "- Weather and mandi cards use live data, so they are built on the day. Your approval covers them "
           "too. A mandi card is skipped if there are too few fresh rates or they haven't changed.",
           "- Lines marked **HEALTH TIP** are health advice, so read every line. Lines marked **CHECK** have a fact I could "
           "not fully confirm.",
           "", "### The week", ""]
    for r in records:
        import datetime as dt
        d = dt.date.fromisoformat(r["date"])
        flag = ""
        if r.get("category") == "sehat":
            flag += " · **HEALTH TIP**"
        if r.get("check") and r.get("category") != "sehat":
            flag += " · **CHECK**"
        out.append(f"- [x] `{key(r)}` {DAY_EN[d.weekday()]} {d.day} {d:%b}, {r['time']} · {r['title']}{flag}")
    out += ["", "### The cards", ""]
    for r in records:
        if r["kind"] != "bank":
            continue
        note = f"\n\n> {r['check']}" if r.get("check") else ""
        out.append(f"**`{key(r)}`** {r['title']}{note}\n\n<img src=\"{base_url}/{r['image_path']}\" width=\"360\">\n\n"
                   f"<details><summary>Caption</summary>\n\n```\n{r['caption']}\n```\n</details>\n")
    return "\n".join(out)


def open_week_issue(monday, records, base_url):
    r = requests.post(f"{API}/repos/{_repo()}/issues", headers=_h(), timeout=30,
                      json={"title": week_title(monday), "body": week_body(monday, records, base_url),
                            "labels": ["post"]})
    r.raise_for_status()
    return r.json()["number"]


def add_label(number, name):
    requests.post(f"{API}/repos/{_repo()}/issues/{number}/labels", headers=_h(), timeout=30,
                  json={"labels": [name]}).raise_for_status()


def find_week_issue(monday):
    r = requests.get(f"{API}/repos/{_repo()}/issues", headers=_h(), timeout=30,
                     params={"labels": "post", "state": "open", "per_page": 50})
    r.raise_for_status()
    return next((i for i in r.json() if i["title"] == week_title(monday)), None)


def ticked(issue, k):
    for mark, kk in LINE_RE.findall(issue.get("body") or ""):
        if kk == k:
            return mark.lower() == "x"
    return False  # line removed means skip


def comment(number, text):
    requests.post(f"{API}/repos/{_repo()}/issues/{number}/comments", headers=_h(), timeout=30,
                  json={"body": text}).raise_for_status()
