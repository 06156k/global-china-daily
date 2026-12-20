"""手机端旗舰级阅读体验渲染器（对标财新 / 经济学人 Espresso / 微信读书 / Apple News）：
- 三套专业配色主题：纸感日间（Light）、护眼羊皮纸（Sepia）、OLED 纯黑深色（Dark）
- 三档字号调节：标准 / 偏大 / 极大（无闪烁首屏预加载）
- 国民级交互：顶部阅读进度条、毛玻璃吸顶导航、仅看关注雷达切换、站内实时搜索、折叠信源、已读标记、返回顶部、底部上/下一期与抽屉式往期归档
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _esc(text: Any) -> str:
    return html.escape(str(text or ""), quote=True)


def _format_rich_text(text: Any) -> str:
    """先做 HTML 转义防止 XSS，再将 **关键词** 渲染为清晰的醒目加粗。"""
    escaped = _esc(text)
    return re.sub(r"\*\*(.+?)\*\*", r'<strong class="fact-hl">\1</strong>', escaped)


def _render_source_pills(sources: List[str]) -> str:
    if not sources:
        return ""
    return "".join(f'<span class="src-pill">{_esc(s)}</span>' for s in sources[:4])


def _render_ref_accordion(refs: List[Dict[str, str]]) -> str:
    if not refs:
        return ""
    links = []
    for r in refs[:4]:
        url = r.get("url", "")
        src = r.get("source", "外媒")
        title = r.get("title", "")
        if url:
            label = f"{src}：{title[:36]}…" if len(title) > 36 else f"{src}：{title}" if title else f"{src} 原文"
            links.append(
                f'<a class="ref-link interactive-tap" href="{_esc(url)}" target="_blank" rel="noopener noreferrer">'
                f'<span>{_esc(label)}</span><span class="ref-arrow">↗</span></a>'
            )
    if not links:
        return ""
    return (
        '<details class="ref-accordion">'
        f'<summary class="ref-trigger interactive-tap"><span>参考信源 ({len(links)})</span>'
        '<span class="ref-chev" aria-hidden="true">▾</span></summary>'
        f'<div class="ref-list">{"".join(links)}</div>'
        "</details>"
    )


def _render_cross_threads(threads: List[Dict[str, Any]]) -> str:
    if not threads:
        return ""
    cards: List[str] = []
    for idx, th in enumerate(threads, start=1):
        title = _esc(th.get("title", ""))
        tag = _esc(th.get("signal_tag", "局势暗线"))
        linked = th.get("linked_events") or []
        linked_html = "".join(f'<span class="thread-link-pill">↳ {_esc(ev)}</span>' for ev in linked[:3])
        analysis = _format_rich_text(th.get("analysis", ""))
        cards.append(
            f"""
            <article class="news-card thread-card" data-radar="true">
              <div class="card-meta">
                <div class="meta-left">
                  <span class="card-num">0{idx}</span>
                  <span class="topic-tag tag-thread">{tag}</span>
                </div>
              </div>
              <h3 class="card-title">{title}</h3>
              {f'<div class="thread-links">{linked_html}</div>' if linked_html else ''}
              <p class="card-body">{analysis}</p>
            </article>
            """
        )
    return "\n".join(cards)


def _render_deep_reads(reads: List[Dict[str, Any]]) -> str:
    if not reads:
        return '<div class="empty-tip">今日暂无新增重磅专栏精译。</div>'
    cards: List[str] = []
    for idx, rd in enumerate(reads, start=1):
        title = _esc(rd.get("title", ""))
        tag = _esc(rd.get("tag", "深度专栏"))
        sources_html = _render_source_pills(rd.get("sources") or [])
        thesis = _format_rich_text(rd.get("core_thesis", ""))
        args = _format_rich_text(rd.get("key_arguments", ""))
        stance = _format_rich_text(rd.get("implicit_stance", ""))
        refs_html = _render_ref_accordion(rd.get("references") or [])
        card_id = f"deep-{idx}"
        cards.append(
            f"""
            <article class="news-card" data-card-id="{card_id}" data-radar="false">
              <div class="card-meta">
                <div class="meta-left">
                  <span class="card-num">{idx:02d}</span>
                  <span class="topic-tag tag-deep">{tag}</span>
                </div>
                <button class="read-toggle interactive-tap" type="button" data-read-id="{card_id}" aria-pressed="false" title="标记已读">✓ 已读</button>
              </div>
              <h3 class="card-title">{title}</h3>
              {f'<div class="src-row">{sources_html}</div>' if sources_html else ''}
              {f'<div class="insight-box insight-deep"><div class="insight-label">核心论点</div><p>{thesis}</p></div>' if thesis else ''}
              <p class="card-body">{args}</p>
              {f'<div class="impact-line"><span class="impact-tag">立场与盲区</span>{stance}</div>' if stance else ''}
              {refs_html}
            </article>
            """
        )
    return "\n".join(cards)


def _render_upcoming_calendar(events: List[Dict[str, Any]]) -> str:
    if not events:
        return ""
    rows: List[str] = []
    for ev in events:
        dt = _esc(ev.get("date_hint", "近期"))
        title = _esc(ev.get("event", ""))
        why = _esc(ev.get("why_watch", ""))
        rows.append(
            f"""
            <div class="cal-row">
              <span class="cal-date">{dt}</span>
              <div class="cal-body">
                <div class="cal-title">{title}</div>
                {f'<div class="cal-why">{why}</div>' if why else ''}
              </div>
            </div>
            """
        )
    return f'<div class="cal-list">{"".join(rows)}</div>'


def _render_article_cards(
    articles: List[Dict[str, Any]],
    section_type: str,
) -> str:
    if not articles:
        return '<div class="empty-tip">今日该板块暂无新增深度条目。</div>'

    cards_html: List[str] = []
    for idx, art in enumerate(articles, start=1):
        title = _esc(art.get("title", "未命名报道"))
        tag = _esc(art.get("tag", ""))
        sources_html = _render_source_pills(art.get("sources") or [])
        wl_hits = art.get("watchlist_hits") or []
        is_radar = "true" if wl_hits else "false"
        wl_html = (
            f'<span class="wl-badge">★ 关注 · {_esc("/".join(wl_hits[:2]))}</span>'
            if wl_hits
            else ""
        )
        fact = _format_rich_text(art.get("fact_detail", ""))
        refs_html = _render_ref_accordion(art.get("references") or [])
        card_id = f"{section_type}-{idx}"

        if section_type in ("china", "politics"):
            angle = _format_rich_text(art.get("media_angle", ""))
            impact = _format_rich_text(art.get("impact", ""))
            insight_block = ""
            if angle:
                insight_block += (
                    f'<div class="insight-box insight-{section_type}">'
                    '<div class="insight-label">外媒视角与口径</div>'
                    f"<p>{angle}</p></div>"
                )
            if impact:
                insight_block += (
                    '<div class="impact-line">'
                    f'<span class="impact-tag">后续观察</span>{impact}</div>'
                )
        elif section_type == "global":
            why = _format_rich_text(art.get("why_it_matters") or "")
            impact = _format_rich_text(art.get("impact") or "")
            insight_block = (
                '<div class="insight-box insight-global">'
                '<div class="insight-label">为何重要 · 外溢影响</div>'
                f"<p>{why}</p></div>"
            ) if why else ""
            if impact:
                insight_block += (
                    '<div class="impact-line">'
                    f'<span class="impact-tag">关键观察</span>{impact}</div>'
                )
        else:  # ai
            takeaway = _format_rich_text(art.get("tech_takeaway") or "")
            impact = _format_rich_text(art.get("impact") or "")
            insight_block = (
                '<div class="insight-box insight-ai">'
                '<div class="insight-label">技术与产业信号</div>'
                f"<p>{takeaway}</p></div>"
            ) if takeaway else ""
            if impact:
                insight_block += (
                    '<div class="impact-line">'
                    f'<span class="impact-tag">边界与风险</span>{impact}</div>'
                )

        cards_html.append(
            f"""
            <article class="news-card" data-card-id="{card_id}" data-radar="{is_radar}">
              <div class="card-meta">
                <div class="meta-left">
                  <span class="card-num">{idx:02d}</span>
                  {f'<span class="topic-tag tag-{section_type}">{tag}</span>' if tag else ''}
                  {wl_html}
                </div>
                <button class="read-toggle interactive-tap" type="button" data-read-id="{card_id}" aria-pressed="false" title="标记已读">✓ 已读</button>
              </div>
              <h3 class="card-title">{title}</h3>
              {f'<div class="src-row">{sources_html}</div>' if sources_html else ''}
              <p class="card-body">{fact}</p>
              {insight_block}
              {refs_html}
            </article>
            """
        )
    return "\n".join(cards_html)


def _render_fallback_cards(items: List[Dict[str, Any]], section_type: str) -> str:
    if not items:
        return '<div class="empty-tip">暂无抓取条目。</div>'
    cards: List[str] = []
    for idx, it in enumerate(items[:8], start=1):
        summary = _esc(it.get("summary", ""))
        card_id = f"fb-{section_type}-{idx}"
        cards.append(
            f"""
            <article class="news-card" data-card-id="{card_id}" data-radar="false">
              <div class="card-meta">
                <div class="meta-left">
                  <span class="card-num">{idx:02d}</span>
                  <span class="topic-tag tag-{section_type}">{_esc(it.get('region', '外媒'))}</span>
                </div>
                <span class="src-pill">{_esc(it.get('source', ''))}</span>
              </div>
              <h3 class="card-title">{_esc(it.get('title', ''))}</h3>
              {f'<p class="card-body">{summary}</p>' if summary else ''}
              <div class="ref-single">
                <a class="ref-link interactive-tap" href="{_esc(it.get('url', '#'))}" target="_blank" rel="noopener noreferrer">
                  <span>阅读外媒原文</span><span class="ref-arrow">↗</span>
                </a>
              </div>
            </article>
            """
        )
    return "\n".join(cards)


def select_quick_briefs(
    news_bundle: Dict[str, Any],
    limit: int = 15,
    exclude_urls: Optional[set[str]] = None,
) -> List[Dict[str, Any]]:
    """从各大板块挑选尚未入选深度精读的增量外媒原报道，用于「原文速览」列表。"""
    excluded = exclude_urls or set()
    combined: List[Dict[str, Any]] = []
    label_map = {
        "china_politics": ("政局", "politics"),
        "china": ("涉华", "china"),
        "global": ("全球", "global"),
        "ai": ("AI", "ai"),
    }
    for cat in ("china_politics", "china", "global", "ai"):
        added = 0
        for it in news_bundle.get(cat, []):
            if it.get("url") and it["url"] in excluded:
                continue
            copy_it = dict(it)
            copy_it["_cat_label"], copy_it["_cat_cls"] = label_map[cat]
            combined.append(copy_it)
            added += 1
            if added >= 6:
                break
    combined.sort(key=lambda x: x.get("score", 0), reverse=True)
    return combined[:limit]


def _render_quick_briefs(
    news_bundle: Dict[str, Any],
    limit: int = 15,
    quick_briefs: Optional[List[Dict[str, Any]]] = None,
) -> str:
    items = quick_briefs if quick_briefs is not None else select_quick_briefs(news_bundle, limit=limit)
    rows: List[str] = []
    for it in items:
        cat_label = it.get("_cat_label", "外媒")
        cat_cls = it.get("_cat_cls", "global")
        orig_title = _esc(it.get("title", ""))
        zh_title = _esc(it.get("zh_title", ""))
        zh_detail = _esc(it.get("zh_detail", ""))
        key_point = _esc(it.get("key_point", ""))
        raw_summary = _esc(it.get("summary", ""))
        url = _esc(it.get("url", "#"))
        src = _esc(it.get("source", ""))
        pub_time = _esc(it.get("published_str", ""))

        display_title = zh_title or orig_title
        orig_sub = f'<div class="brief-orig">{orig_title}</div>' if zh_title and zh_title != orig_title else ""
        is_full = bool(it.get("is_full_translation") and it.get("zh_full_paragraphs"))
        mode_tag = (
            '<span class="brief-mode mode-full">完整全文译文</span>'
            if is_full
            else '<span class="brief-mode mode-digest">权威摘要编译</span>'
        )
        if is_full:
            body_html = "".join(
                f'<p class="brief-detail">{_esc(p)}</p>' for p in it["zh_full_paragraphs"]
            )
        else:
            detail_text = zh_detail or raw_summary or "点击下方链接可查看外媒原文报道。"
            body_html = f'<p class="brief-detail">{detail_text}</p>'

        key_point_html = (
            f'<div class="brief-kp"><strong>核心看点：</strong>{key_point}</div>'
            if key_point
            else ""
        )

        rows.append(
            f"""
            <details class="brief-item" data-radar="false">
              <summary class="brief-summary interactive-tap">
                <div class="brief-top">
                  <span class="mini-badge badge-{cat_cls}">{cat_label}</span>
                  {mode_tag}
                  <span class="brief-src">{src}</span>
                  <span class="brief-time">{pub_time}</span>
                  <span class="brief-chevron" aria-hidden="true">▾</span>
                </div>
                <div class="brief-title">{display_title}</div>
                {orig_sub}
              </summary>
              <div class="brief-expand">
                {key_point_html}
                {body_html}
                <div class="brief-actions">
                  <a class="ref-link interactive-tap" href="{url}" target="_blank" rel="noopener noreferrer">
                    <span>查看 {src} 原文</span><span class="ref-arrow">↗</span>
                  </a>
                </div>
              </div>
            </details>
            """
        )
    return "\n".join(rows)


def update_archive_index(reports_dir: Path, max_days: int = 30) -> List[Dict[str, str]]:
    """扫描 reports 目录下的 YYYY-MM-DD.html 生成 archive.json，供手机端往期归档抽屉切换。"""
    entries: List[Dict[str, str]] = []
    for path in sorted(reports_dir.glob("????-??-??.html"), reverse=True):
        date_str = path.stem
        entries.append({"date": date_str, "file": f"{date_str}.html"})
    entries = entries[:max_days]
    archive_file = reports_dir / "archive.json"
    archive_file.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    return entries


def _compute_prev_next(
    archive_dates: List[Dict[str, str]],
    report_date: str,
) -> Tuple[Optional[Dict[str, str]], Optional[Dict[str, str]]]:
    """根据降序排列的 archive_dates 计算上一期（更早）和下一期（更新）。"""
    idx = next((i for i, item in enumerate(archive_dates) if item.get("date") == report_date), -1)
    if idx == -1:
        prev_item = archive_dates[0] if archive_dates and archive_dates[0].get("date") != report_date else None
        return prev_item, None
    prev_item = archive_dates[idx + 1] if idx + 1 < len(archive_dates) else None
    next_item = archive_dates[idx - 1] if idx - 1 >= 0 else None
    return prev_item, next_item


def _estimate_reading_minutes(digest: Optional[Dict[str, Any]], fallback_count: int) -> int:
    if not digest:
        return max(3, fallback_count // 3)
    chars = 0
    for th in digest.get("cross_threads") or []:
        chars += len(th.get("title", "")) + len(th.get("analysis", ""))
    for key in ("china_politics", "china_focus", "global_headlines", "ai_frontier", "deep_reads"):
        for art in digest.get(key) or []:
            chars += len(art.get("title", "")) + len(art.get("fact_detail", "")) + len(art.get("key_arguments", ""))
            chars += len(art.get("media_angle", "")) + len(art.get("why_it_matters", "")) + len(art.get("tech_takeaway", ""))
    return max(3, round(chars / 420))


def render_html_report(
    report_date: str,
    generated_at_bjt: str,
    config: Dict[str, Any],
    news_bundle: Dict[str, Any],
    digest: Optional[Dict[str, Any]],
    archive_dates: List[Dict[str, str]],
    quick_briefs: Optional[List[Dict[str, Any]]] = None,
) -> str:
    proj = config.get("project", {})
    site_title = _esc(proj.get("name", "海外视野 · 每日全球与涉华精读"))
    subtitle = _esc(proj.get("subtitle", "中国政局 × 涉华经贸外交 × 全球要闻 × AI 与通信前沿"))
    meta = news_bundle.get("meta", {})
    ok_feeds = meta.get("ok_feeds", 0)
    total_feeds = meta.get("total_feeds", 0)

    is_ai_mode = digest is not None
    if is_ai_mode:
        threads_list = digest.get("cross_threads") or []
        threads_html = _render_cross_threads(threads_list)
        politics_html = _render_article_cards(digest.get("china_politics") or [], "politics")
        china_html = _render_article_cards(digest.get("china_focus") or [], "china")
        global_html = _render_article_cards(digest.get("global_headlines") or [], "global")
        ai_html = _render_article_cards(digest.get("ai_frontier") or [], "ai")
        deep_list = digest.get("deep_reads") or []
        deep_html = _render_deep_reads(deep_list)
        cal_list = digest.get("upcoming_calendar") or []
        cal_html = _render_upcoming_calendar(cal_list)
        threads_count = len(threads_list)
        politics_count = len(digest.get("china_politics") or [])
        china_count = len(digest.get("china_focus") or [])
        global_count = len(digest.get("global_headlines") or [])
        ai_count = len(digest.get("ai_frontier") or [])
        deep_count = len(deep_list)
        radar_count = sum(
            1
            for sec in ("china_politics", "china_focus", "global_headlines", "ai_frontier")
            for art in (digest.get(sec) or [])
            if art.get("watchlist_hits")
        )
    else:
        threads_html = ""
        politics_html = _render_fallback_cards(news_bundle.get("china_politics", []), "politics")
        china_html = _render_fallback_cards(news_bundle.get("china", []), "china")
        global_html = _render_fallback_cards(news_bundle.get("global", []), "global")
        ai_html = _render_fallback_cards(news_bundle.get("ai", []), "ai")
        deep_html = ""
        cal_html = ""
        threads_count = 0
        politics_count = min(8, len(news_bundle.get("china_politics", [])))
        china_count = min(8, len(news_bundle.get("china", [])))
        global_count = min(8, len(news_bundle.get("global", [])))
        ai_count = min(8, len(news_bundle.get("ai", [])))
        deep_count = 0
        radar_count = 0

    total_deep = politics_count + china_count + global_count + ai_count + deep_count
    est_mins = _estimate_reading_minutes(digest, total_deep)
    quick_briefs_html = _render_quick_briefs(
        news_bundle,
        limit=int(config.get("limits", {}).get("quick_brief_count", 15)),
        quick_briefs=quick_briefs,
    )

    prev_item, next_item = _compute_prev_next(archive_dates, report_date)
    prev_btn_html = (
        f'<a class="page-nav-btn interactive-tap" href="{_esc(prev_item["file"])}">← 上一期 ({_esc(prev_item["date"][5:])})</a>'
        if prev_item
        else '<span class="page-nav-btn is-disabled">← 已是首期</span>'
    )
    next_btn_html = (
        f'<a class="page-nav-btn interactive-tap" href="{_esc(next_item["file"])}">下一期 ({_esc(next_item["date"][5:])}) →</a>'
        if next_item
        else '<a class="page-nav-btn is-disabled" href="index.html">已是最新 →</a>'
    )

    archive_rows_html = []
    for item in archive_dates:
        d = item["date"]
        is_cur = d == report_date
        cur_cls = " is-current" if is_cur else ""
        cur_badge = '<span class="archive-cur-tag">当前</span>' if is_cur else ""
        archive_rows_html.append(
            f'<a class="archive-row interactive-tap{cur_cls}" href="{_esc(item["file"])}">'
            f'<span>{_esc(d)}</span>{cur_badge}</a>'
        )
    archive_drawer_list = "\n".join(archive_rows_html) if archive_rows_html else '<div class="empty-tip">暂无历史归档。</div>'

    mode_badge = "DeepSeek 个性化精读" if is_ai_mode else "原始快讯降级版"
    feed_names: List[str] = []
    for cat_feeds in (config.get("feeds") or {}).values():
        for fcfg in cat_feeds or []:
            fn = fcfg.get("name", "")
            if fn and fn not in feed_names:
                feed_names.append(fn)
    footer_sources = " · ".join(feed_names) if feed_names else "Reuters · AP · FT · Bloomberg · NYT · WSJ · BBC · The Economist · Nikkei Asia · SCMP · 联合早报 · Al Jazeera · MIT Tech Review · TechCrunch · The Verge · Light Reading · RCR Wireless"

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light" data-size="sm">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="default" />
  <meta name="apple-mobile-web-app-title" content="海外视野日报" />
  <link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png" />
  <link rel="icon" type="image/png" sizes="180x180" href="apple-touch-icon.png" />
  <link rel="manifest" href="manifest.webmanifest" />
  <meta id="metaThemeColor" name="theme-color" content="#F5F4F0" />
  <title>{site_title} · {_esc(report_date)}</title>
  <script>
    (function () {{
      try {{
        var t = localStorage.getItem('gcd_theme');
        if (!t && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) t = 'dark';
        if (t === 'dark' || t === 'sepia' || t === 'light') {{
          document.documentElement.setAttribute('data-theme', t);
          var mc = document.getElementById('metaThemeColor');
          if (mc) mc.setAttribute('content', t === 'dark' ? '#000000' : (t === 'sepia' ? '#EDE5D4' : '#F5F4F0'));
        }}
        var s = localStorage.getItem('gcd_size');
        if (s === 'sm' || s === 'md' || s === 'lg') {{
          document.documentElement.setAttribute('data-size', s);
        }}
      }} catch (e) {{}}
    }})();
  </script>
  <style>
    :root, [data-theme="light"] {{
      --bg-canvas: #F5F4F0;
      --bg-card: #FFFFFF;
      --bg-subtle: #F9F8F5;
      --bg-glass: rgba(245, 244, 240, 0.86);
      --text-primary: #18181B;
      --text-body: #27272A;
      --text-muted: #6B7280;
      --border-hairline: rgba(24, 24, 27, 0.09);
      --shadow-card: 0 1px 3px rgba(24, 24, 27, 0.05), 0 1px 2px rgba(24, 24, 27, 0.02);
      --accent-primary: #C81E1E;
      --accent-radar: #B45309;
      --accent-radar-bg: #FEF3C7;
      --politics: #92400E;
      --politics-bg: rgba(146, 64, 14, 0.08);
      --china: #9F1239;
      --china-bg: rgba(159, 18, 57, 0.08);
      --global: #1E3A8A;
      --global-bg: rgba(30, 58, 138, 0.08);
      --ai: #4338CA;
      --ai-bg: rgba(67, 56, 202, 0.08);
      --thread: #0F766E;
      --thread-bg: rgba(15, 118, 110, 0.08);
      --deep: #6D28D9;
      --deep-bg: rgba(109, 40, 217, 0.08);
      --mode-full-bg: #E7F6EC;
      --mode-full-fg: #166534;
    }}
    [data-theme="sepia"] {{
      --bg-canvas: #EDE5D4;
      --bg-card: #FBF8F0;
      --bg-subtle: #F3ECE0;
      --bg-glass: rgba(237, 229, 212, 0.88);
      --text-primary: #2C241E;
      --text-body: #3D332B;
      --text-muted: #75685A;
      --border-hairline: rgba(61, 51, 43, 0.11);
      --shadow-card: 0 1px 3px rgba(44, 36, 30, 0.06);
      --accent-primary: #A83226;
      --accent-radar: #9A5B13;
      --accent-radar-bg: rgba(154, 91, 19, 0.13);
      --politics: #854D0E;
      --politics-bg: rgba(133, 77, 14, 0.10);
      --china: #9F1239;
      --china-bg: rgba(159, 18, 57, 0.09);
      --global: #1E3A5F;
      --global-bg: rgba(30, 58, 95, 0.09);
      --ai: #4C1D95;
      --ai-bg: rgba(76, 29, 149, 0.09);
      --thread: #115E59;
      --thread-bg: rgba(17, 94, 89, 0.09);
      --deep: #5B21B6;
      --deep-bg: rgba(91, 33, 182, 0.09);
      --mode-full-bg: rgba(22, 101, 52, 0.12);
      --mode-full-fg: #166534;
    }}
    [data-theme="dark"] {{
      --bg-canvas: #000000;
      --bg-card: #121316;
      --bg-subtle: #1A1C21;
      --bg-glass: rgba(0, 0, 0, 0.84);
      --text-primary: #E4E4E7;
      --text-body: #D4D4D8;
      --text-muted: #8E8E93;
      --border-hairline: rgba(255, 255, 255, 0.10);
      --shadow-card: none;
      --accent-primary: #EF5350;
      --accent-radar: #F59E0B;
      --accent-radar-bg: rgba(245, 158, 11, 0.16);
      --politics: #FCD34D;
      --politics-bg: rgba(245, 158, 11, 0.16);
      --china: #FDA4AF;
      --china-bg: rgba(244, 63, 94, 0.16);
      --global: #93C5FD;
      --global-bg: rgba(59, 130, 246, 0.16);
      --ai: #A5B4FC;
      --ai-bg: rgba(99, 102, 241, 0.16);
      --thread: #5EEAD4;
      --thread-bg: rgba(20, 184, 166, 0.16);
      --deep: #C4B5FD;
      --deep-bg: rgba(139, 92, 246, 0.16);
      --mode-full-bg: rgba(34, 197, 94, 0.16);
      --mode-full-fg: #86EFAC;
    }}

    :root, [data-size="sm"] {{
      --fs-body: 16px;
      --fs-headline: 18.5px;
    }}
    [data-size="md"] {{
      --fs-body: 17.5px;
      --fs-headline: 20px;
    }}
    [data-size="lg"] {{
      --fs-body: 19px;
      --fs-headline: 21.5px;
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", "HarmonyOS Sans SC", Roboto, "Helvetica Neue", sans-serif;
      background: var(--bg-canvas);
      color: var(--text-primary);
      line-height: 1.75;
      -webkit-font-smoothing: antialiased;
      padding-top: env(safe-area-inset-top);
      padding-bottom: calc(40px + env(safe-area-inset-bottom));
      transition: background-color 180ms ease, color 180ms ease;
    }}
    .container {{
      max-width: 680px;
      margin: 0 auto;
      padding: 0 14px;
    }}
    .interactive-tap {{
      -webkit-tap-highlight-color: transparent;
      transition: transform 120ms ease, opacity 120ms ease;
    }}
    .interactive-tap:active {{ transform: scale(0.98); }}

    /* Top Reading Progress Bar */
    .progress-bar {{
      position: fixed;
      top: 0;
      left: 0;
      width: 100%;
      height: 2.5px;
      background: var(--accent-primary);
      transform-origin: left center;
      transform: scaleX(0);
      z-index: 60;
      pointer-events: none;
    }}

    /* Compact Editorial Masthead */
    .masthead {{
      padding: 16px 0 12px;
      border-bottom: 1.5px solid var(--text-primary);
    }}
    .masthead-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 6px;
    }}
    .issue-badge {{
      font-size: 12px;
      font-weight: 600;
      color: var(--accent-primary);
      font-variant-numeric: tabular-nums;
      letter-spacing: 0.02em;
    }}
    .masthead-actions {{
      display: flex;
      align-items: center;
      gap: 6px;
    }}
    .ctrl-btn {{
      min-height: 36px;
      padding: 0 11px;
      border-radius: 999px;
      border: 1px solid var(--border-hairline);
      background: var(--bg-card);
      color: var(--text-primary);
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 4px;
    }}
    .masthead h1 {{
      font-family: "New York", "Songti SC", "Noto Serif SC", Georgia, serif;
      font-size: 22px;
      font-weight: 750;
      line-height: 1.25;
      letter-spacing: -0.01em;
      margin-bottom: 3px;
    }}
    .masthead-sub {{
      font-size: 12.5px;
      color: var(--text-muted);
      font-variant-numeric: tabular-nums;
    }}

    /* Reading Settings Popover */
    .settings-panel {{
      display: none;
      margin-top: 10px;
      padding: 12px 14px;
      background: var(--bg-card);
      border: 1px solid var(--border-hairline);
      border-radius: 14px;
      box-shadow: var(--shadow-card);
    }}
    .settings-panel.is-open {{ display: block; }}
    .setting-row {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }}
    .setting-row + .setting-row {{ margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border-hairline); }}
    .setting-label {{
      font-size: 12.5px;
      font-weight: 600;
      color: var(--text-muted);
      white-space: nowrap;
    }}
    .seg-group {{
      display: flex;
      background: var(--bg-subtle);
      border: 1px solid var(--border-hairline);
      border-radius: 10px;
      padding: 3px;
      gap: 3px;
    }}
    .seg-btn {{
      min-height: 32px;
      padding: 0 11px;
      border: none;
      border-radius: 7px;
      background: transparent;
      color: var(--text-muted);
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
    }}
    .seg-btn.active {{
      background: var(--bg-card);
      color: var(--text-primary);
      box-shadow: 0 1px 2px rgba(0,0,0,0.08);
    }}

    /* Pure CSS Tabs + Sticky Frosted Glass Nav */
    .tab-radio {{
      position: absolute;
      opacity: 0;
      pointer-events: none;
    }}
    .nav-bar {{
      position: sticky;
      top: 0;
      z-index: 40;
      background: var(--bg-glass);
      backdrop-filter: blur(16px) saturate(180%);
      -webkit-backdrop-filter: blur(16px) saturate(180%);
      margin: 0 -14px 14px;
      padding: 8px 14px;
      border-bottom: 1px solid var(--border-hairline);
    }}
    .tabs {{
      display: flex;
      gap: 6px;
      overflow-x: auto;
      scrollbar-width: none;
      -webkit-overflow-scrolling: touch;
      align-items: center;
    }}
    .tabs::-webkit-scrollbar {{ display: none; }}
    .tab-btn {{
      flex: 0 0 auto;
      min-height: 38px;
      display: inline-flex;
      align-items: center;
      border: 1px solid var(--border-hairline);
      background: var(--bg-card);
      color: var(--text-muted);
      font-size: 13px;
      font-weight: 600;
      padding: 0 13px;
      border-radius: 999px;
      cursor: pointer;
      user-select: none;
    }}
    #tab-all:checked ~ .nav-bar label[for="tab-all"],
    #tab-threads:checked ~ .nav-bar label[for="tab-threads"],
    #tab-politics:checked ~ .nav-bar label[for="tab-politics"],
    #tab-china:checked ~ .nav-bar label[for="tab-china"],
    #tab-global:checked ~ .nav-bar label[for="tab-global"],
    #tab-ai:checked ~ .nav-bar label[for="tab-ai"],
    #tab-deep:checked ~ .nav-bar label[for="tab-deep"],
    #tab-briefs:checked ~ .nav-bar label[for="tab-briefs"] {{
      background: var(--text-primary);
      color: var(--bg-canvas);
      border-color: var(--text-primary);
    }}
    #tab-threads:checked ~ .section-block:not([data-section="threads"]),
    #tab-politics:checked ~ .section-block:not([data-section="politics"]),
    #tab-china:checked ~ .section-block:not([data-section="china"]),
    #tab-global:checked ~ .section-block:not([data-section="global"]),
    #tab-ai:checked ~ .section-block:not([data-section="ai"]),
    #tab-deep:checked ~ .section-block:not([data-section="deep"]),
    #tab-briefs:checked ~ .section-block:not([data-section="briefs"]) {{
      display: none;
    }}

    /* Search & Radar Filter Row */
    .filter-row {{
      display: flex;
      gap: 8px;
      margin-top: 8px;
      align-items: center;
    }}
    .search-input {{
      flex: 1 1 auto;
      min-height: 36px;
      background: var(--bg-card);
      color: var(--text-primary);
      border: 1px solid var(--border-hairline);
      border-radius: 10px;
      padding: 0 12px;
      font-size: 13px;
      outline: none;
    }}
    .search-input:focus {{ border-color: var(--text-primary); }}
    .radar-filter-btn {{
      flex: 0 0 auto;
      min-height: 36px;
      padding: 0 11px;
      border-radius: 10px;
      border: 1px solid var(--border-hairline);
      background: var(--bg-card);
      color: var(--accent-radar);
      font-size: 12.5px;
      font-weight: 650;
      cursor: pointer;
      white-space: nowrap;
    }}
    .radar-filter-btn.is-active {{
      background: var(--accent-radar-bg);
      border-color: var(--accent-radar);
    }}
    main[data-filter="radar"] .news-card:not([data-radar="true"]),
    main[data-filter="radar"] .brief-item:not([data-radar="true"]),
    main[data-filter="radar"] .section-block[data-section="briefs"] {{
      display: none;
    }}

    /* Overview Card */
    .overview-card {{
      background: var(--bg-card);
      border: 1px solid var(--border-hairline);
      border-radius: 14px;
      padding: 16px;
      box-shadow: var(--shadow-card);
      margin-bottom: 20px;
    }}
    .overview-kicker {{
      font-size: 11.5px;
      font-weight: 750;
      letter-spacing: 0.06em;
      color: var(--accent-primary);
      margin-bottom: 6px;
    }}
    .overview-text {{
      font-size: var(--fs-body);
      color: var(--text-body);
      line-height: 1.72;
      margin-bottom: 12px;
    }}
    .highlights-box {{
      background: var(--bg-subtle);
      border-radius: 10px;
      padding: 11px 13px;
      border-left: 3px solid var(--accent-primary);
    }}
    .highlights-title {{
      font-size: 12px;
      font-weight: 700;
      color: var(--text-muted);
      margin-bottom: 5px;
    }}
    .highlights-list {{
      padding-left: 17px;
      font-size: calc(var(--fs-body) - 1.5px);
      line-height: 1.62;
      color: var(--text-body);
    }}
    .highlights-list li {{ margin-bottom: 4px; }}
    .highlights-list li:last-child {{ margin-bottom: 0; }}

    /* Section Headers */
    .section-block {{ margin-bottom: 24px; scroll-margin-top: 98px; }}
    .section-header {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      margin-bottom: 10px;
      padding-bottom: 6px;
      border-bottom: 1.5px solid var(--border-hairline);
    }}
    .section-header.sec-threads {{ border-bottom-color: var(--thread); }}
    .section-header.sec-politics {{ border-bottom-color: var(--politics); }}
    .section-header.sec-china {{ border-bottom-color: var(--china); }}
    .section-header.sec-global {{ border-bottom-color: var(--global); }}
    .section-header.sec-ai {{ border-bottom-color: var(--ai); }}
    .section-header.sec-deep {{ border-bottom-color: var(--deep); }}
    .section-title {{
      font-size: 16.5px;
      font-weight: 750;
      letter-spacing: -0.01em;
    }}
    .sec-threads .section-title {{ color: var(--thread); }}
    .sec-politics .section-title {{ color: var(--politics); }}
    .sec-china .section-title {{ color: var(--china); }}
    .sec-global .section-title {{ color: var(--global); }}
    .sec-ai .section-title {{ color: var(--ai); }}
    .sec-deep .section-title {{ color: var(--deep); }}
    .tag-thread {{ background: var(--thread-bg); color: var(--thread); }}
    .tag-deep {{ background: var(--deep-bg); color: var(--deep); }}
    .insight-deep {{ background: var(--deep-bg); border-left: 3px solid var(--deep); }}
    .insight-deep .insight-label {{ color: var(--deep); }}
    .thread-card {{ border-left: 3px solid var(--thread); }}
    .thread-links {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-bottom: 10px;
    }}
    .thread-link-pill {{
      font-size: 11.5px;
      color: var(--thread);
      background: var(--thread-bg);
      padding: 2px 8px;
      border-radius: 6px;
      font-weight: 600;
    }}
    .cal-list {{
      background: var(--bg-card);
      border: 1px solid var(--border-hairline);
      border-radius: 14px;
      overflow: hidden;
      box-shadow: var(--shadow-card);
    }}
    .cal-row {{
      display: flex;
      gap: 12px;
      padding: 13px 16px;
      border-bottom: 1px solid var(--border-hairline);
      align-items: flex-start;
    }}
    .cal-row:last-child {{ border-bottom: none; }}
    .cal-date {{
      flex: 0 0 auto;
      font-size: 12px;
      font-weight: 700;
      color: var(--accent-primary);
      background: var(--bg-subtle);
      border: 1px solid var(--border-hairline);
      padding: 3px 8px;
      border-radius: 6px;
      font-variant-numeric: tabular-nums;
      min-width: 72px;
      text-align: center;
    }}
    .cal-title {{
      font-size: 14.5px;
      font-weight: 650;
      color: var(--text-primary);
      line-height: 1.4;
      margin-bottom: 3px;
    }}
    .cal-why {{
      font-size: 13px;
      color: var(--text-muted);
      line-height: 1.5;
    }}
    .section-count {{
      font-size: 12px;
      color: var(--text-muted);
      font-variant-numeric: tabular-nums;
    }}

    /* News Cards */
    .news-card {{
      background: var(--bg-card);
      border: 1px solid var(--border-hairline);
      border-radius: 14px;
      padding: 18px 16px;
      margin-bottom: 14px;
      box-shadow: var(--shadow-card);
      transition: opacity 180ms ease;
    }}
    .news-card.is-read {{ opacity: 0.62; }}
    .card-meta {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 8px;
    }}
    .meta-left {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px;
    }}
    .card-num {{
      font-size: 12px;
      font-weight: 750;
      color: var(--text-muted);
      font-variant-numeric: tabular-nums;
    }}
    .topic-tag {{
      font-size: 11.5px;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 6px;
    }}
    .tag-politics {{ background: var(--politics-bg); color: var(--politics); }}
    .tag-china {{ background: var(--china-bg); color: var(--china); }}
    .tag-global {{ background: var(--global-bg); color: var(--global); }}
    .tag-ai {{ background: var(--ai-bg); color: var(--ai); }}
    .wl-badge {{
      font-size: 11px;
      font-weight: 700;
      padding: 2px 7px;
      border-radius: 6px;
      background: var(--accent-radar-bg);
      color: var(--accent-radar);
    }}
    .read-toggle {{
      min-height: 28px;
      padding: 0 9px;
      border-radius: 999px;
      border: 1px solid var(--border-hairline);
      background: transparent;
      color: var(--text-muted);
      font-size: 11.5px;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
    }}
    .news-card.is-read .read-toggle {{
      background: var(--bg-subtle);
      color: var(--text-primary);
      border-color: var(--text-muted);
    }}
    .card-title {{
      font-size: var(--fs-headline);
      font-weight: 700;
      line-height: 1.38;
      letter-spacing: -0.01em;
      margin-bottom: 8px;
      color: var(--text-primary);
    }}
    .src-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
      margin-bottom: 10px;
    }}
    .src-pill {{
      font-size: 11px;
      color: var(--text-muted);
      background: var(--bg-subtle);
      border: 1px solid var(--border-hairline);
      padding: 1px 7px;
      border-radius: 999px;
    }}
    .card-body {{
      font-size: var(--fs-body);
      color: var(--text-body);
      line-height: 1.75;
      text-align: left;
      margin-bottom: 12px;
    }}
    .fact-hl {{
      font-weight: 700;
      color: var(--text-primary);
    }}
    .insight-box {{
      border-radius: 10px;
      padding: 11px 13px;
      margin-bottom: 10px;
      font-size: calc(var(--fs-body) - 1px);
      line-height: 1.65;
      color: var(--text-body);
    }}
    .insight-politics {{ background: var(--politics-bg); border-left: 3px solid var(--politics); }}
    .insight-china {{ background: var(--china-bg); border-left: 3px solid var(--china); }}
    .insight-global {{ background: var(--global-bg); border-left: 3px solid var(--global); }}
    .insight-ai {{ background: var(--ai-bg); border-left: 3px solid var(--ai); }}
    .insight-label {{
      font-size: 11.5px;
      font-weight: 750;
      letter-spacing: 0.03em;
      margin-bottom: 4px;
    }}
    .insight-politics .insight-label {{ color: var(--politics); }}
    .insight-china .insight-label {{ color: var(--china); }}
    .insight-global .insight-label {{ color: var(--global); }}
    .insight-ai .insight-label {{ color: var(--ai); }}
    .impact-line {{
      font-size: calc(var(--fs-body) - 1.5px);
      color: var(--text-body);
      padding: 9px 12px;
      background: var(--bg-subtle);
      border-radius: 8px;
      margin-bottom: 10px;
      line-height: 1.6;
    }}
    .impact-tag {{
      font-weight: 700;
      color: var(--text-primary);
      margin-right: 6px;
    }}

    /* Collapsible Reference Accordion */
    .ref-accordion {{
      border-top: 1px solid var(--border-hairline);
      padding-top: 4px;
    }}
    .ref-trigger {{
      min-height: 40px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 12.5px;
      font-weight: 600;
      color: var(--text-muted);
      cursor: pointer;
      list-style: none;
      user-select: none;
    }}
    .ref-trigger::-webkit-details-marker {{ display: none; }}
    .ref-accordion[open] .ref-chev {{ transform: rotate(180deg); }}
    .ref-list {{
      display: flex;
      flex-direction: column;
      gap: 2px;
      padding-bottom: 4px;
    }}
    .ref-link {{
      min-height: 40px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-size: 13px;
      color: var(--text-muted);
      text-decoration: none;
      padding: 4px 0;
    }}
    .ref-link:hover {{ color: var(--text-primary); }}
    .ref-arrow {{ flex: 0 0 auto; font-size: 12px; }}
    .ref-single {{
      border-top: 1px solid var(--border-hairline);
      padding-top: 4px;
    }}

    /* Quick Briefs */
    .brief-list {{
      background: var(--bg-card);
      border: 1px solid var(--border-hairline);
      border-radius: 14px;
      overflow: hidden;
      box-shadow: var(--shadow-card);
    }}
    .brief-item {{
      border-bottom: 1px solid var(--border-hairline);
      transition: background 150ms ease;
    }}
    .brief-item:last-child {{ border-bottom: none; }}
    .brief-item[open] {{ background: var(--bg-subtle); }}
    .brief-summary {{
      display: block;
      padding: 15px 16px;
      cursor: pointer;
      list-style: none;
      user-select: none;
    }}
    .brief-summary::-webkit-details-marker {{ display: none; }}
    .brief-top {{
      display: flex;
      align-items: center;
      gap: 7px;
      font-size: 11.5px;
      color: var(--text-muted);
      margin-bottom: 6px;
    }}
    .mini-badge {{
      font-weight: 700;
      padding: 1px 6px;
      border-radius: 4px;
      font-size: 11px;
    }}
    .badge-politics {{ background: var(--politics-bg); color: var(--politics); }}
    .badge-china {{ background: var(--china-bg); color: var(--china); }}
    .badge-global {{ background: var(--global-bg); color: var(--global); }}
    .badge-ai {{ background: var(--ai-bg); color: var(--ai); }}
    .brief-mode {{
      font-size: 10.5px;
      font-weight: 650;
      padding: 1px 6px;
      border-radius: 4px;
    }}
    .mode-full {{ background: var(--mode-full-bg); color: var(--mode-full-fg); }}
    .mode-digest {{ background: var(--bg-subtle); color: var(--text-muted); border: 1px solid var(--border-hairline); }}
    .brief-time {{ margin-left: auto; font-variant-numeric: tabular-nums; }}
    .brief-chevron {{
      font-size: 14px;
      color: var(--text-muted);
      transition: transform 200ms ease;
      margin-left: 2px;
    }}
    .brief-item[open] .brief-chevron {{ transform: rotate(180deg); color: var(--text-primary); }}
    .brief-title {{
      font-size: calc(var(--fs-body) - 0.5px);
      font-weight: 650;
      line-height: 1.46;
      color: var(--text-primary);
    }}
    .brief-orig {{
      font-size: 12px;
      line-height: 1.4;
      color: var(--text-muted);
      margin-top: 3px;
    }}
    .brief-expand {{
      padding: 12px 16px 14px;
      border-top: 1px dashed var(--border-hairline);
    }}
    .brief-detail {{
      font-size: calc(var(--fs-body) - 0.5px);
      line-height: 1.72;
      color: var(--text-body);
      text-align: left;
      margin-bottom: 10px;
    }}
    .brief-kp {{
      font-size: calc(var(--fs-body) - 1.5px);
      line-height: 1.58;
      color: var(--text-primary);
      background: var(--bg-card);
      border: 1px solid var(--border-hairline);
      border-left: 3px solid var(--global);
      border-radius: 8px;
      padding: 9px 12px;
      margin-bottom: 10px;
    }}
    .brief-actions {{ display: flex; justify-content: flex-end; }}

    /* Bottom Pagination & Archive Drawer */
    .bottom-nav {{
      display: grid;
      grid-template-columns: 1fr auto 1fr;
      gap: 8px;
      margin: 24px 0 18px;
    }}
    .page-nav-btn {{
      min-height: 46px;
      padding: 0 12px;
      border-radius: 12px;
      border: 1px solid var(--border-hairline);
      background: var(--bg-card);
      color: var(--text-primary);
      font-size: 13px;
      font-weight: 600;
      text-decoration: none;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      box-shadow: var(--shadow-card);
      font-variant-numeric: tabular-nums;
    }}
    .page-nav-btn.is-disabled {{
      opacity: 0.38;
      pointer-events: none;
    }}

    dialog.archive-drawer {{
      margin: auto auto 0;
      width: 100%;
      max-width: 680px;
      max-height: 72dvh;
      border: none;
      border-radius: 20px 20px 0 0;
      background: var(--bg-card);
      color: var(--text-primary);
      padding: 0;
      box-shadow: 0 -8px 30px rgba(0,0,0,0.22);
      overscroll-behavior: contain;
    }}
    dialog.archive-drawer::backdrop {{
      background: rgba(0, 0, 0, 0.45);
      backdrop-filter: blur(3px);
    }}
    .drawer-head {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 14px 18px;
      border-bottom: 1px solid var(--border-hairline);
      position: sticky;
      top: 0;
      background: var(--bg-card);
    }}
    .drawer-title {{ font-size: 15.5px; font-weight: 700; }}
    .drawer-close {{
      width: 36px;
      height: 36px;
      border-radius: 50%;
      border: 1px solid var(--border-hairline);
      background: var(--bg-subtle);
      color: var(--text-primary);
      font-size: 16px;
      cursor: pointer;
    }}
    .drawer-body {{
      padding: 8px 14px calc(20px + env(safe-area-inset-bottom));
      overflow-y: auto;
      max-height: calc(72dvh - 64px);
    }}
    .archive-row {{
      min-height: 48px;
      padding: 0 12px;
      border-radius: 10px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      color: var(--text-primary);
      text-decoration: none;
      font-size: 14.5px;
      font-weight: 500;
      font-variant-numeric: tabular-nums;
      border-bottom: 1px solid var(--border-hairline);
    }}
    .archive-row:last-child {{ border-bottom: none; }}
    .archive-row.is-current {{
      color: var(--accent-primary);
      font-weight: 700;
      background: var(--bg-subtle);
    }}
    .archive-cur-tag {{
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 999px;
      background: var(--accent-primary);
      color: #FFFFFF;
    }}

    /* Back to Top FAB */
    .fab-top {{
      position: fixed;
      right: 16px;
      bottom: calc(20px + env(safe-area-inset-bottom));
      width: 44px;
      height: 44px;
      border-radius: 50%;
      border: 1px solid var(--border-hairline);
      background: var(--bg-glass);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      color: var(--text-primary);
      font-size: 18px;
      font-weight: 700;
      display: flex;
      align-items: center;
      justify-content: center;
      box-shadow: 0 4px 14px rgba(0, 0, 0, 0.14);
      cursor: pointer;
      opacity: 0;
      pointer-events: none;
      transform: translateY(12px);
      transition: opacity 180ms ease, transform 180ms ease;
      z-index: 50;
    }}
    .fab-top.is-visible {{
      opacity: 1;
      pointer-events: auto;
      transform: translateY(0);
    }}

    .empty-tip {{
      background: var(--bg-card);
      border: 1px solid var(--border-hairline);
      border-radius: 14px;
      padding: 20px;
      text-align: center;
      color: var(--text-muted);
      font-size: 14px;
    }}
    footer {{
      padding: 14px 0 6px;
      border-top: 1px solid var(--border-hairline);
      font-size: 11.5px;
      color: var(--text-muted);
      text-align: center;
      line-height: 1.75;
    }}
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{ transition: none !important; scroll-behavior: auto !important; }}
    }}
  </style>
</head>
<body>
  <div id="progressBar" class="progress-bar" aria-hidden="true"></div>

  <main id="mainContainer" class="container" data-filter="all">
    <header class="masthead">
      <div class="masthead-top">
        <span class="issue-badge">{_esc(report_date)} · 每日早报</span>
        <div class="masthead-actions">
          <button id="archiveOpenBtn" class="ctrl-btn interactive-tap" type="button">往期</button>
          <button id="settingsBtn" class="ctrl-btn interactive-tap" type="button" aria-expanded="false">Aa · 主题</button>
        </div>
      </div>
      <h1>{site_title}</h1>
      <div class="masthead-sub">{_esc(mode_badge)} · {total_deep} 篇精读 · 约 {est_mins} 分钟 · 抓通 {ok_feeds}/{total_feeds} 源 · {_esc(generated_at_bjt)}</div>

      <div id="settingsPanel" class="settings-panel">
        <div class="setting-row">
          <span class="setting-label">阅读主题</span>
          <div class="seg-group" role="group" aria-label="主题切换">
            <button class="seg-btn" type="button" data-set-theme="light">日间</button>
            <button class="seg-btn" type="button" data-set-theme="sepia">护眼</button>
            <button class="seg-btn" type="button" data-set-theme="dark">深色</button>
          </div>
        </div>
        <div class="setting-row">
          <span class="setting-label">正文字号</span>
          <div class="seg-group" role="group" aria-label="字号切换">
            <button class="seg-btn" type="button" data-set-size="sm">标准</button>
            <button class="seg-btn" type="button" data-set-size="md">偏大</button>
            <button class="seg-btn" type="button" data-set-size="lg">极大</button>
          </div>
        </div>
      </div>
    </header>

    <input class="tab-radio" type="radio" name="view-tab" id="tab-all" checked />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-threads" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-politics" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-china" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-global" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-ai" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-deep" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-briefs" />

    <nav class="nav-bar">
      <div class="tabs">
        <label class="tab-btn interactive-tap" for="tab-all">全部</label>
        {f'<label class="tab-btn interactive-tap" for="tab-threads">局势 ({threads_count})</label>' if threads_count else ''}
        <label class="tab-btn interactive-tap" for="tab-politics">政局 ({politics_count})</label>
        <label class="tab-btn interactive-tap" for="tab-china">涉华 ({china_count})</label>
        <label class="tab-btn interactive-tap" for="tab-global">全球 ({global_count})</label>
        <label class="tab-btn interactive-tap" for="tab-ai">AI/6G ({ai_count})</label>
        {f'<label class="tab-btn interactive-tap" for="tab-deep">专栏 ({deep_count})</label>' if deep_count else ''}
        <label class="tab-btn interactive-tap" for="tab-briefs">速览</label>
      </div>
      <div class="filter-row">
        <input id="searchInput" class="search-input" type="search" placeholder="搜索关键词（如：6G、DeepSeek、关税）..." aria-label="站内搜索" />
        <button id="radarFilterBtn" class="radar-filter-btn interactive-tap" type="button" aria-pressed="false">★ 仅看关注 ({radar_count})</button>
      </div>
    </nav>

    {f'''<section class="section-block" data-section="threads">
      <div class="section-header sec-threads">
        <h2 class="section-title">今日局势暗线 · 跨事件关联研判</h2>
        <span class="section-count">{threads_count} 条主线</span>
      </div>
      {threads_html}
    </section>''' if threads_html else ''}

    <section class="section-block" data-section="politics">
      <div class="section-header sec-politics">
        <h2 class="section-title">外媒看中国政局与治理</h2>
        <span class="section-count">{politics_count} 篇</span>
      </div>
      {politics_html}
    </section>

    <section class="section-block" data-section="china">
      <div class="section-header sec-china">
        <h2 class="section-title">海外看中国（经贸与外交）</h2>
        <span class="section-count">{china_count} 篇</span>
      </div>
      {china_html}
    </section>

    <section class="section-block" data-section="global">
      <div class="section-header sec-global">
        <h2 class="section-title">全球重要新闻</h2>
        <span class="section-count">{global_count} 篇</span>
      </div>
      {global_html}
    </section>

    <section class="section-block" data-section="ai">
      <div class="section-header sec-ai">
        <h2 class="section-title">AI 与通信行业前沿</h2>
        <span class="section-count">{ai_count} 篇</span>
      </div>
      {ai_html}
    </section>

    {f'''<section class="section-block" data-section="deep">
      <div class="section-header sec-deep">
        <h2 class="section-title">外媒重磅专栏与长文精译</h2>
        <span class="section-count">{deep_count} 篇</span>
      </div>
      {deep_html}
    </section>''' if deep_html else ''}

    {f'''<section class="section-block" data-section="threads">
      <div class="section-header">
        <h2 class="section-title">未来重要日程与风向标</h2>
        <span class="section-count">未来关注节点</span>
      </div>
      {cal_html}
    </section>''' if cal_html else ''}

    <section class="section-block" data-section="briefs">
      <div class="section-header">
        <h2 class="section-title">外媒原文增量速览</h2>
        <span class="section-count">点击展开译文</span>
      </div>
      <div class="brief-list">
        {quick_briefs_html}
      </div>
    </section>

    <div class="bottom-nav">
      {prev_btn_html}
      <button id="bottomArchiveBtn" class="page-nav-btn interactive-tap" type="button">往期归档</button>
      {next_btn_html}
    </div>

    <footer>
      信源覆盖：{_esc(footer_sources)}<br/>
      内容由自动化程序整理并经 AI 深度编译，仅作客观信息参考，外媒观点不代表本平台立场。
    </footer>
  </main>

  <button id="fabTop" class="fab-top interactive-tap" type="button" aria-label="返回顶部">↑</button>

  <dialog id="archiveDrawer" class="archive-drawer">
    <div class="drawer-head">
      <span class="drawer-title">往期早报归档（近 {len(archive_dates)} 期）</span>
      <button id="drawerCloseBtn" class="drawer-close interactive-tap" type="button" aria-label="关闭">✕</button>
    </div>
    <div class="drawer-body">
      {archive_drawer_list}
    </div>
  </dialog>

  <script>
    (function () {{
      var REPORT_DATE = "{_esc(report_date)}";
      function safeGet(k) {{
        try {{ return window.localStorage.getItem(k); }} catch (e) {{ return null; }}
      }}
      function safeSet(k, v) {{
        try {{ window.localStorage.setItem(k, v); }} catch (e) {{}}
      }}

      // 1. 阅读主题与字号调节面板（日间 / 护眼 / 深色 + 标准 / 偏大 / 极大）
      try {{
        var root = document.documentElement;
        var settingsBtn = document.getElementById('settingsBtn');
        var settingsPanel = document.getElementById('settingsPanel');
        var metaTheme = document.getElementById('metaThemeColor');

        function syncControlStates() {{
          var curTheme = root.getAttribute('data-theme') || 'light';
          var curSize = root.getAttribute('data-size') || 'sm';
          document.querySelectorAll('[data-set-theme]').forEach(function (b) {{
            b.classList.toggle('active', b.getAttribute('data-set-theme') === curTheme);
          }});
          document.querySelectorAll('[data-set-size]').forEach(function (b) {{
            b.classList.toggle('active', b.getAttribute('data-set-size') === curSize);
          }});
          if (metaTheme) {{
            metaTheme.setAttribute('content', curTheme === 'dark' ? '#000000' : (curTheme === 'sepia' ? '#EDE5D4' : '#F5F4F0'));
          }}
        }}
        syncControlStates();

        if (settingsBtn && settingsPanel) {{
          settingsBtn.addEventListener('click', function () {{
            var open = settingsPanel.classList.toggle('is-open');
            settingsBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
          }});
        }}
        document.querySelectorAll('[data-set-theme]').forEach(function (btn) {{
          btn.addEventListener('click', function () {{
            var t = btn.getAttribute('data-set-theme');
            root.setAttribute('data-theme', t);
            safeSet('gcd_theme', t);
            syncControlStates();
          }});
        }});
        document.querySelectorAll('[data-set-size]').forEach(function (btn) {{
          btn.addEventListener('click', function () {{
            var s = btn.getAttribute('data-set-size');
            root.setAttribute('data-size', s);
            safeSet('gcd_size', s);
            syncControlStates();
          }});
        }});
      }} catch (e) {{}}

      // 2. 顶部阅读进度条 & 返回顶部悬浮按钮
      try {{
        var bar = document.getElementById('progressBar');
        var fab = document.getElementById('fabTop');
        var ticking = false;
        function onScroll() {{
          if (ticking) return;
          ticking = true;
          window.requestAnimationFrame(function () {{
            var docH = document.documentElement.scrollHeight - window.innerHeight;
            var pct = docH > 0 ? Math.min(1, Math.max(0, window.scrollY / docH)) : 0;
            if (bar) bar.style.transform = 'scaleX(' + pct.toFixed(4) + ')';
            if (fab) fab.classList.toggle('is-visible', window.scrollY > 360);
            ticking = false;
          }});
        }}
        window.addEventListener('scroll', onScroll, {{ passive: true }});
        if (fab) {{
          fab.addEventListener('click', function () {{
            window.scrollTo({{ top: 0, behavior: 'smooth' }});
          }});
        }}
      }} catch (e) {{}}

      // 3. 页签与 URL Hash 同步
      try {{
        var hashToId = {{
          '#all': 'tab-all',
          '#threads': 'tab-threads',
          '#politics': 'tab-politics',
          '#china': 'tab-china',
          '#global': 'tab-global',
          '#ai': 'tab-ai',
          '#deep': 'tab-deep',
          '#briefs': 'tab-briefs'
        }};
        var idToHash = {{
          'tab-all': '#all',
          'tab-threads': '#threads',
          'tab-politics': '#politics',
          'tab-china': '#china',
          'tab-global': '#global',
          'tab-ai': '#ai',
          'tab-deep': '#deep',
          'tab-briefs': '#briefs'
        }};
        function applyHash() {{
          var tid = hashToId[window.location.hash];
          if (tid) {{
            var el = document.getElementById(tid);
            if (el) el.checked = true;
          }}
        }}
        applyHash();
        window.addEventListener('hashchange', applyHash);
        document.querySelectorAll('.tab-radio').forEach(function (radio) {{
          radio.addEventListener('change', function () {{
            var h = idToHash[radio.id];
            if (h && window.history && window.history.replaceState) {{
              window.history.replaceState(null, '', h);
            }}
            var lbl = document.querySelector('label[for="' + radio.id + '"]');
            if (lbl && lbl.scrollIntoView) {{
              lbl.scrollIntoView({{ inline: 'center', behavior: 'smooth', block: 'nearest' }});
            }}
            window.scrollTo({{ top: 0, behavior: 'smooth' }});
          }});
        }});
      }} catch (e) {{}}

      // 4. 仅看关注雷达切换 & 站内实时搜索
      try {{
        var mainEl = document.getElementById('mainContainer');
        var radarBtn = document.getElementById('radarFilterBtn');
        if (radarBtn && mainEl) {{
          radarBtn.addEventListener('click', function () {{
            var active = mainEl.getAttribute('data-filter') !== 'radar';
            mainEl.setAttribute('data-filter', active ? 'radar' : 'all');
            radarBtn.classList.toggle('is-active', active);
            radarBtn.setAttribute('aria-pressed', active ? 'true' : 'false');
          }});
        }}
        var searchInput = document.getElementById('searchInput');
        if (searchInput) {{
          searchInput.addEventListener('input', function () {{
            var q = searchInput.value.trim().toLowerCase();
            document.querySelectorAll('.news-card, .brief-item').forEach(function (el) {{
              if (!q) {{
                el.style.display = '';
              }} else {{
                var text = (el.textContent || '').toLowerCase();
                el.style.display = text.includes(q) ? '' : 'none';
              }}
            }});
          }});
        }}
      }} catch (e) {{}}

      // 5. 卡片已读状态持久化
      try {{
        var readKey = 'gcd_read_' + REPORT_DATE;
        var savedRead = {{}};
        try {{ savedRead = JSON.parse(safeGet(readKey) || '{{}}') || {{}}; }} catch (e) {{ savedRead = {{}}; }}

        function syncReadCard(cardId, isRead) {{
          var card = document.querySelector('[data-card-id="' + cardId + '"]');
          var btn = document.querySelector('[data-read-id="' + cardId + '"]');
          if (card) card.classList.toggle('is-read', !!isRead);
          if (btn) btn.setAttribute('aria-pressed', isRead ? 'true' : 'false');
        }}
        Object.keys(savedRead).forEach(function (cid) {{
          if (savedRead[cid]) syncReadCard(cid, true);
        }});
        document.querySelectorAll('.read-toggle').forEach(function (btn) {{
          btn.addEventListener('click', function () {{
            var cid = btn.getAttribute('data-read-id');
            var next = !savedRead[cid];
            savedRead[cid] = next;
            syncReadCard(cid, next);
            safeSet(readKey, JSON.stringify(savedRead));
          }});
        }});
      }} catch (e) {{}}

      // 6. 往期归档底部抽屉（<dialog>）
      try {{
        var drawer = document.getElementById('archiveDrawer');
        var openBtns = [document.getElementById('archiveOpenBtn'), document.getElementById('bottomArchiveBtn')];
        var closeBtn = document.getElementById('drawerCloseBtn');
        openBtns.forEach(function (b) {{
          if (b && drawer && drawer.showModal) {{
            b.addEventListener('click', function () {{ drawer.showModal(); }});
          }}
        }});
        if (closeBtn && drawer) {{
          closeBtn.addEventListener('click', function () {{ drawer.close(); }});
        }}
        if (drawer) {{
          drawer.addEventListener('click', function (e) {{
            if (e.target === drawer) drawer.close();
          }});
        }}
      }} catch (e) {{}}
    }})();
  </script>
</body>
</html>
"""


