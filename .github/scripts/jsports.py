"""Read live TV listings from the J SPORTS Dodgers schedule in Japan time."""

import re
import unicodedata
from datetime import datetime, timedelta
from html.parser import HTMLParser


_WHEN = re.compile(r"(\d{1,2})月(\d{1,2})日\(([月火水木金土日])\)(午前|午後|深夜)(\d{1,2}):(\d{2})[~〜]?")
_NAMES = {"ブリュワーズ": "ブルワーズ", "エンジェルス": "エンゼルス"}
_LABELS = {"mod-game-accordion__meta": "kind", "mod-game-accordion__text": "start",
           "mod-battle-card__text": "team"}


def _listing(month, fields):
    if fields["kind"] != ["生放送"] or len(fields["start"]) != 1:
        return None
    teams = fields["team"]
    if len(teams) != 2 or teams.count("ドジャース") != 1:
        return None
    opponent = teams[1] if teams[0] == "ドジャース" else teams[0]
    if not re.fullmatch(r"[ァ-ヺー・]{2,24}", opponent):
        return None
    # The hidden data-date field may be two hours later than the start.
    match = _WHEN.fullmatch(fields["start"][0])
    if not match or not re.fullmatch(r"[0-9]{6}", month):
        return None
    m, d, weekday, period, h, minute = match.groups()
    hour = int(h)
    if int(m) != int(month[4:]) or hour > 12:
        return None
    if period == "深夜" and 5 < hour < 12:
        return None
    hour = hour % 12 + (12 if period == "午後" else 0)
    try:
        start = datetime(int(month[:4]), int(m), int(d), hour, int(minute))
        if "月火水木金土日"[start.weekday()] != weekday:
            return None
        # Deep-night listings belong to the previous broadcasting day.
        if period == "深夜":
            start += timedelta(days=1)
    except (ValueError, OverflowError):
        return None
    return {"date": start.date().isoformat(), "time": start.strftime("%H:%M"),
            "opponent": _NAMES.get(opponent, opponent)}


class _Schedule(HTMLParser):
    def __init__(self):
        super().__init__()
        self.months = []
        self.fields = None
        self.spans = []
        self.listings = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section":
            self.months.append(attrs.get("data-month") or "")
        elif tag == "button" and self.months:
            self.spans.clear()
            self.fields = {"kind": [], "start": [], "team": []}
        elif tag == "span" and self.fields is not None:
            classes = (attrs.get("class") or "").split()
            key = next((_LABELS[c] for c in classes if c in _LABELS), None)
            self.spans.append((key, []))

    def handle_data(self, data):
        for key, parts in self.spans:
            if key:
                parts.append(data)

    def handle_endtag(self, tag):
        if tag == "section" and self.months:
            self.months.pop()
            self.fields = None
            self.spans.clear()
        elif tag == "span" and self.spans:
            key, parts = self.spans.pop()
            if key:
                label = unicodedata.normalize("NFKC", "".join(parts))
                self.fields[key].append("".join(label.split()))
        elif tag == "button" and self.fields is not None:
            item = _listing(self.months[-1], self.fields)
            if item:
                self.listings[(item["date"], item["time"], item["opponent"])] = item
            self.fields = None
            self.spans.clear()


def parse_jsports(html: str) -> list[dict]:
    parser = _Schedule()
    parser.feed(html)
    parser.close()
    return [parser.listings[key] for key in sorted(parser.listings)]
