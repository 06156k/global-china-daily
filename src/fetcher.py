"""第 1 级客观清洗与信号提取层：多源官方一手导语 RSS + 定向 RSS 并发抓取、跨日去重、摘要富化与多媒共振标注。"""

from __future__ import annotations

import html
import re
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

from src.history import _canonical_url

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
_GOOGLE_NEWS_SEMAPHORE = threading.Semaphore(3)

_STOPWORDS: Set[str] = {
    "about", "after", "again", "against", "american", "amid", "among", "around", "back",
    "because", "before", "beijing", "being", "between", "billion", "both", "china",
    "chinese", "chips", "company", "could", "countries", "country", "despite", "down",
    "during", "europe", "first", "from", "global", "government", "have", "into", "just",
    "last", "like", "make", "makes", "market", "markets", "million", "more", "most",
    "move", "much", "near", "news", "next", "nvidia", "official", "officials", "openai",
    "other", "over", "people", "plan", "plans", "report", "reports", "said", "says",
    "show", "shows", "some", "still", "taiwan", "take", "takes", "talks", "tariff",
    "tariffs", "than", "that", "their", "them", "then", "there", "these", "they", "this",
    "through", "time", "today", "trade", "trump", "under", "warn", "warns", "washington",
    "week", "what", "when", "where", "which", "while", "will", "with", "world", "would",
    "year", "years",
}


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


def _freshness_tag(pub_dt: Optional[datetime], now_utc: datetime) -> str:
    if pub_dt is None:
        return "近期"
    age_h = max(0.0, (now_utc - pub_dt).total_seconds() / 3600.0)
    if age_h <= 8:
        return "8h内突发"
    if age_h <= 24:
        return "24h内"
    if age_h <= 48:
        return "48h内"
    return "深度周刊"


def _extract_salient_tokens(title: str, summary: str = "") -> Set[str]:
    """提取用于客观跨媒共现检测的实义词集合（英文单词≥4字母去停用词 + 中文双字词）。"""
    text = f"{title} {summary[:120]}".lower()
    en_words = {
        w for w in re.findall(r"[a-z0-9]{4,}", text)
        if w not in _STOPWORDS and not w.isdigit()
    }
    zh_chunks = re.findall(r"[\u4e00-\u9fff]{2,}", text)
    zh_bigrams: Set[str] = set()
    for chunk in zh_chunks:
        for i in range(min(len(chunk) - 1, 6)):
            zh_bigrams.add(chunk[i : i + 2])
    return en_words | zh_bigrams


def _annotate_cross_source_resonance(items: List[Dict[str, Any]]) -> None:
    """计算每条候选新闻与多少家【不同媒体】存在显著词汇重叠，作为客观共振提示信号。"""
    token_sets = [_extract_salient_tokens(it["title"], it.get("summary", "")) for it in items]
    for i, it in enumerate(items):
        toks_i = token_sets[i]
        if len(toks_i) < 3:
            it["resonance_sources"] = 1
            continue
        matched_outlets: Set[str] = {it["source"].lower()}
        for j, other in enumerate(items):
            if i == j:
                continue
            other_src = other["source"].lower()
            if other_src in matched_outlets:
                continue
            toks_j = token_sets[j]
            overlap = toks_i & toks_j
            union_size = len(toks_i | toks_j)
            jaccard = (len(overlap) / union_size) if union_size else 0.0
            if len(overlap) >= 3 or (len(overlap) >= 2 and jaccard >= 0.25):
                matched_outlets.add(other_src)
        it["resonance_sources"] = len(matched_outlets)


def _score_item(
    item: Dict[str, Any],
    base_weight: int,
    boost_rules: List[List[Any]],
    now_utc: datetime,
) -> float:
    """软性预排序分：综合媒体权威度、多媒共振、时效性与领域参考词（不因无摘要而惩罚通讯社）。"""
    score = float(base_weight)

    # 1. 客观跨媒体共振加分（多家不同媒体同题报道）
    res_cnt = int(item.get("resonance_sources", 1))
    if res_cnt >= 2:
        score += min((res_cnt - 1) * 2.5, 7.5)

    # 3. 轻度领域参考词加分（封顶 +5，绝不压过真正的多源突发大事）
    text = f" {item['title'].lower()} {item.get('summary', '').lower()} "
    matched_boost = 0
    for kw, bonus in boost_rules:
        if str(kw).lower() in text:
            matched_boost += int(bonus)
    score += min(matched_boost, 5)

    # 4. 时效加分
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
            score -= 1.0
    return round(score, 2)


