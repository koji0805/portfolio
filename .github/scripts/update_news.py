"""Collect Ohtani headlines and publication dates without fetching any article bodies."""
import gzip
import html
import io
import json
import os
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

UTC = timezone.utc
JST = timezone(timedelta(hours=9))
QUERY = quote("大谷翔平")
WP = f"/wp-json/wp/v2/posts?search={QUERY}&per_page=12&_fields=title,link,date_gmt"
SOURCES = {
    "ベースボールチャンネル": f"https://www.baseballchannel.jp/tag/{QUERY}/feed/",
    "THE ANSWER": "https://the-ans.jp/tag/shohei-ohtani/feed/",
    "Full-Count": f"https://full-count.jp/feed/?s={QUERY}",
    "ベースボールキング": "https://baseballking.jp" + WP,
    "CoCoKARAnext": "https://cocokara-next.com" + WP,
}
LIMIT = 4 * 1024 * 1024


def timestamp(dt):
    return dt.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def category(title):
    if re.search("先発登板|先発投手|奪三振|防御率|投球|投手|投げ|登板|サイ・?ヤング", title):
        return "投手"
    if re.search(r"本塁打|打撃|打率|打席|打者|打点|安打|スラッガー|アーチ|ホームラン|\d+号|弾|HR", title):
        return "打者"
    if re.search("試合|勝利|敗戦|開幕|スタメン|出場|ドジャース戦|ポストシーズン|ワールドシリーズ", title):
        return "試合"
    return "その他"


def download(url):
    request = Request(url, headers={"User-Agent": "OhtaniReport/1.0 (+https://koji0805.github.io/portfolio/)"})
    with urlopen(request, timeout=15) as response:
        if urlsplit(response.geturl())[:2] != urlsplit(url)[:2]:
            raise ValueError("unexpected feed origin")
        data = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("oversized response")
    if data.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as body:
            data = body.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("oversized feed")
    return data


def read_articles(source, data, now):
    feed = SOURCES[source]
    origin = urlsplit(feed)
    wordpress = feed.endswith(WP)
    if wordpress:
        rows = json.loads(data)
        if not isinstance(rows, list):
            raise ValueError("invalid WordPress response")
    else:
        if b"<!DOCTYPE" in data.upper():
            raise ValueError("unexpected document type")
        rows = ET.fromstring(data).findall("channel/item")
    articles = []
    parsed = 0
    for row in rows:
        try:
            if wordpress:
                raw = row["title"]["rendered"]
                url = row["link"]
                date = datetime.fromisoformat(row["date_gmt"]).replace(tzinfo=UTC)
            else:
                raw = row.findtext("title")
                url = row.findtext("link")
                date = parsedate_to_datetime(row.findtext("pubDate"))
            if not raw or not url or date.tzinfo is None or date > now:
                continue
            link = urlsplit(url)
            if link[:2] != origin[:2] or not link.path.strip("/") or re.search(r"[\s\\\x00-\x1f]", url):
                continue
            title = " ".join(html.unescape(re.sub(r"<[^>]*>", "", raw)).split())
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            continue
        parsed += 1
        if not title or ("大谷" not in title and "/mlb/shohei-ohtani/" not in link.path):
            continue
        # Exclude profiles of other players dubbed the next Ohtani.
        if re.search(r"(?:韓国|台湾|米国|中国|高校|令和|第2|第二)の大谷翔平|大谷翔平(?:に通じる|のような|を凌いだ|二世)", title):
            continue
        articles.append(dict(title=title, url=link._replace(fragment="").geturl(),
                             date=date.astimezone(JST).date().isoformat(), source=source,
                             category=category(title), note="", published=timestamp(date)))
    if not parsed:
        raise ValueError("no valid dated entries")
    return articles


def collect(source, now):
    for attempt in range(2):
        try:
            articles = read_articles(source, download(SOURCES[source]), now)
            print(f"{source}: {len(articles)} matching headlines")
            return articles
        except Exception as exc:
            if not attempt:
                time.sleep(3)
                continue
            print(f"::warning::{source}: {type(exc).__name__} (keeping cached items)", file=sys.stderr)
            return None


def merge(previous, batches, now):
    if not any(batch is not None for batch in batches):
        raise RuntimeError("All news feeds failed. Previous data retained.")
    cutoff = (now.astimezone(JST).date() - timedelta(days=89)).isoformat()
    current = now.astimezone(JST).date().isoformat()
    # Curated summaries and game links always take precedence over feed metadata.
    rows = {a["url"].rstrip("/"): a for batch in batches if batch for a in batch}
    pinned = {}
    for item in previous["items"]:
        key = item["url"].rstrip("/")
        if item.get("note") or item.get("gameDate") or item.get("topic"):
            pinned[key] = item
        else:
            rows.setdefault(key, item)

    def order(item):
        return item["date"], item.get("published", "")

    recent = [v for k, v in rows.items() if k not in pinned and cutoff <= v["date"] <= current]
    newest = sorted(recent, key=order, reverse=True)[:80]
    items = sorted([*pinned.values(), *newest], key=order, reverse=True)
    if not items:
        raise RuntimeError("Refusing to publish an empty feed.")
    return {"updated": timestamp(now), "items": items}


def main(target):
    previous = json.loads(target.read_text(encoding="utf-8"))
    now = datetime.now(UTC)
    with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
        batches = list(pool.map(lambda source: collect(source, now), SOURCES))
    result = merge(previous, batches, now)
    result["unavailable"] = [name for name, batch in zip(SOURCES, batches) if batch is None]
    data = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
        path = Path(temporary.name)
        try:
            temporary.write(data.encode("utf-8"))
            temporary.close()
            path.chmod(0o644)
            os.replace(path, target)
        finally:
            path.unlink(missing_ok=True)
    print(f"{len(result['items'])} articles. Latest JST date: {result['items'][0]['date']}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
