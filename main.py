"""主入口：抓取海外主流媒体与 AI 前沿 RSS -> DeepSeek 深度精读 -> 生成手机版 HTML/MD 与归档。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

import yaml

from src.ai_digest import generate_daily_digest, translate_quick_briefs
from src.article_fetcher import enrich_items_with_fulltext
from src.fetcher import fetch_all_news
from src.notifier import _build_notification_payload
from src.renderer import (
    render_html_report,
    render_markdown_report,
    select_quick_briefs,
    update_archive_index,
)

BJT = timezone(timedelta(hours=8))


def load_config(config_path: Path) -> Dict[str, Any]:
    with config_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def main() -> None:
    project_root = Path(__file__).resolve().parent
    config = load_config(project_root / "config.yaml")
    reports_dir = project_root / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    now_bjt = datetime.now(BJT)
    report_date = now_bjt.strftime("%Y-%m-%d")
    generated_at_bjt = now_bjt.strftime("%Y-%m-%d %H:%M")

    print(f"[1/4] 正在并发抓取海外主流媒体与 AI 前沿信源（{report_date}）...")
    news_bundle = fetch_all_news(config)
    meta = news_bundle["meta"]
    print(
        f"      抓取完成：成功 {meta['ok_feeds']}/{meta['total_feeds']} 个信源 | "
        f"涉华 {len(news_bundle['china'])} 条 / 全球 {len(news_bundle['global'])} 条 / AI {len(news_bundle['ai'])} 条"
    )

    print("[2/4] 正在调用 DeepSeek 生成免跳外链深度精读与原文速览翻译...")
    digest = generate_daily_digest(news_bundle, report_date=report_date)
    if digest:
        print(
            f"      AI 编译成功：海外看中国 {len(digest.get('china_focus', []))} 篇 / "
            f"全球要闻 {len(digest.get('global_headlines', []))} 篇 / "
            f"AI 前沿 {len(digest.get('ai_frontier', []))} 篇"
        )
    else:
        print("      将使用原始筛选新闻降级生成日报。")

    brief_limit = int(config.get("limits", {}).get("quick_brief_count", 15))
    raw_briefs = select_quick_briefs(news_bundle, limit=brief_limit)
    raw_briefs = enrich_items_with_fulltext(raw_briefs, max_articles=6)
    fulltext_fetched = sum(1 for x in raw_briefs if x.get("raw_full_text"))
    print(f"      公开全文直连抓取：{fulltext_fetched} 篇（其余付费墙/权威信源保持高优摘要编译）")
    quick_briefs = translate_quick_briefs(raw_briefs)
    full_translated = sum(1 for x in quick_briefs if x.get("is_full_translation"))
    summary_translated = sum(1 for x in quick_briefs if x.get("zh_detail"))
    print(f"      原文速览中文编译：完整全文译文 {full_translated} 篇 + 权威摘要编译 {summary_translated} 篇")

    print("[3/4] 正在渲染手机版 HTML、Markdown 与历史归档...")
    html_path = reports_dir / f"{report_date}.html"
    md_path = reports_dir / f"{report_date}.md"
    latest_html_path = reports_dir / "latest.html"

    # 先创建占位文件以便归档列表包含今天
    html_path.touch(exist_ok=True)
    max_days = int(config.get("project", {}).get("max_archive_days", 30))
    archive_dates = update_archive_index(reports_dir, max_days=max_days)

    html_content = render_html_report(
        report_date=report_date,
        generated_at_bjt=generated_at_bjt,
        config=config,
        news_bundle=news_bundle,
        digest=digest,
        archive_dates=archive_dates,
        quick_briefs=quick_briefs,
    )
    md_content = render_markdown_report(
        report_date=report_date,
        generated_at_bjt=generated_at_bjt,
        news_bundle=news_bundle,
        digest=digest,
    )

    html_path.write_text(html_content, encoding="utf-8")
    latest_html_path.write_text(html_content, encoding="utf-8")
    md_path.write_text(md_content, encoding="utf-8")

    # 保存推送摘要元数据，供部署到 GitHub Pages 后触发 Bark / 飞书推送
    push_payload = _build_notification_payload(report_date, digest, news_bundle)
    (reports_dir / "latest_push.json").write_text(
        json.dumps(push_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("[4/4] 生成完毕：")
    print(f"      HTML: {html_path}")
    print(f"      LATEST: {latest_html_path}")
    print(f"      MD: {md_path}")


if __name__ == "__main__":
    main()
