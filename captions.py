"""Writes the Hindi caption. Claude only rephrases facts already on the card; any number it adds
that is not on the card makes us fall back to a plain caption built by code."""
import json
import os
import re

HASHTAGS = {"mandi": "#मंडी_भाव #बड़वानी #Barwani #किसान", "mausam": "#मौसम #बड़वानी #Barwani",
            "itihas": "#इतिहास #बड़वानी #Barwani #निमाड़", "sehat": "#सेहत #डॉक्टर_की_सलाह #बड़वानी",
            "jagah": "#घूमने_की_जगह #बड़वानी #Barwani #MPTourism", "tyohar": "#त्योहार #बड़वानी #Barwani",
            "quiz": "#बड़वानी_GK #Barwani #क्विज़", "jankari": "#काम_की_बात #बड़वानी #Barwani",
            "sach": "#सच_या_झूठ #सेहत #बड़वानी", "yojana": "#सरकारी_योजना #काम_की_बात #बड़वानी",
            "aankde": "#बड़वानी_आँकड़े #Barwani", "poll": "#आप_बताओ #बड़वानी #Barwani",
            "video": "#बड़वानी_की_झलक #Barwani #Reels"}

# added to every post so people around Barwani find the page
LOCAL_TAGS = ["#बड़वानी", "#Barwani", "#BarwaniMP", "#निमाड़", "#Nimar", "#Sendhwa", "#MadhyaPradesh"]

SYSTEM = (
    "You write short Instagram captions in simple Hindi (Devanagari) for a local information page "
    "about Barwani district, Madhya Pradesh. Use only the facts given. Never add a number, date, name, "
    "place or claim that is not in the facts. No politics, no religion or caste commentary, no criticism "
    "of anyone, no medical diagnosis or medicine names. 2 to 4 short lines, then a one-line question "
    "inviting comments. No hashtags (they are added separately)."
)


def plain_caption(post):
    lines = [post["title"]] + ([post["subtitle"]] if post.get("subtitle") else [])
    if post["layout"] == "table":
        lines += [f"{a}: {b}" for a, b in post["rows"]]
    elif post["layout"] == "quiz":
        lines += [post["question"]] + [f"{l}) {o}" for l, o in zip("ABCD", post["items"])]
    else:
        lines += post["items"]
    return "\n".join(lines)


def _numbers(text):
    return set(re.findall(r"\d+", text.replace(",", "")))


def claude_caption(post, model):
    import anthropic  # imported here so the engine runs without it in plain mode

    facts = json.dumps(post["facts"], ensure_ascii=False)
    client = anthropic.Anthropic()
    resp = client.beta.messages.create(
        model=model,
        max_tokens=2000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={
            "effort": "low",
            "format": {"type": "json_schema", "schema": {
                "type": "object", "properties": {"caption": {"type": "string"}},
                "required": ["caption"], "additionalProperties": False}},
        },
        system=SYSTEM,
        messages=[{"role": "user", "content": f"Category: {post['category']}\nFacts: {facts}"}],
    )
    if resp.stop_reason != "end_turn":
        return None
    text = next((b.text for b in resp.content if b.type == "text"), None)
    return json.loads(text)["caption"] if text else None


def caption(post, model):
    cap = None
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            cap = claude_caption(post, model)
        except Exception as exc:  # caption is cosmetic; never block a post on it
            print(f"Claude caption failed, using plain caption: {exc}")
    allowed = _numbers(json.dumps(post["facts"], ensure_ascii=False))
    if not cap or not _numbers(cap) <= allowed:
        cap = plain_caption(post)
    if post.get("answer"):  # the answer sits below the fold of the caption
        cap += f"\n\nजवाब कमेंट में लिखें, फिर नीचे देखें\n.\n.\n.\nसही जवाब: {post['answer']}"
    if post["category"] == "poll":
        cap += "\n\nअपना जवाब कमेंट में लिखें। दोस्तों को टैग करें!"
    if post["category"] in ("sehat", "sach"):
        sig = f"\n\n{post['signature']}" if post.get("signature") else "\n"
        cap += f"{sig}\nयह सामान्य जानकारी है। तबीयत ज़्यादा खराब हो तो नज़दीकी अस्पताल जाएँ।"
    credit = f"\n\nस्रोत: {post['source']}" if post.get("source") else ""
    tags = HASHTAGS[post["category"]].split()
    tags += [t for t in LOCAL_TAGS if t not in tags]
    return f"{cap}{credit}\n\n{' '.join(tags)}"
