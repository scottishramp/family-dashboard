#!/usr/bin/env python3
"""Fetch today's YouVersion Verse of the Day and write votd.json.

Needs env YOUVERSION_APP_KEY. On any failure it exits non-zero WITHOUT touching
votd.json, so the dashboard keeps showing the last good verse.
"""
import json, os, sys, urllib.request, urllib.parse
from datetime import datetime
from zoneinfo import ZoneInfo

API = "https://api.youversion.com/v1"
VERSIONS = [111, 3034]  # NIV 2011, then Berean Standard Bible as a fallback
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "votd.json")


def get(path, key, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"X-YVP-App-Key": key, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    key = os.environ.get("YOUVERSION_APP_KEY", "").strip()
    if not key:
        sys.exit("YOUVERSION_APP_KEY not set")
    now = datetime.now(ZoneInfo("America/Chicago"))
    day = now.timetuple().tm_yday
    votd = get("/verse-of-the-days/%d" % day, key)
    passage_id = votd["passage_id"]
    last_err = None
    for vid in VERSIONS:
        try:
            p = get("/bibles/%d/passages/%s" % (vid, passage_id), key, {"format": "text"})
            meta = get("/bibles/%d" % vid, key)
            text = " ".join(p["content"].split())
            if not text:
                raise ValueError("empty passage text")
            copyright_ = " ".join((meta.get("copyright") or meta.get("promotional_content") or "").split())
            out = {
                "date": now.strftime("%Y-%m-%d"),
                "day_of_year": day,
                "passage_id": passage_id,
                "reference": p.get("reference") or passage_id,
                "text": text,
                "version": {
                    "id": vid,
                    "abbreviation": meta.get("localized_abbreviation") or meta.get("abbreviation"),
                    "title": meta.get("localized_title") or meta.get("title"),
                },
                "copyright": copyright_,
                "url": "https://www.bible.com/verse-of-the-day",
                "source": "YouVersion Platform API",
            }
            if not out["version"]["abbreviation"] or not out["copyright"]:
                raise ValueError("missing version/copyright attribution")
            new = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
            try:
                old = open(OUT, encoding="utf-8").read()
            except FileNotFoundError:
                old = ""
            if old != new:
                with open(OUT, "w", encoding="utf-8") as f:
                    f.write(new)
            print("votd %s %s (%s)" % (out["date"], out["reference"], out["version"]["abbreviation"]))
            return
        except Exception as e:  # try next version
            last_err = e
            print("version %s failed: %s" % (vid, type(e).__name__), file=sys.stderr)
    sys.exit("all versions failed: %s" % type(last_err).__name__)


main()
