#!/usr/bin/env python3
"""Fetch today's YouVersion Verse of the Day (text + verse art) and write votd.json
and votd-image.jpg plus votd-image-N.jpg for every
English image of the passage (rotation).

Needs env YOUVERSION_APP_KEY. On any failure of the verse text it exits non-zero
WITHOUT touching votd.json, so the dashboard keeps showing the last good verse.
The verse art is best effort: if it can't be fetched, the verse is still written
and the page falls back to a text-only layout.

Probe mode (PROBE=1): print the raw API responses for the VOTD and image endpoints
(the app key is never printed) and exit without writing files.
"""
import hashlib, json, os, sys, urllib.request, urllib.parse, urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo

API = "https://api.youversion.com/v1"
VERSIONS = [111, 3034]  # NIV 2011, then Berean Standard Bible as a fallback
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(ROOT, "votd.json")
IMG = os.path.join(ROOT, "votd-image.jpg")
IMG_PUBLIC = "https://scottishramp.github.io/family-dashboard/votd-image.jpg"


def get(path, key, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"X-YVP-App-Key": key, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def short(v):
    """Truncate long opaque ids for log output."""
    s = json.dumps(v, ensure_ascii=False)
    return s


def probe(key, day):
    for label, path, params in [
        ("votd (no language_ranges)", "/verse-of-the-days/%d" % day, None),
        ("votd en", "/verse-of-the-days/%d" % day, [("language_ranges[]", "en")]),
    ]:
        try:
            d = get(path, key, params)
            print(label, "->", json.dumps(d)[:600])
        except urllib.error.HTTPError as e:
            print(label, "-> HTTP", e.code, e.read()[:200])
    try:
        d = get("/verse-of-the-days/%d" % day, key, [("language_ranges[]", "en")])
        iid = d.get("image_id")
        if iid:
            try:
                m = get("/images/" + urllib.parse.quote(iid, safe=""), key)
                print("image meta ->", json.dumps(m)[:1500])
                u = m.get("image_url")
                if u:
                    for q in ["", "?size=card"]:
                        req = urllib.request.Request(u + q, headers={"User-Agent": "family-dashboard"})
                        try:
                            with urllib.request.urlopen(req, timeout=30) as r:
                                b = r.read()
                                print("CDN", q or "(default)", r.status, r.headers.get("Content-Type"),
                                      len(b), "bytes; cache-control:", r.headers.get("Cache-Control"),
                                      "acao:", r.headers.get("Access-Control-Allow-Origin"))
                        except urllib.error.HTTPError as e:
                            print("CDN", q, "HTTP", e.code)
            except urllib.error.HTTPError as e:
                print("image meta -> HTTP", e.code, e.read()[:200])
        else:
            print("image_id is null")
    except urllib.error.HTTPError as e:
        print("votd en -> HTTP", e.code)
    # Multiple images? List all art for today's passage (en), paging, and hash each download.
    try:
        import hashlib
        v = get("/verse-of-the-days/%d" % day, key)
        pid = v["passage_id"]
        votd_hash = None
        try:
            ve = get("/verse-of-the-days/%d" % day, key, [("language_ranges[]", "en")])
            if ve.get("image_id"):
                m = get("/images/" + urllib.parse.quote(ve["image_id"], safe=""), key)
                b = urllib.request.urlopen(urllib.request.Request(m["image_url"] + "?size=card", headers={"User-Agent": "family-dashboard"}), timeout=30).read()
                votd_hash = hashlib.sha256(b).hexdigest()[:12]
        except Exception as e:
            print("votd image hash failed", type(e).__name__)
        print("votd image sha12:", votd_hash)
        token = None; n = 0; pages = 0
        while True:
            params = [("passage_id", pid), ("language_ranges[]", "en"), ("page_size", "50")]
            if token: params.append(("page_token", token))
            url = API + "/images?" + urllib.parse.urlencode(params)
            req = urllib.request.Request(url, headers={"X-YVP-App-Key": key, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                status = r.status
                body = r.read()
            pages += 1
            if status == 204 or not body:
                print("images for", pid, "-> 204 no content"); break
            d = json.loads(body)
            print("images for", pid, "page", pages, "total_size:", d.get("total_size"), "count:", len(d.get("data", [])), "next:", bool(d.get("next_page_token")))
            for it in d.get("data", []):
                n += 1
                try:
                    b = urllib.request.urlopen(urllib.request.Request(it["image_url"] + "?size=card", headers={"User-Agent": "family-dashboard"}), timeout=30).read()
                    h = hashlib.sha256(b).hexdigest()[:12]
                except Exception as e:
                    h = "err:" + type(e).__name__
                print("  #%d passage=%s lang=%s %sx%s ar=%s attr=%s sha12=%s%s" % (n, it.get("passage_id"), it.get("language_tag"), it.get("width"), it.get("height"), it.get("aspect_ratio"), it.get("attribution"), h, " (VOTD image)" if h == votd_hash else ""))
            token = d.get("next_page_token")
            if not token or pages > 10: break
        try:
            d = get("/images", key, [("passage_id", pid), ("page_size", "99")])
            print("images for", pid, "all languages: total_size", d.get("total_size"), "count", len(d.get("data", [])))
        except urllib.error.HTTPError as e:
            print("images all languages -> HTTP", e.code)
    except urllib.error.HTTPError as e:
        print("images by passage -> HTTP", e.code, e.read()[:200])
    for label, path, params in [
        ("images list", "/images", [("language_ranges[]", "en"), ("page_size", "2")]),
    ]:
        try:
            d = get(path, key, params)
            print(label, "->", json.dumps(d)[:1500])
        except urllib.error.HTTPError as e:
            print(label, "-> HTTP", e.code, e.read()[:200])


MAX_IMAGES = 8
PUBLIC_BASE = "https://scottishramp.github.io/family-dashboard/"


def download(u):
    if not u or not u.startswith("https://"):
        return None
    sep = "&" if "?" in u else "?"
    for q in [sep + "size=card", ""]:
        try:
            req = urllib.request.Request(u + q, headers={"User-Agent": "family-dashboard"})
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read()
            if b[:3] == b"\xff\xd8\xff" or b[:8] == b"\x89PNG\r\n\x1a\n" or b[:4] == b"RIFF":
                return b
        except Exception as e:
            print("image download failed: %s" % type(e).__name__, file=sys.stderr)
    return None


def meta_of(m):
    return {
        "attribution": " ".join((m.get("attribution") or "").split()),
        "language_tag": m.get("language_tag"),
        "passage_id": m.get("passage_id"),
        "width": m.get("width"),
        "height": m.get("height"),
        "aspect_ratio": m.get("aspect_ratio"),
    }


def fetch_art(key, day):
    """Return (image_bytes, meta) for today's verse art, or (None, None)."""
    try:
        v = get("/verse-of-the-days/%d" % day, key, [("language_ranges[]", "en")])
        iid = v.get("image_id")
        if not iid:
            print("no verse art for day %d" % day, file=sys.stderr)
            return None, None
        m = get("/images/" + urllib.parse.quote(iid, safe=""), key)
        data = download(m.get("image_url"))
        if not data:
            return None, None
        return data, meta_of(m)
    except Exception as e:
        print("verse art failed: %s" % type(e).__name__, file=sys.stderr)
        return None, None


def fetch_passage_images(key, passage_id):
    """All English verse art for the passage: list of (bytes, meta). None on API failure."""
    try:
        items, token, pages = [], None, 0
        while True:
            params = [("passage_id", passage_id), ("language_ranges[]", "en"), ("page_size", "50")]
            if token:
                params.append(("page_token", token))
            url = API + "/images?" + urllib.parse.urlencode(params)
            req = urllib.request.Request(url, headers={"X-YVP-App-Key": key, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                status, body = r.status, r.read()
            pages += 1
            if status == 204 or not body:
                break
            d = json.loads(body)
            items.extend(d.get("data", []))
            token = d.get("next_page_token")
            if not token or pages >= 5 or len(items) >= 40:
                break
        out = []
        for it in items:
            if it.get("language_tag") not in (None, "en"):
                continue
            b = download(it.get("image_url"))
            if b:
                out.append((b, meta_of(it)))
        return out
    except Exception as e:
        print("passage images failed: %s" % type(e).__name__, file=sys.stderr)
        return None


def write_if_changed(path, data):
    try:
        if open(path, "rb").read() == data:
            return
    except FileNotFoundError:
        pass
    with open(path, "wb") as f:
        f.write(data)


def save_images(images):
    """images: list of (bytes, meta). First goes to votd-image.jpg; all go to votd-image-N.jpg."""
    import glob, re
    entries = []
    for i, (b, meta) in enumerate(images):
        name = "votd-image-%d.jpg" % i
        write_if_changed(os.path.join(ROOT, name), b)
        h = hashlib.sha256(b).hexdigest()
        e = dict(meta or {})
        e["url"] = PUBLIC_BASE + name + "?v=" + h[:12]
        e["sha256"] = h
        entries.append(e)
    if images:
        write_if_changed(IMG, images[0][0])
    keep = {"votd-image-%d.jpg" % i for i in range(len(images))}
    for f in glob.glob(os.path.join(ROOT, "votd-image-*.jpg")):
        if re.match(r"votd-image-\d+\.jpg$", os.path.basename(f)) and os.path.basename(f) not in keep:
            os.remove(f)
    return entries


def main():
    key = os.environ.get("YOUVERSION_APP_KEY", "").strip()
    if not key:
        sys.exit("YOUVERSION_APP_KEY not set")
    now = datetime.now(ZoneInfo("America/Chicago"))
    day = now.timetuple().tm_yday
    if os.environ.get("PROBE") == "1":
        probe(key, day)
        return
    votd = get("/verse-of-the-days/%d" % day, key)
    passage_id = votd["passage_id"]
    art, art_meta = fetch_art(key, day)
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
            imgs = []
            if art:
                imgs.append((art, art_meta))
            extra = fetch_passage_images(key, passage_id)
            if extra:
                seen = {hashlib.sha256(b).hexdigest() for b, _ in imgs}
                for b, m in extra:
                    h = hashlib.sha256(b).hexdigest()
                    if h not in seen:
                        seen.add(h)
                        imgs.append((b, m))
            imgs = imgs[:MAX_IMAGES]
            if imgs:
                entries = save_images(imgs)
                out["image"] = dict(entries[0])
                out["image"]["url"] = IMG_PUBLIC + "?v=" + entries[0]["sha256"][:12]
                out["images"] = entries
            elif extra is None or not art:
                # Art fetch failed: keep the previous images only if they belong to the same day.
                try:
                    old = json.load(open(OUT, encoding="utf-8"))
                    if old.get("date") == out["date"]:
                        if old.get("image"):
                            out["image"] = old["image"]
                        if old.get("images"):
                            out["images"] = old["images"]
                except Exception:
                    pass
            new = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
            try:
                old_s = open(OUT, encoding="utf-8").read()
            except FileNotFoundError:
                old_s = ""
            if old_s != new:
                with open(OUT, "w", encoding="utf-8") as f:
                    f.write(new)
            print("votd %s %s (%s) image=%s images=%d" % (out["date"], out["reference"], out["version"]["abbreviation"], "yes" if out.get("image") else "no", len(out.get("images") or [])))
            return
        except Exception as e:  # try next version
            last_err = e
            print("version %s failed: %s" % (vid, type(e).__name__), file=sys.stderr)
    sys.exit("all versions failed: %s" % type(last_err).__name__)


main()
