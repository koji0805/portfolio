"""Refresh Japan-only listings. Keep only the fixture, broadcaster IDs and source URL."""
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

from jsports import parse_jsports

JST = timezone(timedelta(hours=9))
JSPORTS = "https://www.jsports.co.jp/baseball/mlb/dodgers-schedule/"
LEMINO = "https://lemino.docomo.ne.jp/leminonews/articles/"
NAMES = {
    "エンゼルス":108, "エンジェルス":108, "ダイヤモンドバックス":109, "ダイアモンドバックス":109,
    "オリオールズ":110, "レッドソックス":111, "カブス":112, "レッズ":113, "ガーディアンズ":114,
    "ロッキーズ":115, "タイガース":116, "アストロズ":117, "ロイヤルズ":118, "ナショナルズ":120,
    "メッツ":121, "アスレチックス":133, "パイレーツ":134, "パドレス":135, "マリナーズ":136,
    "ジャイアンツ":137, "カージナルス":138, "レイズ":139, "レンジャーズ":140, "ブルージェイズ":141,
    "ツインズ":142, "フィリーズ":143, "ブレーブス":144, "ホワイトソックス":145, "マーリンズ":146,
    "ヤンキース":147, "ブルワーズ":158, "ブリュワーズ":158,
}


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cells = []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cells = []
        elif tag == "td":
            self.cell = []
        elif tag in ("br","p","li") and self.cell is not None:
            self.cell.append("\n")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.cells.append(unicodedata.normalize("NFKC","".join(self.cell)).strip())
            self.cell = None
        elif tag == "tr" and len(self.cells) == 3:
            self.rows.append(self.cells)


def providers(text):
    # A listing on SPOTV NOW or Lemino alone never implies Prime Video.
    result = []
    for line in text.splitlines():
        line = re.sub(r"[\s・●]", "", line).upper()
        if re.search("未定|調整中|または|見逃し|録画|ハイライト|中止|対象外|なし|配信せず|再放送|再配信|ありません|できません|非対応|配信しない|放送しない|除く|未確認",line):
            continue
        if "NHK総合" in line:
            result.append("nhkg")
        if "NHKBSプレミアム4K" in line or "NHKBSP4K" in line:
            result.append("nhk4k")
        elif "NHKBS" in line:
            result.append("nhkbs")
        match = re.search(r"JSPORTS([1-4]?)",line)
        if match:
            result.append("js"+match[1])
        prime = "PRIMEVIDEO" in line or "プライムビデオ" in line
        if prime:
            result.append("prime")
        if "LEMINO" in line:
            result.append("leminoPack" if "パック" in line else "leminoPremium" if "プレミアム" in line else "lemino")
        if "SPOTVNOW" in line and not prime and "LEMINO" not in line:
            result.append("spotv")
        if "MLB.TV" in line:
            result.append("mlbtv")
    return list(dict.fromkeys(result))


def parse_lemino(html, year, month):
    parser = Tables()
    parser.feed(html)
    result = []
    for when, card, platforms in parser.rows:
        when = re.sub(r"\s+", "", when)
        match = re.fullmatch(r"(\d{1,2})/(\d{1,2})\(([月火水木金土日])\)(\d{1,2}):(\d{2})", when)
        if not match or "ドジャース" not in card:
            continue
        m, d, day, hour, minute = match.groups()
        try:
            time = datetime(year,int(m),int(d),int(hour),int(minute),tzinfo=JST)
        except ValueError:
            continue
        if (month and time.month != month) or "月火水木金土日"[time.weekday()] != day:
            continue
        opponents = {code for name, code in NAMES.items() if name in card}
        services = providers(platforms)
        if len(opponents) == 1 and services:
            result.append([time.date().isoformat(),time.strftime("%H:%M"),opponents.pop(),services])
    return result


def parse_tv(html):
    return [[row["date"],row["time"],NAMES[row["opponent"]],["js"]]
            for row in parse_jsports(html) if row["opponent"] in NAMES]


def monthly(year, month):
    return LEMINO+f"mlb-los-angeles-dodgers-schedule-{year}{month:02d}"


def postseason(year, stage):
    return LEMINO+f"mlb-{stage}-series-{year}-schedule-broadcast"


def targets(now):
    yield JSPORTS, None
    for dt in (now, now.replace(day=1)+timedelta(days=32)):
        if 2 <= dt.month <= 11:
            yield monthly(dt.year, dt.month), dt.month
    if now.month in (9,10,11):
        for stage in ("division","league-championship"):
            yield postseason(now.year, stage), None


def get_html(url):
    with urlopen(Request(url,headers={"User-Agent":"OhtaniReport/1.0 (+https://koji0805.github.io/portfolio/)"}),timeout=14) as response:
        if urlsplit(response.geturl())[:2] != urlsplit(url)[:2]:
            raise ValueError("Unexpected source")
        raw = response.read(3_000_001)
    if len(raw) > 3_000_000:
        raise ValueError("Listing too large")
    return raw.decode("utf-8")


def refresh(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    now = datetime.now(JST)
    stamp = now.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
    sources = {s["url"]:s for s in data["sources"]}
    successes = 0
    for url, month in targets(now):
        try:
            content = get_html(url)
            tv = url == JSPORTS
            rows = parse_tv(content) if tv else parse_lemino(content, now.year, month)
            if not rows:
                raise ValueError("No dated listings")
        except HTTPError as err:
            if err.code != 404:
                print(f"::warning::Broadcast listings {url} HTTP {err.code}")
            continue
        except Exception as err:
            print(f"::warning::Broadcast listings {url} {type(err).__name__}")
            continue
        # Preserve earlier seasons when the station rolls over its schedule.
        if tv:
            years = {r[0][:4] for r in rows}
            rows.extend(r for r in sources.get(url,{}).get("rows",[]) if r[0][:4] not in years)
        sources[url] = dict(kind="jsports" if tv else "lemino", url=url, checked=stamp, rows=rows)
        successes += 1
        print(f"{url} {len(rows)} listings")
    if not successes:
        print("::warning::No new lists available. Keeping previous broadcast data.")
        return
    payload = json.dumps({"updated":stamp, "sources":list(sources.values())},ensure_ascii=False,separators=(",",":"))
    tmp = path.with_suffix(".tmp")
    tmp.write_text(payload+"\n",encoding="utf-8")
    tmp.replace(path)


if __name__ == "__main__":
    refresh(Path(sys.argv[1]))
