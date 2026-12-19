"""手机优先（Mobile-First）杂志风 HTML 渲染器、Markdown 导出与历史期数归档模块。"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


def _esc(text: Any) -> str:
    return html.escape(str(text or ""), quote=True)


def _render_source_pills(sources: List[str]) -> str:
    if not sources:
        return ""
    return "".join(f'<span class="src-pill">{_esc(s)}</span>' for s in sources[:4])


def _render_ref_links(refs: List[Dict[str, str]]) -> str:
    if not refs:
        return ""
    links = []
    for r in refs[:3]:
        url = r.get("url", "")
        src = r.get("source", "原文")
        if url:
            links.append(
                f'<a class="ref-link" href="{_esc(url)}" target="_blank" rel="noopener noreferrer">'
                f'{_esc(src)} 原文 ↗</a>'
            )
    if not links:
        return ""
    return f'<div class="ref-row">{"".join(links)}</div>'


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
        wl_html = (
            f'<span class="wl-badge">★ 关注: {_esc(" / ".join(wl_hits[:2]))}</span>'
            if wl_hits
            else ""
        )
        fact = _esc(art.get("fact_detail", ""))
        refs_html = _render_ref_links(art.get("references") or [])

        if section_type in ("china", "politics"):
            angle = _esc(art.get("media_angle", ""))
            impact = _esc(art.get("impact", ""))
            insight_block = ""
            if angle:
                insight_block += (
                    f'<div class="insight-box insight-{section_type}">'
                    '<div class="insight-label">外媒视角与口径</div>'
                    f'<p>{angle}</p></div>'
                )
            if impact:
                insight_block += (
                    '<div class="impact-line">'
                    f'<span class="impact-tag">后续观察</span> {impact}</div>'
                )
        elif section_type == "global":
            why = _esc(art.get("why_it_matters") or art.get("impact") or "")
            insight_block = (
                '<div class="insight-box insight-global">'
                '<div class="insight-label">为何重要 · 后续观察</div>'
                f'<p>{why}</p></div>'
            ) if why else ""
        else:  # ai
            takeaway = _esc(art.get("tech_takeaway") or art.get("impact") or "")
            insight_block = (
                '<div class="insight-box insight-ai">'
                '<div class="insight-label">技术与产业信号</div>'
                f'<p>{takeaway}</p></div>'
            ) if takeaway else ""

        cards_html.append(
            f"""
            <article class="news-card">
              <div class="card-meta">
                <span class="card-num">{idx:02d}</span>
                {f'<span class="topic-tag tag-{section_type}">{tag}</span>' if tag else ''}
                {wl_html}
                <div class="src-group">{sources_html}</div>
              </div>
              <h3 class="card-title">{title}</h3>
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
        cards.append(
            f"""
            <article class="news-card">
              <div class="card-meta">
                <span class="card-num">{idx:02d}</span>
                <span class="topic-tag tag-{section_type}">{_esc(it.get('region', '外媒'))}</span>
                <div class="src-group"><span class="src-pill">{_esc(it.get('source', ''))}</span></div>
              </div>
              <h3 class="card-title">{_esc(it.get('title', ''))}</h3>
              {f'<p class="card-body">{summary}</p>' if summary else ''}
              <div class="ref-row">
                <a class="ref-link" href="{_esc(it.get('url', '#'))}" target="_blank" rel="noopener noreferrer">阅读原文 ↗</a>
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
            <details class="brief-item">
              <summary class="brief-summary">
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
                  <a class="ref-link" href="{url}" target="_blank" rel="noopener noreferrer">查看 {src} 原文 ↗</a>
                </div>
              </div>
            </details>
            """
        )
    return "\n".join(rows)


