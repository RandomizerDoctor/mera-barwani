"""Drafts content-bank items with Claude + web search. Every draft lands with approved=false;
nothing is posted until a person checks it and sets approved=true.

  python build_bank.py jagah 10      # 10 places
  python build_bank.py sehat 15      # 15 health tips (Dr Vishal must approve each one)
"""
import json
import os
import sys

import anthropic

BANK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bank")
BRIEFS = {
    "jagah": "places to visit in Barwani district (ghats, temples, forts, waterfalls, dams, viewpoints)",
    "itihas": "people and events from Barwani district's history",
    "tyohar": "festivals, fairs and annual events in Barwani district; include an exact ISO 'date' for the next occurrence only if an official source gives it",
    "quiz": "general-knowledge questions about Barwani district, each with 4 options in 'items' and the correct one in 'answer'",
    "sehat": "simple seasonal health tips for rural and small-town families in western Madhya Pradesh; general advice only, no medicine names or doses",
}
SYSTEM = (
    "You draft posts in simple Hindi (Devanagari) for a local information Instagram page about Barwani "
    "district, Madhya Pradesh. Use web search and include only facts you found in a reliable source; "
    "name that source in 'source'. No politics, religion or caste commentary, crime, or criticism of anyone. "
    "Each item: 3 to 5 lines of at most 14 words each."
)


def draft(category, count):
    client = anthropic.Anthropic()
    existing = json.load(open(os.path.join(BANK, f"{category}.json"), encoding="utf-8"))
    taken = ", ".join(i["title"] for i in existing) or "none"
    messages = [{"role": "user", "content": (
        f"Draft {count} items about {BRIEFS[category]}. Skip these existing titles: {taken}.\n"
        "Reply with only a JSON array. Each element: {\"id\": short-latin-slug, \"title\": str, "
        "\"subtitle\": str or null, \"items\": [str], \"closing\": str or null, \"source\": str, "
        "\"source_url\": str, \"answer\": str or null, \"date\": str or null}")}]
    while True:
        resp = client.beta.messages.create(
            model="claude-opus-5-5", max_tokens=16000, system=SYSTEM, messages=messages,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "high"},
            tools=[{"type": "web_search_20260318", "name": "web_search", "max_uses": 15}],
        )
        if resp.stop_reason == "pause_turn":
            messages = messages + [{"role": "assistant", "content": resp.content}]
            continue
        break
    if resp.stop_reason == "refusal":
        sys.exit("Claude declined this request.")
    text = "".join(b.text for b in resp.content if b.type == "text")
    items = json.loads(text[text.index("["): text.rindex("]") + 1])
    for it in items:
        it.update({"category": category, "approved": False, "used_on": None})
    existing += items
    with open(os.path.join(BANK, f"{category}.json"), "w", encoding="utf-8") as fh:
        json.dump(existing, fh, ensure_ascii=False, indent=2)
    print(f"Added {len(items)} drafts to bank/{category}.json (approved=false).")


if __name__ == "__main__":
    draft(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 5)