def _fetch_single_feed(
    feed_cfg: Dict[str, Any],
    category: str,
    now_utc: datetime,
    max_age: timedelta,
    timeout: float = 12.0,
) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
    url = feed_cfg["url"]
    feed_name = feed_cfg["name"]
    must_match_any = [str(k).lower() for k in (feed_cfg.get("must_match_any") or [])]
    is_google_news = "news.google.com" in url
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    }
    try:
        resp = None
        last_exc: Optional[Exception] = None
        for attempt in range(2):
            try:
                if is_google_news:
                    with _GOOGLE_NEWS_SEMAPHORE:
                        resp = requests.get(url, headers=headers, timeout=timeout)
                else:
                    resp = requests.get(url, headers=headers, timeout=timeout)
                if resp.status_code in (429, 502, 503, 504) and attempt == 0:
                    time.sleep(1.2)
                    continue
                resp.raise_for_status()
                break
            except Exception as exc:
                last_exc = exc
                if attempt == 0:
                    time.sleep(0.8)
        if resp is None or resp.status_code >= 400:
            raise last_exc or RuntimeError("HTTP error")
        root = ET.fromstring(resp.content)
    except Exception as exc:
        return feed_name, [], str(exc)

    items: List[Dict[str, Any]] = []
    rss_items = root.findall(".//item")
    if rss_items:
        # 注意：像经济学人官方 RSS 包含数百条历史文章，需扫描前 60 条并结合时间窗筛选近期新文
        for node in rss_items[:60]:
            raw_title = _clean_text(node.findtext("title"))
            if not raw_title:
                continue
            pub_dt = _parse_pub_date(node.findtext("pubDate"))
            if pub_dt is not None and (now_utc - pub_dt) > max_age:
                continue

            clean_title, extracted_outlet = _strip_google_news_suffix(raw_title) if is_google_news else (raw_title, "")
            link = _clean_text(node.findtext("link"))
            desc = _clean_text(node.findtext("description"))
            if desc.lower().startswith(clean_title[:30].lower()):
                desc = ""

            if must_match_any:
                hay = f" {clean_title.lower()} {desc.lower()} "
                if not any(kw in hay for kw in must_match_any):
                    continue

            source_el = node.find("source")
            outlet = (
                _clean_text(source_el.text)
                if source_el is not None and source_el.text
                else (extracted_outlet or feed_name)
            )
            items.append(
                {
                    "category": category,
                    "title": clean_title,
                    "summary": desc[:340],
                    "url": link,
                    "is_direct_rss": not is_google_news,
                    "source": outlet,
                    "feed_name": feed_name,
                    "tier": feed_cfg.get("tier", ""),
                    "region": feed_cfg.get("region", ""),
                    "weight": int(feed_cfg.get("weight", 8)),
                    "published_dt": pub_dt,
                    "published_str": pub_dt.strftime("%m-%d %H:%M UTC") if pub_dt else "",
                    "freshness": _freshness_tag(pub_dt, now_utc),
                }
            )
            if len(items) >= 20:
                break
    else:
        atom_entries = root.findall(".//atom:entry", ATOM_NS) or root.findall(".//entry")
        for node in atom_entries[:25]:
            title_el = node.find("atom:title", ATOM_NS)
            if title_el is None:
                title_el = node.find("title")
            clean_title = _clean_text(title_el.text if title_el is not None else "")
            if not clean_title:
                continue
            pub_el = node.find("atom:published", ATOM_NS)
            if pub_el is None:
                pub_el = node.find("atom:updated", ATOM_NS)
            if pub_el is None:
                pub_el = node.find("published") or node.find("updated")
            pub_dt = _parse_pub_date(pub_el.text if pub_el is not None else None)
            if pub_dt is not None and (now_utc - pub_dt) > max_age:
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

            if must_match_any:
                hay = f" {clean_title.lower()} {desc.lower()} "
                if not any(kw in hay for kw in must_match_any):
                    continue

            items.append(
                {
                    "category": category,
                    "title": clean_title,
                    "summary": desc[:340],
                    "url": link,
                    "is_direct_rss": True,
                    "source": feed_name,
                    "feed_name": feed_name,
                    "tier": feed_cfg.get("tier", ""),
                    "region": feed_cfg.get("region", ""),
                    "weight": int(feed_cfg.get("weight", 8)),
                    "published_dt": pub_dt,
                    "published_str": pub_dt.strftime("%m-%d %H:%M UTC") if pub_dt else "",
                    "freshness": _freshness_tag(pub_dt, now_utc),
                }
            )
            if len(items) >= 18:
                break

    return feed_name, items, None


