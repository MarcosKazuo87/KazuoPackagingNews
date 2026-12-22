import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

import feedparser
from deep_translator import GoogleTranslator

CONFIG_PATH = "config.json"
DATA_PATH = "data/news.json"


def load_json(path, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def normalize_text(text):
    text = (text or "").lower()
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[^a-zà-ÿ0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_spanish(text):
    padded = f" {normalize_text(text)} "
    spanish_hits = sum(1 for sw in CONFIG["spanish_stopwords"] if sw in padded)
    return spanish_hits >= 2


def is_blocked(text):
    norm = normalize_text(text)
    return any(b in norm for b in CONFIG["keywords"]["blocklist"])


def has_relevance(text):
    norm = normalize_text(text)
    anchors = CONFIG["keywords"]["anchors_required"]
    all_companies = [
        c.lower()
        for group in CONFIG["companies"].values()
        for c in group
    ]
    has_anchor = any(a in norm for a in anchors)
    has_company = any(c in norm for c in all_companies if len(c) >= 4)
    has_biz = any(k in norm for k in CONFIG["keywords"]["business_and_market"])
    has_qc = any(k in norm for k in CONFIG["keywords"]["quality_and_standards"])
    return has_anchor or (has_company and (has_biz or has_qc))


def classify(text):
    norm = normalize_text(text)
    if any(k in norm for k in CONFIG["keywords"]["quality_and_standards"]):
        return "Normas, Qualidade e Laboratório"
    if any(c.lower() in norm for c in CONFIG["companies"]["machinery_and_lab"]):
        return "Máquinas, Processos e Tecnologia"
    if any(c.lower() in norm for c in CONFIG["companies"]["resins_and_films"] + CONFIG["companies"]["inks_adhesives_varnishes"]):
        return "Matérias-Primas e Insumos"
    if any(c.lower() in norm for c in CONFIG["companies"]["converters"]):
        return "Convertedores e Concorrência"
    return "Mercado, Comercial e Clientes Finais"


def translate_to_pt(text):
    if not text:
        return ""
    try:
        return GoogleTranslator(source="en", target="pt").translate(text[:450])
    except Exception:
        return text


def is_duplicate(title, existing_titles, threshold):
    norm_new = normalize_text(title)
    for old in existing_titles:
        if SequenceMatcher(None, norm_new, normalize_text(old)).ratio() >= threshold:
            return True
    return False


def parse_date(entry):
    if getattr(entry, "published_parsed", None):
        return datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
    if getattr(entry, "updated_parsed", None):
        return datetime(*entry.updated_parsed[:6], tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def main():
    global CONFIG
    CONFIG = load_json(CONFIG_PATH, {})
    existing = load_json(DATA_PATH, {"updated_at": "", "items": []})
    items = existing.get("items", [])

    # Limpeza automática > 6 meses (180 dias)
    cutoff = datetime.now(timezone.utc) - timedelta(days=CONFIG.get("retention_days", 180))
    items = [
        item for item in items
        if datetime.fromisoformat(item["published_at"].replace("Z", "+00:00")) >= cutoff
    ]

    seen_urls = {i["url"] for i in items}
    seen_titles = [i["title"] for i in items]
    new_items = []
    threshold = CONFIG.get("similarity_threshold", 0.78)
    max_new = CONFIG.get("max_items_per_run", 50)

    for feed in CONFIG.get("rss_feeds", []):
        if len(new_items) >= max_new:
            break
        parsed = feedparser.parse(feed["url"])
        for entry in parsed.entries:
            if len(new_items) >= max_new:
                break
            url = getattr(entry, "link", "").strip()
            title = getattr(entry, "title", "").strip()
            summary = getattr(entry, "summary", "").strip()
            combined = f"{title} {summary}"

            if not url or not title or url in seen_urls:
                continue
            if is_spanish(combined) or is_blocked(combined):
                continue
            if not has_relevance(combined):
                continue

            if feed.get("lang") == "en":
                title_pt = translate_to_pt(title)
                summary_pt = translate_to_pt(re.sub(r"<[^>]+>", "", summary)[:280])
                translated = True
            else:
                title_pt = title
                summary_pt = re.sub(r"<[^>]+>", "", summary)[:280]
                translated = False

            if is_duplicate(title_pt, seen_titles, threshold):
                continue

            pub_dt = parse_date(entry)
            if pub_dt < cutoff:
                continue

            item_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
            new_items.append({
                "id": item_id,
                "title": title_pt,
                "summary": summary_pt,
                "url": url,
                "source": feed["name"],
                "category": classify(combined),
                "published_at": pub_dt.isoformat(),
                "lang": feed.get("lang", "pt"),
                "translated": translated
            })
            seen_urls.add(url)
            seen_titles.append(title_pt)

    all_items = new_items + items
    all_items.sort(key=lambda x: x["published_at"], reverse=True)

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_items": len(all_items),
        "new_in_last_run": len(new_items),
        "items": all_items
    }
    save_json(DATA_PATH, payload)
    print(f"Atualizado com sucesso: {len(new_items)} novas notícias | {len(all_items)} total na base.")


if __name__ == "__main__":
    main()
