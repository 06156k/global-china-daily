"""个性化手机推送模块：支持 Bark（iOS 富文本/分组/点击直达）与飞书交互式卡片（Interactive Card）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests


def _build_notification_payload(
    report_date: str,
    digest: Optional[Dict[str, Any]],
    news_bundle: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    meta = (news_bundle or {}).get("meta", {})
    ok_feeds = meta.get("ok_feeds", 0)
    total_feeds = meta.get("total_feeds", 0)

    if not digest:
        title = f"海外视野早报 · {report_date}"
        highlights = [it["title"] for it in (news_bundle or {}).get("china", [])[:3]]
        body = "\n".join(f"• {h}" for h in highlights) if highlights else "今日日报已更新，点击查看。"
        return {
            "title": title,
            "subtitle": f"快讯版 · 抓获 {ok_feeds}/{total_feeds} 个信源",
            "body": body,
            "watchlist_items": [],
            "overview": "",
            "stats": {"ok_feeds": ok_feeds, "total_feeds": total_feeds, "total_articles": len(highlights)},
        }

    p_cnt = len(digest.get("china_politics") or [])
    c_cnt = len(digest.get("china_focus") or [])
    g_cnt = len(digest.get("global_headlines") or [])
    a_cnt = len(digest.get("ai_frontier") or [])
    total_articles = p_cnt + c_cnt + g_cnt + a_cnt

    watchlist_items: List[str] = []
    for sec_label, sec_key in (
        ("政局", "china_politics"),
        ("涉华", "china_focus"),
        ("全球", "global_headlines"),
        ("AI/通信", "ai_frontier"),
    ):
        for art in digest.get(sec_key) or []:
            hits = art.get("watchlist_hits") or []
            if hits:
                watchlist_items.append(f"[{sec_label} · {'/'.join(hits[:2])}] {art.get('title', '')}")

    highlights = [str(x).strip() for x in (digest.get("top_highlights") or [])[:4] if str(x).strip()]
    body_lines = [f"• {h}" for h in highlights] if highlights else ["今日四大板块深度精读已更新，点击直达。"]
    if watchlist_items:
        body_lines.append("")
        body_lines.append(f"★ 雷达命中 {len(watchlist_items)} 篇：{watchlist_items[0]}")

    subtitle = f"政局{p_cnt} · 涉华{c_cnt} · 全球{g_cnt} · AI/6G {a_cnt}"
    if watchlist_items:
        subtitle += f" | 关注命中 {len(watchlist_items)}"

    return {
        "title": f"海外视野早报 · {report_date}（{total_articles}篇精读）",
        "subtitle": subtitle,
        "body": "\n".join(body_lines),
        "overview": str(digest.get("daily_overview", "")).strip(),
        "watchlist_items": watchlist_items[:5],
        "stats": {
            "ok_feeds": ok_feeds,
            "total_feeds": total_feeds,
            "total_articles": total_articles,
        },
    }


def send_bark_notification(
    bark_url: str,
    title: str,
    body: str,
    target_url: str = "",
    subtitle: str = "",
    timeout: float = 15.0,
) -> bool:
    """向 Bark iOS App 发送推送，支持副标题、分组归档与点击直达日报页面。"""
    base = bark_url.strip().rstrip("/")
    if not base:
        return False

    payload: Dict[str, Any] = {
        "title": title,
        "body": body,
        "group": "海外视野日报",
        "isArchive": 1,
        "level": "active",
    }
    if subtitle:
        payload["subtitle"] = subtitle
    if target_url:
        payload["url"] = target_url

    try:
        resp = requests.post(base, json=payload, timeout=timeout)
        resp.raise_for_status()
        print("[notifier] Bark 推送发送成功。")
        return True
    except Exception as exc:
        print(f"[notifier] Bark 推送失败: {exc}")
        return False


def send_feishu_notification(
    webhook_url: str,
    title: str,
    body: str,
    target_url: str = "",
    subtitle: str = "",
    overview: str = "",
    watchlist_items: Optional[List[str]] = None,
    stats: Optional[Dict[str, Any]] = None,
    timeout: float = 15.0,
) -> bool:
    """通过飞书自定义机器人发送结构化交互式早报卡片（Interactive Card）。"""
    url = webhook_url.strip()
    if not url:
        return False

    elements: List[Dict[str, Any]] = []
    if subtitle:
        elements.append({"tag": "markdown", "content": f"**{subtitle}**"})
    if overview:
        elements.append({"tag": "markdown", "content": f"**1分钟导读**：{overview}"})

    elements.append({"tag": "markdown", "content": f"**今日核心看点**\n{body}"})

    if watchlist_items:
        wl_lines = "\n".join(f"- {item}" for item in watchlist_items[:4])
        elements.append({"tag": "hr"})
        elements.append({"tag": "markdown", "content": f"**🎯 你的重点关注雷达**\n{wl_lines}"})

    if target_url:
        elements.append(
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "打开手机版完整早报 ↗"},
                        "type": "primary",
                        "url": target_url,
                    }
                ],
            }
        )

    if stats and stats.get("total_feeds"):
        elements.append(
            {
                "tag": "note",
                "elements": [
                    {
                        "tag": "plain_text",
                        "content": (
                            f"信源健康度：{stats.get('ok_feeds', 0)}/{stats.get('total_feeds', 0)} | "
                            f"深度精读 {stats.get('total_articles', 0)} 篇"
                        ),
                    }
                ],
            }
        )

    header_template = "orange" if watchlist_items else "blue"
    card_payload = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": title},
                "template": header_template,
            },
            "elements": elements,
        },
    }

    try:
        resp = requests.post(url, json=card_payload, timeout=timeout)
        resp.raise_for_status()
        print("[notifier] 飞书交互卡片推送发送成功。")
        return True
    except Exception as exc:
        print(f"[notifier] 飞书推送失败: {exc}")
        return False


def notify_from_meta(meta_path: Path, pages_url: str = "") -> None:
    """供 GitHub Actions 在 Pages 部署完成后调用，确保用户点开通知时网页已是最新。"""
    if not meta_path.exists():
        print(f"[notifier] 未找到推送元数据文件: {meta_path}")
        return
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    title = data.get("title", "海外视野早报")
    subtitle = data.get("subtitle", "")
    body = data.get("body", "今日日报已更新")
    overview = data.get("overview", "")
    watchlist_items = data.get("watchlist_items") or []
    stats = data.get("stats") or {}
    url = pages_url.strip() or os.environ.get("PAGES_URL", "").strip()

    bark_url = os.environ.get("BARK_URL", "").strip()
    feishu_url = os.environ.get("FEISHU_WEBHOOK_URL", "").strip()

    if not bark_url and not feishu_url:
        print("[notifier] 未配置 BARK_URL 或 FEISHU_WEBHOOK_URL，跳过主动推送。")
        return
    if bark_url:
        send_bark_notification(bark_url, title, body, target_url=url, subtitle=subtitle)
    if feishu_url:
        send_feishu_notification(
            feishu_url,
            title,
            body,
            target_url=url,
            subtitle=subtitle,
            overview=overview,
            watchlist_items=watchlist_items,
            stats=stats,
        )


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    notify_from_meta(root / "reports" / "latest_push.json")
