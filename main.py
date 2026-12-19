"""主入口（三级情报漏斗架构）：
第 1 级：官方带导语 RSS + 定向 RSS 并发抓取 -> 7天跨日硬去重 -> 摘要升级合并 -> 客观多媒共振标注；
第 2 级：独立 DeepSeek 选题主编通读全量 ~140 条候选 + 近 3 天历史台账，语义聚类并精选今日定稿事件簇；
第 3 级：定向补抓公开正文 + 首席主笔锚定多方原文导语撰写深度精读 -> 渲染手机版 HTML/MD 并更新历史记忆库。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

import yaml

from src.ai_digest import generate_daily_digest, translate_quick_briefs
from src.article_fetcher import enrich_items_with_fulltext
from src.fetcher import fetch_all_news
from src.history import load_prior_history, save_today_history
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
    history_path = reports_dir / "seen_history.json"

    now_bjt = datetime.now(BJT)
    report_date = now_bjt.strftime("%Y-%m-%d")
    generated_at_bjt = now_bjt.strftime("%Y-%m-%d %H:%M")
    memory_days = int(config.get("project", {}).get("history_memory_days", 7))

    prior_history = load_prior_history(
        history_path=history_path,
        current_date=report_date,
        memory_days=memory_days,
    )

    print(f"[1/4] 第1级清洗：并发抓取官方一手导语 RSS 与定向信源（{report_date}）...")
    news_bundle = fetch_all_news(config, prior_history=prior_history)
    meta = news_bundle["meta"]
    total_candidates = (
        len(news_bundle["china_politics"])
        + len(news_bundle["china"])
        + len(news_bundle["global"])
        + len(news_bundle["ai"])
    )
    print(
        f"      抓取完成：成功 {meta['ok_feeds']}/{meta['total_feeds']} 个信源 | "
        f"全量净候选 {total_candidates} 条 (中国政局 {len(news_bundle['china_politics'])} / "
        f"涉华 {len(news_bundle['china'])} / 全球 {len(news_bundle['global'])} / AI与通信 {len(news_bundle['ai'])}) | "
        f"带官方导语 {meta['with_summary_count']} 条 | 跨日过滤旧文 {meta['skipped_by_history']} 条"
    )

    failed_feeds = [s for s in meta.get("feed_stats", []) if not s.get("ok") or s.get("count", 0) == 0]
    if failed_feeds:
        print("      [信源告警] 以下信源本次未返回数据：" + ", ".join(f"{s['name']}({s['error'] or '0条'})" for s in failed_feeds[:6]))

    print("[2/4] 第2+3级精编：执行 AI 选题会聚类 -> 并发双批主笔撰稿 -> 增量原文速览编译...")
    digest = generate_daily_digest(
        news_bundle=news_bundle,
        report_date=report_date,
        recent_events=prior_history.get("recent_events", []),
        personalization=config.get("personalization"),
    )
    runtime_ctx = digest.pop("_runtime", {}) if isinstance(digest, dict) else {}
    used_urls = runtime_ctx.get("used_urls", set())
    cached_fulltext = runtime_ctx.get("cached_fulltext", {})

    if digest:
        print(
            f"      AI 主笔定稿：中国政局 {len(digest.get('china_politics', []))} 篇 / "
            f"海外看中国 {len(digest.get('china_focus', []))} 篇 / "
            f"全球要闻 {len(digest.get('global_headlines', []))} 篇 / "
            f"AI与通信前沿 {len(digest.get('ai_frontier', []))} 篇"
        )
        save_today_history(
            history_path=history_path,
            current_date=report_date,
            digest=digest,
            memory_days=memory_days,
        )
    else:
        print("      将使用原始筛选新闻降级生成日报。")

    brief_limit = int(config.get("limits", {}).get("quick_brief_count", 15))
    raw_briefs = select_quick_briefs(news_bundle, limit=brief_limit, exclude_urls=used_urls)
    for it in raw_briefs:
        if it.get("url") in cached_fulltext:
            it["raw_full_text"] = cached_fulltext[it["url"]]
    raw_briefs = enrich_items_with_fulltext(raw_briefs, max_articles=6)
    fulltext_fetched = sum(1 for x in raw_briefs if x.get("raw_full_text"))
    print(f"      原文速览公开全文直连抓取：{fulltext_fetched} 篇（其余付费墙权威信源基于官方导语编译）")
    quick_briefs = translate_quick_briefs(raw_briefs)
    full_translated = sum(1 for x in quick_briefs if x.get("is_full_translation"))
    summary_translated = sum(1 for x in quick_briefs if x.get("zh_detail"))
    print(f"      原文速览中文编译：完整全文译文 {full_translated} 篇 + 权威摘要编译 {summary_translated} 篇")

    print("[3/4] 正在渲染手机版 HTML、Markdown 与历史归档...")
    html_path = reports_dir / f"{report_date}.html"
    md_path = reports_dir / f"{report_date}.md"
    latest_html_path = reports_dir / "latest.html"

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

    push_payload = _build_notification_payload(report_date, digest, news_bundle)
    (reports_dir / "latest_push.json").write_text(
        json.dumps(push_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("[4/4] 生成完毕：")
    print(f"      HTML: {html_path}")
    print(f"      LATEST: {latest_html_path}")
    print(f"      MD: {md_path}")
    print(f"      HISTORY: {history_path}")


if __name__ == "__main__":
    main()