def _select_balanced(
    items: List[Dict[str, Any]],
    limit: int,
    max_per_feed: int = 6,
) -> List[Dict[str, Any]]:
    """按客观信号分排序，同时限制单个信源上限以保障多元视角，宽进送入 AI 选题会。"""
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


def fetch_all_news(
    config: Dict[str, Any],
    prior_history: Optional[Dict[str, Any]] = None,
    timeout: float = 12.0,
) -> Dict[str, Any]:
    """第 1 级执行入口：并发拉取官方导语 RSS + 定向 RSS -> 7天历史硬去重 -> 摘要升级合并 -> 共振标注。"""
    feeds_cfg = config.get("feeds", {})
    noise_keywords = config.get("noise_keywords", [])
    boost_cfg = config.get("boost_keywords", {})
    limits = config.get("limits", {})
    max_per_feed = int(limits.get("max_per_feed", 6))

    seen_prior_urls: Set[str] = (prior_history or {}).get("seen_urls", set())
    seen_prior_titles: Set[str] = (prior_history or {}).get("seen_title_keys", set())

    now_utc = datetime.now(timezone.utc)
    max_age = timedelta(days=5)

    tasks: List[Tuple[str, Dict[str, Any]]] = []
    for category in ("china_politics", "china", "global", "ai"):
        for fcfg in feeds_cfg.get(category, []):
            tasks.append((category, fcfg))

    raw_by_cat: Dict[str, List[Dict[str, Any]]] = {
        "china_politics": [],
        "china": [],
        "global": [],
        "ai": [],
    }
    feed_stats: List[Dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=14) as pool:
        future_map = {
            pool.submit(_fetch_single_feed, fcfg, cat, now_utc, max_age, timeout): (cat, fcfg)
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

    # 跨池智能去重与摘要升级：优先保留 china_politics 专属政局报道，再保留 china/ai/global
    seen_items_by_key: Dict[str, Dict[str, Any]] = {}
    dedup_by_cat: Dict[str, List[Dict[str, Any]]] = {
        "china_politics": [],
        "china": [],
        "global": [],
        "ai": [],
    }
    skipped_by_history = 0

    for cat in ("china_politics", "china", "ai", "global"):
        for it in raw_by_cat[cat]:
            title = it["title"]
            if len(title) < 10 or _is_noise(title, noise_keywords):
                continue
            key = _normalize_title_key(title)
            if not key:
                continue

            canon_u = _canonical_url(it.get("url", ""))
            if (canon_u and canon_u in seen_prior_urls) or (key in seen_prior_titles):
                skipped_by_history += 1
                continue

            if key in seen_items_by_key:
                existing = seen_items_by_key[key]
                # 若后到的条目拥有更丰富的官方导语或直连链接，原地升级已有条目信息！
                if len(it.get("summary", "")) > len(existing.get("summary", "")):
                    existing["summary"] = it["summary"]
                if it.get("is_direct_rss") and not existing.get("is_direct_rss"):
                    existing["url"] = it["url"]
                    existing["is_direct_rss"] = True
                continue

            seen_items_by_key[key] = it
            dedup_by_cat[cat].append(it)

    # 计算跨媒体同题共振信号
    all_unique = (
        dedup_by_cat["china_politics"]
        + dedup_by_cat["china"]
        + dedup_by_cat["global"]
        + dedup_by_cat["ai"]
    )
    _annotate_cross_source_resonance(all_unique)

    cleaned_by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for cat in ("china_politics", "china", "global", "ai"):
        boost_rules = boost_cfg.get(cat, [])
        for it in dedup_by_cat[cat]:
            it["score"] = _score_item(it, it["weight"], boost_rules, now_utc)
        limit = int(limits.get(f"{cat}_candidates", 45))
        cleaned_by_cat[cat] = _select_balanced(dedup_by_cat[cat], limit=limit, max_per_feed=max_per_feed)

    ok_feeds = sum(1 for s in feed_stats if s["ok"] and s["count"] > 0)
    total_feeds = len(feed_stats)
    with_summary_cnt = sum(
        1
        for cat in ("china_politics", "china", "global", "ai")
        for it in cleaned_by_cat[cat]
        if len(it.get("summary", "")) >= 35
    )
    return {
        "china_politics": cleaned_by_cat["china_politics"],
        "china": cleaned_by_cat["china"],
        "global": cleaned_by_cat["global"],
        "ai": cleaned_by_cat["ai"],
        "meta": {
            "fetched_at_utc": now_utc.isoformat(),
            "ok_feeds": ok_feeds,
            "total_feeds": total_feeds,
            "skipped_by_history": skipped_by_history,
            "with_summary_count": with_summary_cnt,
            "feed_stats": feed_stats,
        },
    }
