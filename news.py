"""Headlines from news feeds (no key), and web research with Gemini."""
import json, urllib.error, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

FEEDS = {"australia": ("ABC News", "https://www.abc.net.au/news/feed/45910/rss.xml"),
         "world": ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml")}

def parse_feed(data, count=5):
    items = []
    for item in ET.fromstring(data).iter("item"):
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        try:
            when = parsedate_to_datetime(item.findtext("pubDate")).astimezone().strftime("%a %I:%M %p")
        except (TypeError, ValueError):
            when = ""
        items.append((title, (item.findtext("link") or "").strip(), when))
        if len(items) == count:
            break
    return items

def headlines(region="australia"):
    wanted = [region] if region in FEEDS else list(FEEDS)
    out = []
    for key in wanted:
        source, url = FEEDS[key]
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "SimbaMascot/1.0"})
            with urllib.request.urlopen(request, timeout=20) as r:
                items = parse_feed(r.read(2_000_000), 5 if len(wanted) == 1 else 3)
        except Exception as e:
            out.append(f"Sorry, I couldn't get {source}: {type(e).__name__}.")
            continue
        out.append(f"{source} headlines:")
        out += [f"{n}. {title} ({when})\n   {link}" for n, (title, link, when) in enumerate(items, 1)]
    return "\n".join(out)

def research(question, cfg):
    """Ask Gemini to search Google. Uses the Gemini key saved under Brains."""
    from simba.core.dictation import find_brain
    key = find_brain(cfg, "generativelanguage.googleapis.com")["key"]
    model = cfg.get("search_model") or "gemini-2.5-flash-lite"
    body = {"contents": [{"parts": [{"text": "Search the web and answer briefly, with dates: " + question}]}],
            "tools": [{"google_search": {}}]}
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(request, timeout=90) as r:
            candidate = json.load(r)["candidates"][0]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"error {e.code}: {e.read().decode(errors='replace')[:200]}") from None
    text = "".join(p.get("text", "") for p in candidate.get("content", {}).get("parts", [])).strip()
    chunks = candidate.get("groundingMetadata", {}).get("groundingChunks", [])
    links = [f"- {c['web'].get('title', 'source')}: {c['web']['uri']}" for c in chunks[:5] if "web" in c]
    if not links:
        return (text or "I found nothing.") + "\n(No web sources came back, so check this.)"
    return text + "\nSources:\n" + "\n".join(links)
