import hashlib
import json
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
import feedparser

ROOT = Path(__file__).resolve().parent.parent
SOURCES_FILE = ROOT / "config" / "sources.json"
PAYWALL_FILE = ROOT / "config" / "paywall-rules.json"
DOCS_DATA = ROOT / "docs" / "data"
ARCHIVE_DIR = DOCS_DATA / "archive"
FEED_FILE = DOCS_DATA / "feed.json"
ARCHIVE_INDEX_FILE = DOCS_DATA / "archive_index.json"

DOCS_DATA.mkdir(parents=True, exist_ok=True)
ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "utm_name", "ref", "ref_src", "source", "src", "s",
    "fbclid", "gclid", "mc_cid", "mc_eid", "igshid", "cmpid", "ocid"
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; PersonalTechReader/1.0; +https://github.com)",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
}


def load_json(path: Path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data):
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def canonical_url(url: str) -> str:
    try:
        parsed = urlparse(url.strip())
        netloc = parsed.netloc.lower()
        for prefix in ("www.", "m.", "amp."):
            if netloc.startswith(prefix):
                netloc = netloc[len(prefix):]
        query = sorted(
            (k.lower(), v)
            for k, v in parse_qsl(parsed.query)
            if k.lower() not in TRACKING_PARAMS
        )
        clean_path = parsed.path.rstrip("/")
        return urlunparse(("https", netloc, clean_path, "", urlencode(query), ""))
    except Exception:
        return url.strip().lower().rstrip("/")


def norm_title(title: str) -> str:
    t = re.sub(r"\s+", " ", title.lower().strip())
    t = re.sub(r"[^\w\sà-ÿ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def make_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def is_paywalled(url: str, title: str, rules: dict) -> bool:
    u_low = url.lower()
    t_low = title.lower()
    domain = urlparse(u_low).netloc.lower()
    if domain.startswith("www."):
        domain = domain[4:]

    for d in rules.get("blocked_domains", []):
        if domain == d or domain.endswith("." + d):
            return True
    for kw in rules.get("blocked_path_keywords", []):
        if kw in u_low:
            return True
    for kw in rules.get("blocked_title_keywords", []):
        if kw in t_low:
            return True
    return False


def parse_entry_date(entry, now: datetime) -> datetime:
    for attr in ("published_parsed", "updated_parsed"):
        dt_struct = getattr(entry, attr, None)
        if dt_struct and len(dt_struct) >= 6:
            try:
                return datetime(*dt_struct[:6], tzinfo=timezone.utc)
            except ValueError:
                pass
    return now


def fetch_feed_with_headers(url: str, timeout: int = 15):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return feedparser.parse(raw)


def main():
    sources = load_json(SOURCES_FILE, [])
    paywall_rules = load_json(PAYWALL_FILE, {})
    existing_items = load_json(FEED_FILE, {}).get("items", [])

    now = datetime.now(timezone.utc)
    cutoff_60d = now - timedelta(days=60)

    by_url = {}
    seen_titles = set()

    for item in existing_items:
        c_url = canonical_url(item["url"])
        item["url"] = c_url
        by_url[c_url] = item
        nt = norm_title(item.get("title", ""))
        if nt:
            seen_titles.add(nt)

    new_count = 0
    dup_count = 0
    paywall_count = 0
    source_stats = []

    for src in sources:
        if not src.get("enabled", True):
            continue
        name = src["name"]
        url_src = src["url"]
        try:
            feed = fetch_feed_with_headers(url_src)
            entries = getattr(feed, "entries", []) or []
            added_src = 0
            for entry in entries[:50]:
                raw_url = getattr(entry, "link", "").strip()
                title = getattr(entry, "title", "").strip()
                if not raw_url or not title:
                    continue

                c_url = canonical_url(raw_url)
                if is_paywalled(c_url, title, paywall_rules):
                    paywall_count += 1
                    continue

                nt = norm_title(title)
                if c_url in by_url or (nt and nt in seen_titles):
                    dup_count += 1
                    continue

                pub_dt = parse_entry_date(entry, now)
                by_url[c_url] = {
                    "id": make_id(c_url),
                    "title": title,
                    "url": c_url,
                    "source": name,
                    "category": src.get("category", "tech"),
                    "published_at": pub_dt.isoformat(),
                }
                seen_titles.add(nt)
                new_count += 1
                added_src += 1
            source_stats.append(f"{name}: {len(entries)} lidos / +{added_src}")
        except Exception as exc:
            source_stats.append(f"{name}: ERRO ({exc})")

    all_items = sorted(by_url.values(), key=lambda x: x["published_at"], reverse=True)

    active_items = []
    archive_buckets = {}
    for item in all_items:
        try:
            dt = datetime.fromisoformat(item["published_at"])
        except ValueError:
            dt = now
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt >= cutoff_60d:
            active_items.append(item)
        else:
            ym = dt.strftime("%Y-%m")
            archive_buckets.setdefault(ym, []).append(item)

    for ym, items in archive_buckets.items():
        arc_path = ARCHIVE_DIR / f"{ym}.json"
        existing_arc = load_json(arc_path, [])
        arc_map = {canonical_url(it["url"]): it for it in existing_arc}
        for it in items:
            arc_map[canonical_url(it["url"])] = it
        merged = sorted(arc_map.values(), key=lambda x: x["published_at"], reverse=True)
        save_json(arc_path, merged)

    archive_months = sorted([p.stem for p in ARCHIVE_DIR.glob("*.json")], reverse=True)
    save_json(ARCHIVE_INDEX_FILE, {"months": archive_months})

    save_json(FEED_FILE, {
        "updated_at": now.isoformat(),
        "new_items": new_count,
        "dup_filtered": dup_count,
        "paywall_filtered": paywall_count,
        "items": active_items,
    })

    print(" | ".join(source_stats))
    print(
        f"RESUMO: +{new_count} novas | {dup_count} dup | {paywall_count} paywall | "
        f"{len(active_items)} ativas (60d)"
    )


if __name__ == "__main__":
    main()