def render_markdown_report(
    report_date: str,
    generated_at_bjt: str,
    news_bundle: Dict[str, Any],
    digest: Optional[Dict[str, Any]],
) -> str:
    lines: List[str] = [
        f"# 海外视野 · 每日全球与涉华精读（{report_date}）",
        "",
        f"> 更新时间：{generated_at_bjt}（北京时间）",
        "",
    ]
    if not digest:
        lines.append("（未启用 AI 深度编译，以下为原始候选头条）\n")
        for cat_name, key in [("海外看中国", "china"), ("全球要闻", "global"), ("AI 前沿", "ai")]:
            lines.append(f"## {cat_name}\n")
            for it in news_bundle.get(key, [])[:8]:
                lines.append(f"- [{it['source']}] {it['title']} ({it['url']})")
            lines.append("")
        return "\n".join(lines)

    lines.append("## 今日 1 分钟导读\n")
    lines.append(digest.get("daily_overview", ""))
    lines.append("\n### 今日核心必看\n")
    for h in digest.get("top_highlights", []):
        lines.append(f"- {h}")
    lines.append("")

    if digest.get("cross_threads"):
        lines.append("## 今日局势暗线 · 跨事件研判\n")
        for idx, th in enumerate(digest["cross_threads"], start=1):
            lines.append(f"### {idx}. {th.get('title', '')} `[{th.get('signal_tag', '')}]`\n")
            lines.append(th.get("analysis", ""))
            lines.append("")

    def _append_section(title: str, items: List[Dict[str, Any]], extra_key: str, extra_label: str) -> None:
        lines.append(f"## {title}\n")
        for idx, art in enumerate(items, start=1):
            srcs = " / ".join(art.get("sources") or [])
            lines.append(f"### {idx}. {art.get('title', '')} `[{art.get('tag', '')}]` ({srcs})\n")
            lines.append(art.get("fact_detail", ""))
            lines.append("")
            if art.get(extra_key):
                lines.append(f"**{extra_label}**：{art[extra_key]}\n")
            if art.get("impact"):
                lines.append(f"**后续观察**：{art['impact']}\n")

    _append_section("零、外媒看中国政局与治理", digest.get("china_politics", []), "media_angle", "外媒视角")
    _append_section("一、海外主流媒体看中国（经贸与外交）", digest.get("china_focus", []), "media_angle", "外媒视角")
    _append_section("二、全球重要新闻", digest.get("global_headlines", []), "why_it_matters", "为何重要")
    _append_section("三、AI 与前沿科技动态", digest.get("ai_frontier", []), "tech_takeaway", "技术与产业信号")
    if digest.get("deep_reads"):
        lines.append("## 四、外媒重磅专栏精译\n")
        for idx, rd in enumerate(digest["deep_reads"], start=1):
            lines.append(f"### {idx}. {rd.get('title', '')}\n")
            lines.append(f"**核心论点**：{rd.get('core_thesis', '')}\n")
            lines.append(rd.get("key_arguments", ""))
            lines.append(f"\n**立场与盲区**：{rd.get('implicit_stance', '')}\n")
    if digest.get("upcoming_calendar"):
        lines.append("## 未来日程风向标\n")
        for ev in digest["upcoming_calendar"]:
            lines.append(f"- **{ev.get('date_hint', '')}** {ev.get('event', '')}（{ev.get('why_watch', '')}）")
        lines.append("")
    return "\n".join(lines)
