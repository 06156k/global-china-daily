"""多源海外媒体 RSS / Atom 并发抓取、去重与权威度评分模块。"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Tuple

import requests

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def _clean_text(raw: Optional[str]) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _strip_google_news_suffix(title: str) -> Tuple[str, str]:
    """剥离 Google News 标题末尾的 ' - Source Name'，返回 (纯标题, 真实媒体名)。"""
    if " - " in title:
        parts = title.rsplit(" - ", 1)
        if len(parts[1]) <= 45 and len(parts[0]) >= 12:
            return parts[0].strip(), parts[1].strip()
    return title.strip(), ""


def _parse_pub_date(raw_date: Optional[str]) -> Optional[datetime]:
    if not raw_date:
        return None
    raw_date = raw_date.strip()
    try:
        dt = parsedate_to_datetime(raw_date)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        iso = raw_date.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _normalize_title_key(title: str) -> str:
    lowered = title.lower()
    alnum = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", lowered)
    return alnum[:48]


def _is_noise(title: str, noise_keywords: List[str]) -> bool:
    low = f" {title.lower()} "
    return any(kw.lower() in low for kw in noise_keywords)


def _score_item(
    item: Dict[str, Any],
    base_weight: int,
    boost_rules: List[List[Any]],
    now_utc: datetime,
) -> float:
    score = float(base_weight)
    text = f" {item['title'].lower()} {item.get('summary', '').lower()} "
    matched_boost = 0
    for kw, bonus in boost_rules:
        if str(kw).lower() in text:
            matched_boost += int(bonus)
    score += min(matched_boost, 10)

    pub_dt: Optional[datetime] = item.get("published_dt")
    if pub_dt is not None:
        age_hours = max(0.0, (now_utc - pub_dt).total_seconds() / 3600.0)
        if age_hours <= 12:
            score += 3.0
        elif age_hours <= 24:
            score += 2.0
        elif age_hours <= 48:
            score += 0.5
        else:
            score -= 1.5
    return round(score, 2)


def _fetch_single_feed(
    feed_cfg: Dict[str, Any],
    category: str,
    timeout: float = 12.0,
) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
    url = feed_cfg["url"]
    feed_name = feed_cfg["name"]
    headers = {"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml, */*"}
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except Exception as exc:
        return feed_name, [], str(exc)

    items: List[Dict[str, Any]] = []
    # RSS 2.0 <item>
    rss_items = root.findall(".//item")
    if rss_items:
        for node in rss_items[:18]:
            raw_title = _clean_text(node.findtext("title"))
            if not raw_title:
                continue
            clean_title, extracted_outlet = _strip_google_news_suffix(raw_title)
            link = _clean_text(node.findtext("link"))
            desc = _clean_text(node.findtext("description"))
            # Google News description 往往重复标题，过滤冗余
            if desc.lower().startswith(clean_title[:30].lower()):
                desc = ""
            pub_raw = node.findtext("pubDate")
            pub_dt = _parse_pub_date(pub_raw)
            source_el = node.find("source")
            outlet = _clean_text(source_el.text) if source_el is not None and source_el.text else (extracted_outlet or feed_name)
            items.append(
                {
                    "category": category,
                    "title": clean_title,
                    "summary": desc[:260],
                    "url": link,
                    "source": outlet,
                    "feed_name": feed_name,
                    "tier": feed_cfg.get("tier", ""),
                    "region": feed_cfg.get("region", ""),
                    "weight": int(feed_cfg.get("weight", 8)),
                    "published_dt": pub_dt,
                    "published_str": pub_dt.strftime("%m-%d %H:%M UTC") if pub_dt else "",
                }
            )
    else:
        # Atom <entry> (e.g. The Verge)
        atom_entries = root.findall(".//atom:entry", ATOM_NS) or root.findall(".//entry")
        for node in atom_entries[:15]:
            title_el = node.find("atom:title", ATOM_NS)
            if title_el is None:
                title_el = node.find("title")
            clean_title = _clean_text(title_el.text if title_el is not None else "")
            if not clean_title:
                continue
            link = ""
            link_el = node.find("atom:link", ATOM_NS)
            if link_el is None:
                link_el = node.find("link")
            if link_el is not None:
                link = link_el.attrib.get("href", "") or _clean_text(link_el.text)
            summary_el = node.find("atom:summary", ATOM_NS)
            if summary_el is None:
                summary_el = node.find("atom:content", ATOM_NS)
            if summary_el is None:
                summary_el = node.find("summary")
            desc = _clean_text(summary_el.text if summary_el is not None else "")
            pub_el = node.find("atom:published", ATOM_NS)
            if pub_el is None:
                pub_el = node.find("atom:updated", ATOM_NS)
            if pub_el is None:
                pub_el = node.find("published") or node.find("updated")
            pub_dt = _parse_pub_date(pub_el.text if pub_el is not None else None)
            items.append(
                {
                    "category": category,
                    "title": clean_title,
                    "summary": desc[:260],
                    "url": link,
                    "source": feed_name,
                    "feed_name": feed_name,
                    "tier": feed_cfg.get("tier", ""),
                    "region": feed_cfg.get("region", ""),
                    "weight": int(feed_cfg.get("weight", 8)),
                    "published_dt": pub_dt,
                    "published_str": pub_dt.strftime("%m-%d %H:%M UTC") if pub_dt else "",
                }
            )

    return feed_name, items, None


def _select_balanced(
    items: List[Dict[str, Any]],
    limit: int,
    max_per_feed: int = 4,
) -> List[Dict[str, Any]]:
    """按评分排序，同时限制单个信源最多入选条数，确保多国媒体视角均衡。"""
    sorted_items = sorted(items, key=lambda x: x["score"], reverse=True)
    selected: List[Dict[str, Any]] = []
    feed_counts: Dict[str, int] = {}

    for it in sorted_items:
        fname = it["feed_name"]
        if feed_counts.get(fname, 0) >= max_per_feed:
            continue
        selected.append(it)
        feed_counts[fname] = feed_counts.get(fname, 0) + 1
        if len(selected) >= limit:
            break

    # 若配额限制导致不足，再补足剩余高分条目
    if len(selected) < limit:
        used_keys = {_normalize_title_key(x["title"]) for x in selected}
        for it in sorted_items:
            k = _normalize_title_key(it["title"])
            if k in used_keys:
                continue
            selected.append(it)
            used_keys.add(k)
            if len(selected) >= limit:
                break
    return selected


def fetch_all_news(config: Dict[str, Any], timeout: float = 12.0) -> Dict[str, Any]:
    """并发抓取三大板块（海外看中国 / 全球要闻 / AI前沿）并返回清洗、去重、评分后的候选集。"""
    feeds_cfg = config.get("feeds", {})
    noise_keywords = config.get("noise_keywords", [])
    boost_cfg = config.get("boost_keywords", {})
    limits = config.get("limits", {})

    now_utc = datetime.now(timezone.utc)
    max_age = timedelta(days=5)

    tasks: List[Tuple[str, Dict[str, Any]]] = []
    for category in ("china", "global", "ai"):
        for fcfg in feeds_cfg.get(category, []):
            tasks.append((category, fcfg))

    raw_by_cat: Dict[str, List[Dict[str, Any]]] = {"china": [], "global": [], "ai": []}
    feed_stats: List[Dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=10) as pool:
        future_map = {
            pool.submit(_fetch_single_feed, fcfg, cat, timeout): (cat, fcfg)
            for cat, fcfg in tasks
        }
        for future in as_completed(future_map):
            cat, fcfg = future_map[future]
            feed_name, items, err = future.result()
            feed_stats.append(
                {
                    "category": cat,
                    "name": feed_name,
                    "count": len(items),
                    "ok": err is None,
                    "error": err or "",
                }
            )
            if items:
                raw_by_cat[cat].extend(items)

    global_seen: set[str] = set()
    cleaned_by_cat: Dict[str, List[Dict[str, Any]]] = {"china": [], "global": [], "ai": []}

    # 优先保留 china 和 ai 板块的专属新闻，避免被 global 板块抢占去重键
    for cat in ("china", "ai", "global"):
        boost_rules = boost_cfg.get(cat, [])
        cat_items: List[Dict[str, Any]] = []
        for it in raw_by_cat[cat]:
            title = it["title"]
            if len(title) < 10 or _is_noise(title, noise_keywords):
                continue
            pub_dt = it.get("published_dt")
            if pub_dt is not None and (now_utc - pub_dt) > max_age:
                continue
            key = _normalize_title_key(title)
            if not key or key in global_seen:
                continue
            global_seen.add(key)
            it["score"] = _score_item(it, it["weight"], boost_rules, now_utc)
            cat_items.append(it)

        limit = int(limits.get(f"{cat}_candidates", 20))
        cleaned_by_cat[cat] = _select_balanced(cat_items, limit=limit, max_per_feed=4)

    ok_feeds = sum(1 for s in feed_stats if s["ok"] and s["count"] > 0)
    total_feeds = len(feed_stats)
    return {
        "china": cleaned_by_cat["china"],
        "global": cleaned_by_cat["global"],
        "ai": cleaned_by_cat["ai"],
        "meta": {
            "fetched_at_utc": now_utc.isoformat(),
            "ok_feeds": ok_feeds,
            "total_feeds": total_feeds,
            "feed_stats": feed_stats,
        },
    }