def update_archive_index(reports_dir: Path, max_days: int = 30) -> List[Dict[str, str]]:
    """扫描 reports 目录下的 YYYY-MM-DD.html 生成 archive.json，供手机端顶部下拉切换往期日报。"""
    entries: List[Dict[str, str]] = []
    for path in sorted(reports_dir.glob("????-??-??.html"), reverse=True):
        date_str = path.stem
        entries.append({"date": date_str, "file": f"{date_str}.html"})
    entries = entries[:max_days]
    archive_file = reports_dir / "archive.json"
    archive_file.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    return entries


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
    subtitle = _esc(proj.get("subtitle", "主流外媒看中国 × 全球要闻 × AI 前沿动态"))
    meta = news_bundle.get("meta", {})
    ok_feeds = meta.get("ok_feeds", 0)
    total_feeds = meta.get("total_feeds", 0)

    is_ai_mode = digest is not None
    if is_ai_mode:
        overview = _esc(digest.get("daily_overview", ""))
        highlights = digest.get("top_highlights") or []
        politics_html = _render_article_cards(digest.get("china_politics") or [], "politics")
        china_html = _render_article_cards(digest.get("china_focus") or [], "china")
        global_html = _render_article_cards(digest.get("global_headlines") or [], "global")
        ai_html = _render_article_cards(digest.get("ai_frontier") or [], "ai")
        politics_count = len(digest.get("china_politics") or [])
        china_count = len(digest.get("china_focus") or [])
        global_count = len(digest.get("global_headlines") or [])
        ai_count = len(digest.get("ai_frontier") or [])
    else:
        overview = "当前未启用 AI 编译（未配置 DEEPSEEK_API_KEY 或接口暂时不可用），以下展示已按权威度与时效筛选的原始海外主流媒体报道。"
        highlights = [it["title"] for it in news_bundle.get("china", [])[:3]]
        politics_html = _render_fallback_cards(news_bundle.get("china_politics", []), "politics")
        china_html = _render_fallback_cards(news_bundle.get("china", []), "china")
        global_html = _render_fallback_cards(news_bundle.get("global", []), "global")
        ai_html = _render_fallback_cards(news_bundle.get("ai", []), "ai")
        politics_count = min(8, len(news_bundle.get("china_politics", [])))
        china_count = min(8, len(news_bundle.get("china", [])))
        global_count = min(8, len(news_bundle.get("global", [])))
        ai_count = min(8, len(news_bundle.get("ai", [])))

    highlights_html = "".join(f"<li>{_esc(h)}</li>" for h in highlights[:4])
    quick_briefs_html = _render_quick_briefs(
        news_bundle,
        limit=int(config.get("limits", {}).get("quick_brief_count", 15)),
        quick_briefs=quick_briefs,
    )

    archive_options = [f'<option value="index.html">最新一期 ({_esc(report_date)})</option>']
    for item in archive_dates:
        d = item["date"]
        selected = " selected" if d == report_date else ""
        archive_options.append(f'<option value="{_esc(item["file"])}"{selected}>{_esc(d)}</option>')
    archive_select_html = "\n".join(archive_options)

    mode_badge = "DeepSeek 个性化精读版" if is_ai_mode else "原始快讯降级版"
    feed_names: List[str] = []
    for cat_feeds in (config.get("feeds") or {}).values():
        for fcfg in cat_feeds or []:
            fn = fcfg.get("name", "")
            if fn and fn not in feed_names:
                feed_names.append(fn)
    footer_sources = " · ".join(feed_names) if feed_names else "Reuters · AP · FT · Bloomberg · NYT · WSJ · BBC · The Economist · Nikkei Asia · SCMP · 联合早报 · Al Jazeera · MIT Tech Review · TechCrunch · The Verge · Light Reading · RCR Wireless"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="default" />
  <meta name="apple-mobile-web-app-title" content="海外视野日报" />
  <link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png" />
  <link rel="icon" type="image/png" sizes="180x180" href="apple-touch-icon.png" />
  <link rel="manifest" href="manifest.webmanifest" />
  <meta name="theme-color" content="#A61C2E" />
  <title>{site_title} · {_esc(report_date)}</title>
  <style>
    :root {{
      --bg: #F6F4EE;
      --surface: #FFFFFF;
      --surface-soft: #FAF9F5;
      --text: #1A1A1A;
      --text-secondary: #4A4A4A;
      --muted: #767676;
      --border: #E5E0D5;
      --china: #A61C2E;
      --china-bg: #FDF2F4;
      --politics: #854D0E;
      --politics-bg: #FEF9E7;
      --global: #1B4374;
      --global-bg: #F0F5FB;
      --ai: #5B21B6;
      --ai-bg: #F5F1FD;
      --shadow: 0 2px 10px rgba(26, 26, 26, 0.04);
      --radius: 14px;
    }}
    [data-theme="dark"] {{
      --bg: #121316;
      --surface: #1C1E24;
      --surface-soft: #23262E;
      --text: #ECEEF2;
      --text-secondary: #C5CAD3;
      --muted: #8E95A3;
      --border: #2C303A;
      --china: #F06A7B;
      --china-bg: rgba(240, 106, 123, 0.12);
      --politics: #FBBF24;
      --politics-bg: rgba(251, 191, 36, 0.12);
      --global: #6BA6F2;
      --global-bg: rgba(107, 166, 242, 0.12);
      --ai: #B794F6;
      --ai-bg: rgba(183, 148, 246, 0.12);
      --shadow: 0 2px 12px rgba(0, 0, 0, 0.35);
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", "Microsoft YaHei", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.72;
      -webkit-font-smoothing: antialiased;
      padding-bottom: calc(48px + env(safe-area-inset-bottom));
    }}
    .container {{
      max-width: 760px;
      margin: 0 auto;
      padding: 0 16px;
    }}

    /* Masthead */
    .masthead {{
      padding: 20px 0 16px;
      border-bottom: 2px solid var(--text);
      margin-bottom: 14px;
    }}
    .masthead-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 10px;
      font-size: 12px;
      color: var(--muted);
    }}
    .controls {{
      display: flex;
      align-items: center;
      gap: 8px;
    }}
    .archive-select {{
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 4px 8px;
      font-size: 12px;
      outline: none;
    }}
    .theme-btn {{
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 4px 10px;
      font-size: 12px;
      cursor: pointer;
    }}
    .masthead h1 {{
      font-size: 24px;
      font-weight: 800;
      letter-spacing: -0.02em;
      line-height: 1.25;
      margin-bottom: 4px;
    }}
    .masthead-sub {{
      font-size: 13px;
      color: var(--muted);
    }}
    .meta-strip {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 10px;
      font-size: 12px;
      color: var(--muted);
    }}
    .meta-pill {{
      background: var(--surface);
      border: 1px solid var(--border);
      padding: 2px 8px;
      border-radius: 999px;
    }}

    /* Pure CSS Tabs (works even when JS or localStorage is restricted) */
    .tab-radio {{
      position: absolute;
      opacity: 0;
      pointer-events: none;
    }}
    .nav-bar {{
      position: sticky;
      top: 0;
      z-index: 30;
      background: var(--bg);
      padding: 10px 0;
      margin: 0 -16px 14px;
      padding-left: 16px;
      padding-right: 16px;
      border-bottom: 1px solid var(--border);
      backdrop-filter: blur(10px);
    }}
    .tabs {{
      display: flex;
      gap: 8px;
      overflow-x: auto;
      scrollbar-width: none;
    }}
    .tabs::-webkit-scrollbar {{ display: none; }}
    .tab-btn {{
      flex: 0 0 auto;
      display: inline-block;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text-secondary);
      font-size: 13px;
      font-weight: 600;
      padding: 6px 13px;
      border-radius: 999px;
      cursor: pointer;
      user-select: none;
      transition: all 0.15s ease;
    }}
    #tab-all:checked ~ .nav-bar label[for="tab-all"],
    #tab-politics:checked ~ .nav-bar label[for="tab-politics"],
    #tab-china:checked ~ .nav-bar label[for="tab-china"],
    #tab-global:checked ~ .nav-bar label[for="tab-global"],
    #tab-ai:checked ~ .nav-bar label[for="tab-ai"],
    #tab-briefs:checked ~ .nav-bar label[for="tab-briefs"] {{
      background: var(--text);
      color: var(--bg);
      border-color: var(--text);
    }}
    #tab-politics:checked ~ .section-block:not([data-section="politics"]),
    #tab-china:checked ~ .section-block:not([data-section="china"]),
    #tab-global:checked ~ .section-block:not([data-section="global"]),
    #tab-ai:checked ~ .section-block:not([data-section="ai"]),
    #tab-briefs:checked ~ .section-block:not([data-section="briefs"]) {{
      display: none;
    }}
    #tab-politics:checked ~ #sec-overview,
    #tab-china:checked ~ #sec-overview,
    #tab-global:checked ~ #sec-overview,
    #tab-ai:checked ~ #sec-overview,
    #tab-briefs:checked ~ #sec-overview {{
      display: none;
    }}

    /* Overview Hero */
    .overview-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px;
      box-shadow: var(--shadow);
      margin-bottom: 22px;
    }}
    .overview-kicker {{
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.06em;
      color: var(--china);
      margin-bottom: 8px;
    }}
    .overview-text {{
      font-size: 15.5px;
      color: var(--text);
      margin-bottom: 14px;
    }}
    .highlights-box {{
      background: var(--surface-soft);
      border-radius: 10px;
      padding: 12px 14px;
      border-left: 3px solid var(--text);
    }}
    .highlights-title {{
      font-size: 12px;
      font-weight: 700;
      color: var(--muted);
      margin-bottom: 6px;
    }}
    .highlights-list {{
      padding-left: 18px;
      font-size: 14px;
      color: var(--text-secondary);
    }}
    .highlights-list li {{ margin-bottom: 4px; }}
    .highlights-list li:last-child {{ margin-bottom: 0; }}

    /* Sections */
    .section-block {{ margin-bottom: 28px; }}
    .section-block.hidden {{ display: none; }}
    .section-header {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      margin-bottom: 12px;
      padding-bottom: 8px;
      border-bottom: 2px solid var(--border);
    }}
    .section-header.sec-politics {{ border-bottom-color: var(--politics); }}
    .section-header.sec-china {{ border-bottom-color: var(--china); }}
    .section-header.sec-global {{ border-bottom-color: var(--global); }}
    .section-header.sec-ai {{ border-bottom-color: var(--ai); }}
    .section-title {{
      font-size: 18px;
      font-weight: 800;
    }}
    .sec-politics .section-title {{ color: var(--politics); }}
    .sec-china .section-title {{ color: var(--china); }}
    .sec-global .section-title {{ color: var(--global); }}
    .sec-ai .section-title {{ color: var(--ai); }}
    .section-count {{
      font-size: 12px;
      color: var(--muted);
    }}

    /* Cards */
    .news-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px;
      margin-bottom: 14px;
      box-shadow: var(--shadow);
    }}
    .card-meta {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px;
      margin-bottom: 10px;
    }}
    .card-num {{
      font-size: 12px;
      font-weight: 800;
      color: var(--muted);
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
    .src-group {{
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
      margin-left: auto;
    }}
    .src-pill {{
      font-size: 11px;
      color: var(--muted);
      background: var(--surface-soft);
      border: 1px solid var(--border);
      padding: 1px 7px;
      border-radius: 999px;
    }}
    .card-title {{
      font-size: 17.5px;
      font-weight: 750;
      line-height: 1.42;
      margin-bottom: 10px;
      color: var(--text);
    }}
    .card-body {{
      font-size: 15.5px;
      color: var(--text-secondary);
      margin-bottom: 12px;
      text-align: left;
    }}
    .wl-badge {{
      font-size: 11px;
      font-weight: 700;
      padding: 2px 7px;
      border-radius: 6px;
      background: #FEF3C7;
      color: #92400E;
    }}
    [data-theme="dark"] .wl-badge {{
      background: rgba(251, 191, 36, 0.16);
      color: #FCD34D;
    }}
    .search-row {{
      margin-top: 8px;
    }}
    .search-input {{
      width: 100%;
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 7px 12px;
      font-size: 13px;
      outline: none;
    }}
    .search-input:focus {{
      border-color: var(--text);
    }}
    .insight-box {{
      border-radius: 10px;
      padding: 12px 14px;
      margin-bottom: 10px;
      font-size: 14.2px;
      line-height: 1.65;
    }}
    .insight-politics {{ background: var(--politics-bg); border-left: 3px solid var(--politics); }}
    .insight-china {{ background: var(--china-bg); border-left: 3px solid var(--china); }}
    .insight-global {{ background: var(--global-bg); border-left: 3px solid var(--global); }}
    .insight-ai {{ background: var(--ai-bg); border-left: 3px solid var(--ai); }}
    .insight-label {{
      font-size: 12px;
      font-weight: 750;
      margin-bottom: 4px;
    }}
    .insight-politics .insight-label {{ color: var(--politics); }}
    .insight-china .insight-label {{ color: var(--china); }}
    .insight-global .insight-label {{ color: var(--global); }}
    .insight-ai .insight-label {{ color: var(--ai); }}
    .impact-line {{
      font-size: 13.8px;
      color: var(--text-secondary);
      padding: 8px 12px;
      background: var(--surface-soft);
      border-radius: 8px;
      margin-bottom: 10px;
    }}
    .impact-tag {{
      font-weight: 700;
      color: var(--text);
      margin-right: 4px;
    }}
    .ref-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      padding-top: 8px;
      border-top: 1px dashed var(--border);
    }}
    .ref-link {{
      font-size: 12px;
      color: var(--muted);
      text-decoration: none;
    }}
    .ref-link:hover {{ color: var(--text); text-decoration: underline; }}

    /* Quick Briefs (Expandable Translation) */
    .brief-list {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      overflow: hidden;
      box-shadow: var(--shadow);
    }}
    .brief-item {{
      border-bottom: 1px solid var(--border);
      transition: background 0.15s ease;
    }}
    .brief-item:last-child {{ border-bottom: none; }}
    .brief-item[open] {{ background: var(--surface-soft); }}
    .brief-summary {{
      display: block;
      padding: 14px 16px;
      cursor: pointer;
      list-style: none;
      user-select: none;
    }}
    .brief-summary::-webkit-details-marker {{ display: none; }}
    .brief-top {{
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 11.5px;
      color: var(--muted);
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
    .mode-full {{ background: #E7F6EC; color: #166534; }}
    .mode-digest {{ background: var(--surface-soft); color: var(--muted); border: 1px solid var(--border); }}
    [data-theme="dark"] .mode-full {{ background: rgba(34, 197, 94, 0.16); color: #86EFAC; }}
    .brief-time {{ margin-left: auto; }}
    .brief-chevron {{
      font-size: 14px;
      color: var(--muted);
      transition: transform 0.2s ease;
      margin-left: 4px;
    }}
    .brief-item[open] .brief-chevron {{ transform: rotate(180deg); color: var(--text); }}
    .brief-title {{
      font-size: 15px;
      font-weight: 650;
      line-height: 1.48;
      color: var(--text);
    }}
    .brief-orig {{
      font-size: 12.2px;
      line-height: 1.4;
      color: var(--muted);
      margin-top: 3px;
    }}
    .brief-expand {{
      padding: 0 16px 15px;
      border-top: 1px dashed var(--border);
      margin-top: 2px;
      padding-top: 12px;
    }}
    .brief-detail {{
      font-size: 14.5px;
      line-height: 1.7;
      color: var(--text-secondary);
      text-align: left;
      margin-bottom: 10px;
    }}
    .brief-kp {{
      font-size: 13.5px;
      line-height: 1.55;
      color: var(--text);
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 3px solid var(--global);
      border-radius: 8px;
      padding: 8px 11px;
      margin-bottom: 10px;
    }}
    .brief-actions {{
      display: flex;
      justify-content: flex-end;
    }}

    .empty-tip {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 20px;
      text-align: center;
      color: var(--muted);
      font-size: 14px;
    }}
    footer {{
      margin-top: 28px;
      padding-top: 16px;
      border-top: 1px solid var(--border);
      font-size: 12px;
      color: var(--muted);
      text-align: center;
      line-height: 1.8;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header class="masthead">
      <div class="masthead-top">
        <span>{_esc(report_date)} · 早报</span>
        <div class="controls">
          <select id="archiveSelect" class="archive-select" aria-label="往期归档">
            {archive_select_html}
          </select>
          <button id="themeToggle" class="theme-btn" type="button">深色</button>
        </div>
      </div>
      <h1>{site_title}</h1>
      <div class="masthead-sub">{subtitle}</div>
      <div class="meta-strip">
        <span class="meta-pill">{_esc(mode_badge)}</span>
        <span class="meta-pill">成功抓取 {ok_feeds}/{total_feeds} 个海外信源</span>
        <span class="meta-pill">更新于 {_esc(generated_at_bjt)}</span>
      </div>
    </header>

    <input class="tab-radio" type="radio" name="view-tab" id="tab-all" checked />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-politics" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-china" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-global" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-ai" />
    <input class="tab-radio" type="radio" name="view-tab" id="tab-briefs" />

    <nav class="nav-bar">
      <div class="tabs">
        <label class="tab-btn" for="tab-all">全部精读</label>
        <label class="tab-btn" for="tab-politics">中国政局 ({politics_count})</label>
        <label class="tab-btn" for="tab-china">涉华经贸 ({china_count})</label>
        <label class="tab-btn" for="tab-global">全球要闻 ({global_count})</label>
        <label class="tab-btn" for="tab-ai">AI / 通信前沿 ({ai_count})</label>
        <label class="tab-btn" for="tab-briefs">原文速览</label>
      </div>
      <div class="search-row">
        <input id="searchInput" class="search-input" type="search" placeholder="站内搜索关键词（如：6G、DeepSeek、关税、政治局）..." aria-label="站内搜索" />
      </div>
    </nav>

    <section class="overview-card" id="sec-overview">
      <div class="overview-kicker">TODAY'S BRIEFING · 今日 1 分钟导读</div>
      <p class="overview-text">{overview}</p>
      <div class="highlights-box">
        <div class="highlights-title">今日 3 大必看焦点</div>
        <ul class="highlights-list">{highlights_html}</ul>
      </div>
    </section>

    <section class="section-block" data-section="politics">
      <div class="section-header sec-politics">
        <h2 class="section-title">外媒看中国政局与治理</h2>
        <span class="section-count">共 {politics_count} 篇深度精读</span>
      </div>
      {politics_html}
    </section>

    <section class="section-block" data-section="china">
      <div class="section-header sec-china">
        <h2 class="section-title">海外主流媒体看中国（经贸与外交）</h2>
        <span class="section-count">共 {china_count} 篇深度精读</span>
      </div>
      {china_html}
    </section>

    <section class="section-block" data-section="global">
      <div class="section-header sec-global">
        <h2 class="section-title">全球重要新闻</h2>
        <span class="section-count">共 {global_count} 篇深度精读</span>
      </div>
      {global_html}
    </section>

    <section class="section-block" data-section="ai">
      <div class="section-header sec-ai">
        <h2 class="section-title">AI 与通信行业前沿</h2>
        <span class="section-count">共 {ai_count} 篇深度精读</span>
      </div>
      {ai_html}
    </section>

    <section class="section-block" data-section="briefs">
      <div class="section-header">
        <h2 class="section-title">外媒原文快讯速览</h2>
        <span class="section-count">点击任意条目展开中文译文</span>
      </div>
      <div class="brief-list">
        {quick_briefs_html}
      </div>
    </section>

    <footer>
      信源覆盖：{_esc(footer_sources)}<br/>
      内容由自动化程序整理并经 AI 深度编译，仅作客观信息参考，外媒观点不代表本平台立场。
    </footer>
  </div>

  <script>
    (function () {{
      function safeGet(k) {{
        try {{ return window.localStorage.getItem(k); }} catch (e) {{ return null; }}
      }}
      function safeSet(k, v) {{
        try {{ window.localStorage.setItem(k, v); }} catch (e) {{}}
      }}

      // 1. 深色/浅色主题切换（安全容错，避免本地预览/隐私模式报错）
      try {{
        const root = document.documentElement;
        const btn = document.getElementById('themeToggle');
        const saved = safeGet('gcd_theme');
        const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
        if (saved === 'dark' || (!saved && prefersDark)) {{
          root.setAttribute('data-theme', 'dark');
          btn.textContent = '浅色';
        }}
        btn.addEventListener('click', () => {{
          const isDark = root.getAttribute('data-theme') === 'dark';
          if (isDark) {{
            root.removeAttribute('data-theme');
            safeSet('gcd_theme', 'light');
            btn.textContent = '深色';
          }} else {{
            root.setAttribute('data-theme', 'dark');
            safeSet('gcd_theme', 'dark');
            btn.textContent = '浅色';
          }}
        }});
      }} catch (e) {{}}

      // 2. 页签与 URL Hash 同步（支持推送链接直达 #politics / #china / #global / #ai / #briefs）
      try {{
        const hashToId = {{
          '#all': 'tab-all',
          '#politics': 'tab-politics',
          '#china': 'tab-china',
          '#global': 'tab-global',
          '#ai': 'tab-ai',
          '#briefs': 'tab-briefs',
        }};
        const idToHash = {{
          'tab-all': '#all',
          'tab-politics': '#politics',
          'tab-china': '#china',
          'tab-global': '#global',
          'tab-ai': '#ai',
          'tab-briefs': '#briefs',
        }};
        function applyHash() {{
          const tid = hashToId[window.location.hash];
          if (tid) {{
            const el = document.getElementById(tid);
            if (el) el.checked = true;
          }}
        }}
        applyHash();
        window.addEventListener('hashchange', applyHash);
        document.querySelectorAll('.tab-radio').forEach((radio) => {{
          radio.addEventListener('change', () => {{
            const h = idToHash[radio.id];
            if (h && window.history && window.history.replaceState) {{
              window.history.replaceState(null, '', h);
            }}
            window.scrollTo({{ top: 0, behavior: 'smooth' }});
          }});
        }});
      }} catch (e) {{}}

      // 3. 站内实时关键词过滤
      try {{
        const searchInput = document.getElementById('searchInput');
        if (searchInput) {{
          searchInput.addEventListener('input', () => {{
            const q = searchInput.value.trim().toLowerCase();
            document.querySelectorAll('.news-card, .brief-item').forEach((el) => {{
              if (!q) {{
                el.style.display = '';
              }} else {{
                const text = (el.textContent || '').toLowerCase();
                el.style.display = text.includes(q) ? '' : 'none';
              }}
            }});
          }});
        }}
      }} catch (e) {{}}

      // 4. 往期日期切换
      try {{
        const sel = document.getElementById('archiveSelect');
        sel.addEventListener('change', (e) => {{
          const val = e.target.value;
          if (val) window.location.href = val;
        }});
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
    lines.append("\n### 今日 3 大必看焦点\n")
    for h in digest.get("top_highlights", []):
        lines.append(f"- {h}")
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
    return "\n".join(lines)
