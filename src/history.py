"""跨日历史去重记忆模块：记录近 7 天已精读报道的 URL/标题指纹与近 3 天核心事件清单，杜绝旧闻炒冷饭。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional


def normalize_history_key(title: str) -> str:
    lowered = (title or "").lower()
    alnum = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", lowered)
    return alnum[:48]


def _canonical_url(url: str) -> str:
    if not url:
        return ""
    # 去掉常见追踪参数，稳定跨天 URL 匹配
    base = url.strip().split("#", 1)[0]
    if "news.google.com" in base:
        return base
    return base.split("?", 1)[0].rstrip("/")


def load_prior_history(
    history_path: Path,
    current_date: str,
    memory_days: int = 7,
    event_context_days: int = 3,
) -> Dict[str, Any]:
    """加载早于 current_date 的历史记录（同日重跑不会误杀当天新闻）。"""
    empty = {"seen_urls": set(), "seen_title_keys": set(), "recent_events": []}
    if not history_path.exists():
        return empty

    try:
        raw = json.loads(history_path.read_text(encoding="utf-8"))
        by_date: Dict[str, Any] = raw.get("days", {}) if isinstance(raw, dict) else {}
    except Exception:
        return empty

    try:
        cur_dt = datetime.strptime(current_date, "%Y-%m-%d").date()
    except ValueError:
        return empty

    url_cutoff = cur_dt - timedelta(days=memory_days)
    event_cutoff = cur_dt - timedelta(days=event_context_days)

    seen_urls: set[str] = set()
    seen_title_keys: set[str] = set()
    recent_events: List[str] = []

    for date_str in sorted(by_date.keys(), reverse=True):
        try:
            d_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        # 关键设计：仅排除早于今天的历史日期，确保同一天多次手动刷新依然保留当日头条
        if d_obj >= cur_dt or d_obj < url_cutoff:
            continue

        day_entry = by_date.get(date_str) or {}
        for u in day_entry.get("urls", []):
            cu = _canonical_url(u)
            if cu:
                seen_urls.add(cu)
        for tk in day_entry.get("title_keys", []):
            if tk:
                seen_title_keys.add(str(tk))

        if d_obj >= event_cutoff:
            for ev in day_entry.get("events", [])[:18]:
                recent_events.append(f"[{date_str}] {ev}")

    return {
        "seen_urls": seen_urls,
        "seen_title_keys": seen_title_keys,
        "recent_events": recent_events[:40],
    }


def save_today_history(
    history_path: Path,
    current_date: str,
    digest: Optional[Dict[str, Any]],
    memory_days: int = 7,
) -> None:
    """将当日最终入选精读的事件标题与关联原文 URL/指纹写入历史记忆库，并自动清理过期记录。"""
    if not digest:
        return

    existing_days: Dict[str, Any] = {}
    if history_path.exists():
        try:
            raw = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("days"), dict):
                existing_days = raw["days"]
        except Exception:
            existing_days = {}

    urls: List[str] = []
    title_keys: List[str] = []
    events: List[str] = []

    for sec_key in ("china_politics", "china_focus", "global_headlines", "ai_frontier"):
        for art in digest.get(sec_key) or []:
            zh_title = str(art.get("title", "")).strip()
            tag = str(art.get("tag", "")).strip()
            if zh_title:
                events.append(f"{zh_title} ({tag})" if tag else zh_title)
            for ref in art.get("references") or []:
                cu = _canonical_url(ref.get("url", ""))
                if cu and cu not in urls:
                    urls.append(cu)
                tk = normalize_history_key(ref.get("title", ""))
                if tk and tk not in title_keys:
                    title_keys.append(tk)

    existing_days[current_date] = {
        "events": events,
        "urls": urls,
        "title_keys": title_keys,
    }

    # 仅保留最近 memory_days + 1 天的数据，防止 JSON 无限膨胀
    try:
        cur_dt = datetime.strptime(current_date, "%Y-%m-%d").date()
        keep_cutoff = cur_dt - timedelta(days=memory_days + 1)
        pruned: Dict[str, Any] = {}
        for d_str, val in sorted(existing_days.items(), reverse=True):
            try:
                if datetime.strptime(d_str, "%Y-%m-%d").date() >= keep_cutoff:
                    pruned[d_str] = val
            except ValueError:
                continue
        existing_days = pruned
    except ValueError:
        pass

    history_path.write_text(
        json.dumps({"days": existing_days}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
