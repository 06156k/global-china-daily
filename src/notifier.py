"""手机推送通知模块：支持 Bark（iOS 推荐，点击直达日报）与飞书机器人（可选）。"""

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
) -> Dict[str, str]:
    title = f"海外视野早报 · {report_date}"
    highlights: List[str] = []
    if digest and digest.get("top_highlights"):
        highlights = [str(x).strip() for x in digest["top_highlights"][:3] if str(x).strip()]
    elif news_bundle:
        highlights = [it["title"] for it in news_bundle.get("china", [])[:3]]

    if highlights:
        body = "\n".join(f"• {h}" for h in highlights)
    else:
        body = "今日海外看中国、全球要闻与 AI 前沿日报已更新，点击查看完整精读。"
    return {"title": title, "body": body}


def send_bark_notification(
    bark_url: str,
    title: str,
    body: str,
    target_url: str = "",
    timeout: float = 15.0,
) -> bool:
    """向 Bark iOS App 发送推送，点击通知可直接打开 GitHub Pages 完整日报。"""
    base = bark_url.strip().rstrip("/")
    if not base:
        return False

    payload: Dict[str, Any] = {
        "title": title,
        "body": body,
        "group": "海外视野日报",
    }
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
    timeout: float = 15.0,
) -> bool:
    """可选：通过飞书自定义机器人发送日报摘要与链接。"""
    url = webhook_url.strip()
    if not url:
        return False
    text = f"{title}\n\n{body}"
    if target_url:
        text += f"\n\n完整手机版日报：{target_url}"
    try:
        resp = requests.post(
            url,
            json={"msg_type": "text", "content": {"text": text}},
            timeout=timeout,
        )
        resp.raise_for_status()
        print("[notifier] 飞书推送发送成功。")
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
    body = data.get("body", "今日日报已更新")
    url = pages_url.strip() or os.environ.get("PAGES_URL", "").strip()

    bark_url = os.environ.get("BARK_URL", "").strip()
    feishu_url = os.environ.get("FEISHU_WEBHOOK_URL", "").strip()

    if not bark_url and not feishu_url:
        print("[notifier] 未配置 BARK_URL 或 FEISHU_WEBHOOK_URL，跳过主动推送。")
        return
    if bark_url:
        send_bark_notification(bark_url, title, body, target_url=url)
    if feishu_url:
        send_feishu_notification(feishu_url, title, body, target_url=url)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    notify_from_meta(root / "reports" / "latest_push.json")
