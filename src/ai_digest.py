"""两阶段 AI 情报精读引擎（个性化升级版）：
- 第 2 级（AI 选题主编）：结合读者画像（personalization）与近 3 天历史台账，通读全量候选并完成语义聚类与防炒冷饭精选；
- 第 3 级（并发双批事实锚定主笔）：均匀补抓各板块公开正文，分两批并发撰稿防截断，并生成个性化重点关注与导读。
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

from src.article_fetcher import _can_fetch_fulltext, fetch_public_article_text

DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"


def _load_api_key() -> str:
    """优先读取环境变量（GitHub Actions Secrets），本地备选读取 .env。"""
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if key:
        return key
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("DEEPSEEK_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def _call_deepseek_json(
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 4000,
    temperature: float = 0.25,
    timeout: float = 130.0,
    retries: int = 2,
) -> Optional[Dict[str, Any]]:
    sess = requests.Session()
    sess.trust_env = False
    last_exc: Optional[Exception] = None
    for attempt in range(retries):
        try:
            resp = sess.post(
                DEEPSEEK_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "deepseek-chat",
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "response_format": {"type": "json_object"},
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                return parsed
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < retries:
                continue
    if last_exc:
        raise last_exc
    return None


def _build_item_registry(
    news_bundle: Dict[str, Any],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    """为全量候选新闻分配全局唯一编号（P1../C1../G1../A1..），并格式化供 AI 选题主编审阅。"""
    item_map: Dict[str, Dict[str, Any]] = {}
    formatted_sections: Dict[str, str] = {}

    for cat, prefix in (("china_politics", "P"), ("china", "C"), ("global", "G"), ("ai", "A")):
        items = news_bundle.get(cat, [])
        lines: List[str] = []
        for idx, it in enumerate(items, start=1):
            ref_id = f"{prefix}{idx}"
            item_map[ref_id] = it
            fresh = it.get("freshness", "近期")
            res_cnt = int(it.get("resonance_sources", 1))
            res_badge = f" | {res_cnt}媒共现" if res_cnt >= 2 else ""
            region = f"/{it['region']}" if it.get("region") else ""
            summary = f" | 官方导语: {it['summary']}" if it.get("summary") else ""
            lines.append(
                f"[{ref_id}] ({it['source']}{region} | {fresh}{res_badge}) {it['title']}{summary}"
            )
        formatted_sections[cat] = "\n".join(lines) if lines else "（今日暂无候选条目）"

    return item_map, formatted_sections


def _format_personalization_block(personalization: Optional[Dict[str, Any]]) -> str:
    if not personalization:
        return ""
    role = personalization.get("reader_role", "")
    watchlist = personalization.get("watchlist_keywords") or []
    anti_hype = personalization.get("anti_hype", "")
    parts = ["【读者个性化画像（务必贴合此视角选题与提炼）】"]
    if role:
        parts.append(f"- 读者定位：{role}")
    if watchlist:
        parts.append(f"- 重点追踪雷达词（命中且有实质内容时优先入选）：{', '.join(str(w) for w in watchlist)}")
    if anti_hype:
        parts.append(f"- 反水文准则：{anti_hype}")
    return "\n".join(parts)


def _run_editorial_triage(
    api_key: str,
    item_map: Dict[str, Dict[str, Any]],
    formatted_sections: Dict[str, str],
    recent_events: List[str],
    report_date: str,
    personalization: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """第 2 级：独立 AI 选题会 —— 通读全量候选，完成语义同题聚类、跨天去重与个性化选题定稿。"""
    history_block = (
        "\n".join(f"- {ev}" for ev in recent_events[:35])
        if recent_events
        else "（暂无前序历史台账，今日为全新周期）"
    )
    profile_block = _format_personalization_block(personalization)

    prompt = f"""你是顶级国际政经与前沿科技情报编辑部的【选题总编】。今天是 {report_date}。
你的唯一任务是主持今日早报“选题会”：通读下方全量 {len(item_map)} 条来自全球主流外媒、顶级智库、AI 实验室与通信专刊的候选报道，先将**讲同一事件的不同媒体报道做语义聚类**，再按严格价值标准选出今日最值得深度精读的事件簇。

{profile_block}

【近 3 天已报道过的历史事件台账（用于增量判断）】
{history_block}

【全量候选池 0：中国政局、高层治理与智库观察（专题池）】
{formatted_sections['china_politics']}

【全量候选池 1：海外主流媒体涉华经贸、科技与外交】
{formatted_sections['china']}

【全量候选池 2：全球重要政经新闻】
{formatted_sections['global']}

【全量候选池 3：AI 与通信行业前沿（含 6G/5G-A/卫星/算力/大模型/开源社区）】
{formatted_sections['ai']}

### 选题总编四维筛选铁律：
1. **语义同题聚类 & 多源共振优先**：不同媒体即使标题措辞完全不同，只要围绕同一核心事件/议题，必须合并进同一个事件簇的 `ref_ids`（可跨池引用编号，如 `["C2", "C11", "G4"]`）。被多家跨地区权威媒体（如欧美财经 + 亚太日经/早报/南早）同时聚焦的事件优先级最高。
2. **结构性影响力与反水文**：优先选择政策拐点、重大外交/经贸博弈、央行与宏观异动、产业链迁移、大模型底层突破、芯片算力管制、6G/5G-A/AI-RAN/3GPP/卫星直连/光通信实质进展；果断淘汰无数据支撑的公关软文、琐碎社会奇闻、纯情绪评论。
3. **跨天增量新颖度**：对比上方【近 3 天已报道过的历史事件台账】，若某话题前几天已报过且今日**无实质新进展（无新数据、新决议、新表态或局势转折）**，直接淘汰，绝不炒冷饭。
4. **板块配额铁律**：
   - `politics_clusters`：精选 **3~4 个** 中国政局、高层治理、反腐/人事/体制动向深度事件簇；
   - `china_clusters`：精选 **5 个** 涉华经贸、科技博弈与大国外交核心事件簇；
   - `global_clusters`：精选 **5 个** 全球重大事件簇（不与涉华簇重复）；
   - `ai_clusters`：精选 **5~6 个** 前沿科技事件簇（其中**必须包含 1~2 个通信行业前沿事件簇**，如 6G、5G-A、AI-RAN、卫星通信、光通信、频谱或华为/中兴/爱立信/诺基亚/高通动态，只要候选池中有相关实质报道）。

请严格输出以下 JSON（不要输出任何多余文字）：
{{
  "politics_clusters": [
    {{
      "topic": "政局或治理核心简述（20字内）",
      "ref_ids": ["P1", "P4"],
      "editorial_note": "40字内选题理由与外媒政治观察视角提示"
    }}
  ],
  "china_clusters": [
    {{
      "topic": "事件核心简述（20字内）",
      "ref_ids": ["C1", "C8", "C19"],
      "editorial_note": "40字内选题理由与多媒视角对比提示"
    }}
  ],
  "global_clusters": [
    {{
      "topic": "事件核心简述",
      "ref_ids": ["G2", "G9"],
      "editorial_note": "选题理由与全球外溢影响提示"
    }}
  ],
  "ai_clusters": [
    {{
      "topic": "事件核心简述",
      "ref_ids": ["A3", "A12"],
      "editorial_note": "技术或产业变革核心信号提示"
    }}
  ]
}}"""

    try:
        parsed = _call_deepseek_json(
            api_key=api_key,
            system_prompt="你是眼光毒辣、判断克制的顶级国际新闻与科技情报选题总编，只输出合法 JSON。",
            user_prompt=prompt,
            max_tokens=2400,
            temperature=0.2,
            timeout=95.0,
        )
        if not parsed:
            return None

        cleaned: Dict[str, List[Dict[str, Any]]] = {}
        total_valid = 0
        for key in ("politics_clusters", "china_clusters", "global_clusters", "ai_clusters"):
            valid_clusters: List[Dict[str, Any]] = []
            for cl in parsed.get(key) or []:
                if not isinstance(cl, dict):
                    continue
                rids = [str(r).upper().strip() for r in (cl.get("ref_ids") or []) if str(r).upper().strip() in item_map]
                if rids:
                    valid_clusters.append(
                        {
                            "topic": str(cl.get("topic", "")).strip(),
                            "ref_ids": list(dict.fromkeys(rids)),
                            "editorial_note": str(cl.get("editorial_note", "")).strip(),
                        }
                    )
            cleaned[key] = valid_clusters
            total_valid += len(valid_clusters)

        return cleaned if total_valid >= 10 else None
    except Exception as exc:
        print(f"[ai_digest] 第 2 级 AI 选题会调用异常（将自动回退单阶段直写）: {exc}")
        return None


def _prefetch_cluster_excerpts(
    item_map: Dict[str, Dict[str, Any]],
    triage: Dict[str, List[Dict[str, Any]]],
    per_section: int = 3,
) -> int:
    """均匀为四大板块的入选事件簇补抓公开原文正文前段，避免早期板块耗尽配额。"""
    target_ids: List[str] = []
    seen_ids: Set[str] = set()
    for key in ("politics_clusters", "china_clusters", "global_clusters", "ai_clusters"):
        sec_added = 0
        for cl in triage.get(key) or []:
            if sec_added >= per_section:
                break
            for rid in cl.get("ref_ids") or []:
                it = item_map.get(rid)
                if it and rid not in seen_ids and not it.get("raw_full_text") and _can_fetch_fulltext(it.get("url", "")):
                    target_ids.append(rid)
                    seen_ids.add(rid)
                    sec_added += 1
                    break
    if not target_ids:
        return 0

    fetched = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        fmap = {
            pool.submit(fetch_public_article_text, item_map[rid]["url"], 9.0, 4500): rid
            for rid in target_ids
        }
        for fut in as_completed(fmap):
            rid = fmap[fut]
            body = fut.result()
            if body:
                item_map[rid]["raw_full_text"] = body
                fetched += 1
    return fetched


def _format_cluster_dossier(
    clusters: List[Dict[str, Any]],
    item_map: Dict[str, Dict[str, Any]],
    section_label: str,
) -> str:
    """将选题会定稿的事件簇组装为事实卷宗，并对无导语的条目显式标注防幻觉约束。"""
    blocks: List[str] = [f"=== {section_label}（共 {len(clusters)} 个定稿事件簇） ==="]
    for idx, cl in enumerate(clusters, start=1):
        blocks.append(
            f"\n【事件簇 {idx}】主题：{cl['topic']} | 总编提示：{cl.get('editorial_note', '')}"
        )
        for rid in cl["ref_ids"]:
            it = item_map[rid]
            region = f"/{it['region']}" if it.get("region") else ""
            blocks.append(f"  - [{rid}] 媒体：{it['source']}{region} ({it.get('published_str', '')})")
            blocks.append(f"    原标题：{it['title']}")
            if it.get("raw_full_text"):
                excerpt = it["raw_full_text"][:1000].replace("\n", " ")
                blocks.append(f"    公开原文前段：{excerpt}")
            elif it.get("summary"):
                blocks.append(f"    官方编辑导语：{it['summary']}")
            else:
                blocks.append("    信息边界：[仅标题，无正文导语，严禁脑补未提及数字或引语]")
    return "\n".join(blocks)


def _attach_links_from_map(
    articles: List[Dict[str, Any]],
    item_map: Dict[str, Dict[str, Any]],
    watchlist_keywords: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """挂接原始外媒链接，并基于雷达关键词自动标注个性化命中标签。"""
    wl = [str(w).lower() for w in (watchlist_keywords or []) if str(w).strip()]
    enriched: List[Dict[str, Any]] = []
    for art in articles:
        refs = []
        seen_urls: Set[str] = set()
        for r in art.get("ref_indices") or []:
            rid = str(r).upper().strip()
            c = item_map.get(rid)
            if c and c.get("url") and c["url"] not in seen_urls:
                seen_urls.add(c["url"])
                refs.append(
                    {
                        "source": c["source"],
                        "title": c["title"],
                        "url": c["url"],
                    }
                )
        art["references"] = refs
        if wl:
            hay = f"{art.get('title', '')} {art.get('fact_detail', '')} {art.get('tag', '')}".lower()
            hits = [w for w in (watchlist_keywords or []) if str(w).lower() in hay]
            art["watchlist_hits"] = hits[:3]
        enriched.append(art)
    return enriched


def _write_china_batch(
    api_key: str,
    dossier_text: str,
    report_date: str,
    profile_block: str,
) -> Dict[str, Any]:
    """并发批次 A：撰写【中国政局与治理】与【海外看中国经贸外交】。"""
    prompt = f"""你是供职于顶级国际新闻编辑部的资深中国政经主笔。今天是 {report_date}。
{profile_block}

请严格锚定下方事实卷宗，撰写【板块零：中国政局与治理】和【板块一：海外看中国经贸与外交】。

{dossier_text}

请严格按以下 JSON 格式输出（禁止输出 Markdown 代码块标记）：
{{
  "china_politics": [
    {{
      "title": "精炼中文标题（24字以内，准确克制）",
      "tag": "分类标签（如：高层治理 / 政治生态 / 组织人事 / 反腐监督 / 智库观察）",
      "sources": ["报道媒体简写1", "报道媒体简写2"],
      "fact_detail": "180-280 字的完整事件与调研脉络：严格依据卷宗事实；若仅标题无导语，如实陈述已知事实与客观背景，严禁编造具体数字或引语。",
      "media_angle": "80-130 字的外媒视角与立场拆解：点明欧美/亚太媒体或智库如何解读中国内部治理逻辑。",
      "impact": "50-90 字的制度与后续观察点。",
      "ref_indices": ["P1"]
    }}
  ],
  "china_focus": [
    {{
      "title": "精炼中文标题（24字以内）",
      "tag": "分类标签（如：中美经贸 / 宏观政策 / 产业链 / 地缘外交 / 科技博弈）",
      "sources": ["报道媒体简写1", "报道媒体简写2"],
      "fact_detail": "180-280 字的完整事件脉络，严格忠实于卷宗事实。",
      "media_angle": "80-130 字的外媒视角拆解：若欧美与亚太媒体同题报道，重点对比口径差异。",
      "impact": "50-90 字的延伸影响与后续观察点。",
      "ref_indices": ["C1", "C8"]
    }}
  ]
}}"""
    parsed = _call_deepseek_json(
        api_key=api_key,
        system_prompt="你是事实至上、文字克制的顶级国际中国政经主笔，只输出合法 JSON。",
        user_prompt=prompt,
        max_tokens=4200,
        temperature=0.25,
        timeout=140.0,
    )
    return parsed or {}


def _write_global_ai_batch(
    api_key: str,
    dossier_text: str,
    report_date: str,
    profile_block: str,
) -> Dict[str, Any]:
    """并发批次 B：撰写【全球重要新闻】与【AI 与通信行业前沿】，彻底消除长输出末尾截断问题。"""
    prompt = f"""你是供职于顶级国际媒体与硬科技情报编辑部的资深全球科技经济主笔，精通全球宏观、AI 大模型与 6G/5G-A 通信前沿。今天是 {report_date}。
{profile_block}

请严格锚定下方事实卷宗，撰写【板块二：全球重要新闻】和【板块三：AI 与通信行业前沿】。

{dossier_text}

请严格按以下 JSON 格式输出（禁止输出 Markdown 代码块标记）：
{{
  "global_headlines": [
    {{
      "title": "精炼中文标题（24字以内）",
      "tag": "分类标签（如：地缘政治 / 宏观央行 / 欧美政局 / 能源贸易 / 亚太中东）",
      "sources": ["报道媒体简写"],
      "fact_detail": "160-250 字的完整事件脉络，严格忠实于卷宗事实细节，严禁脑补未提及数字。",
      "why_it_matters": "75-115 字的深度解读：这件事为何重要？对全球市场、地缘格局或中国有什么外溢影响？",
      "ref_indices": ["G2"]
    }}
  ],
  "ai_frontier": [
    {{
      "title": "精炼中文标题（24字以内）",
      "tag": "分类标签（如：大模型进展 / 芯片算力 / AI应用 / 中美AI竞合 / 6G与通信 / 卫星与算网 / 资本与监管）",
      "sources": ["报道媒体简写"],
      "fact_detail": "160-250 字的完整动态还原：谁发布了什么模型/芯片/6G与通信进展/商业动作，核心事实与技术细节是什么。",
      "tech_takeaway": "75-115 字的产业与技术信号：背后的技术演进方向、标准/算力竞争格局变化或对从业者的实质启示。",
      "ref_indices": ["A3"]
    }}
  ]
}}"""
    parsed = _call_deepseek_json(
        api_key=api_key,
        system_prompt="你是事实至上、深谙全球宏观与 AI/6G 通信前沿的首席科技经济主笔，只输出合法 JSON。",
        user_prompt=prompt,
        max_tokens=4200,
        temperature=0.25,
        timeout=140.0,
    )
    return parsed or {}


def _synthesize_overview(
    api_key: str,
    draft_sections: Dict[str, List[Dict[str, Any]]],
    report_date: str,
    profile_block: str,
) -> Dict[str, Any]:
    """基于已定稿的四大板块内容，提炼 1 分钟全景导读与分类推送高亮焦点。"""
    bullets: List[str] = []
    for label, key in (
        ("政局", "china_politics"),
        ("涉华", "china_focus"),
        ("全球", "global_headlines"),
        ("AI/通信", "ai_frontier"),
    ):
        for art in draft_sections.get(key) or []:
            hits = art.get("watchlist_hits") or []
            hit_str = f" [关注:{','.join(hits)}]" if hits else ""
            bullets.append(f"- [{label}]{hit_str} {art.get('title', '')}：{art.get('fact_detail', '')[:85]}")

    prompt = f"""你是早报总编。今天是 {report_date}。
{profile_block}

以下是今天四大板块已定稿的深度精读摘要：
{chr(10).join(bullets)}

请输出今日【1分钟全景导读】与【手机锁屏推送必看焦点】，严格输出合法 JSON：
{{
  "daily_overview": "160-220 字的今日全景导读：把中国政局、涉华经贸外交、全球要闻、AI与通信前沿的主线串成清晰图景。",
  "top_highlights": [
    "[政局/涉华] 一句话直击今日最核心涉华或政局信号（26-42字）",
    "[全球] 一句话直击今日最核心全球政经信号（26-42字）",
    "[AI/6G] 一句话直击今日最核心AI或6G通信前沿信号（26-42字）",
    "[关注] 若有命中读者重点关注雷达词的头条再补1条；否则补今日最值得留意的盲点信号（26-42字）"
  ]
}}"""
    try:
        parsed = _call_deepseek_json(
            api_key=api_key,
            system_prompt="你是精炼客观的早报总编，只输出合法 JSON。",
            user_prompt=prompt,
            max_tokens=900,
            temperature=0.25,
            timeout=60.0,
        )
        if parsed and parsed.get("daily_overview"):
            return parsed
    except Exception as exc:
        print(f"[ai_digest] 导读提炼调用异常（使用兜底导读）: {exc}")

    fallback_hl = [
        f"[{tag}] {art.get('title', '')}"
        for tag, key in (("政局", "china_politics"), ("涉华", "china_focus"), ("全球", "global_headlines"), ("AI/通信", "ai_frontier"))
        for art in (draft_sections.get(key) or [])[:1]
    ]
    return {
        "daily_overview": "今日早报已覆盖外媒看中国政局、涉华经贸外交、全球宏观地缘及 AI 与 6G 通信前沿动态，请按板块浏览完整中文精读。",
        "top_highlights": fallback_hl[:4],
    }


def generate_daily_digest(
    news_bundle: Dict[str, Any],
    report_date: str,
    recent_events: Optional[List[str]] = None,
    personalization: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """执行「第 2 级 AI 选题会 -> 均匀正文补抓 -> 第 3 级并发双批主笔 -> 总编导读」完整精读流水线。"""
    api_key = _load_api_key()
    if not api_key:
        print("[ai_digest] 未检测到 DEEPSEEK_API_KEY，跳过 AI 编译，将使用原始快讯降级渲染。")
        return None

    politics_items = news_bundle.get("china_politics", [])
    china_items = news_bundle.get("china", [])
    global_items = news_bundle.get("global", [])
    ai_items = news_bundle.get("ai", [])
    if not (politics_items or china_items or global_items or ai_items):
        return None

    item_map, formatted_sections = _build_item_registry(news_bundle)
    profile_block = _format_personalization_block(personalization)
    watchlist_keywords = (personalization or {}).get("watchlist_keywords") or []

    print(f"      [选题会] 正在审阅全量 {len(item_map)} 条去重候选报道并执行语义聚类...")
    triage = _run_editorial_triage(
        api_key=api_key,
        item_map=item_map,
        formatted_sections=formatted_sections,
        recent_events=recent_events or [],
        report_date=report_date,
        personalization=personalization,
    )

    if triage:
        p_cnt = len(triage["politics_clusters"])
        c_cnt = len(triage["china_clusters"])
        g_cnt = len(triage["global_clusters"])
        a_cnt = len(triage["ai_clusters"])
        excerpts_cnt = _prefetch_cluster_excerpts(item_map, triage, per_section=3)
        print(
            f"      [选题会定稿] 中国政局 {p_cnt} 簇 / 涉华经贸 {c_cnt} 簇 / 全球 {g_cnt} 簇 / AI与通信 {a_cnt} 簇 "
            f"(均匀补抓 {excerpts_cnt} 篇公开正文锚定事实)"
        )
        china_dossier = "\n\n".join(
            [
                _format_cluster_dossier(triage["politics_clusters"], item_map, "板块零：海外看中国政局与治理"),
                _format_cluster_dossier(triage["china_clusters"], item_map, "板块一：海外看中国经贸与外交"),
            ]
        )
        global_ai_dossier = "\n\n".join(
            [
                _format_cluster_dossier(triage["global_clusters"], item_map, "板块二：全球重要新闻"),
                _format_cluster_dossier(triage["ai_clusters"], item_map, "板块三：AI 与通信行业前沿"),
            ]
        )
    else:
        fallback_bundle = {
            "china_politics": politics_items[:15],
            "china": china_items[:20],
            "global": global_items[:20],
            "ai": ai_items[:20],
        }
        item_map, fb_sections = _build_item_registry(fallback_bundle)
        china_dossier = (
            f"【中国政局候选】\n{fb_sections['china_politics']}\n\n"
            f"【涉华经贸外交候选】\n{fb_sections['china']}"
        )
        global_ai_dossier = (
            f"【全球候选】\n{fb_sections['global']}\n\n"
            f"【AI与通信候选】\n{fb_sections['ai']}"
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_china = pool.submit(_write_china_batch, api_key, china_dossier, report_date, profile_block)
            fut_global_ai = pool.submit(_write_global_ai_batch, api_key, global_ai_dossier, report_date, profile_block)
            res_china = fut_china.result()
            res_global_ai = fut_global_ai.result()

        draft_sections = {
            "china_politics": _attach_links_from_map(res_china.get("china_politics", []), item_map, watchlist_keywords),
            "china_focus": _attach_links_from_map(res_china.get("china_focus", []), item_map, watchlist_keywords),
            "global_headlines": _attach_links_from_map(res_global_ai.get("global_headlines", []), item_map, watchlist_keywords),
            "ai_frontier": _attach_links_from_map(res_global_ai.get("ai_frontier", []), item_map, watchlist_keywords),
        }

        if not any(draft_sections.values()):
            return None

        overview_res = _synthesize_overview(api_key, draft_sections, report_date, profile_block)

        # 收集已入选深度精读的 URL 与缓存的公开正文，供「原文速览」做增量去重与免重复抓取
        used_urls: Set[str] = set()
        cached_fulltext: Dict[str, str] = {}
        for sec in draft_sections.values():
            for art in sec:
                for ref in art.get("references") or []:
                    if ref.get("url"):
                        used_urls.add(ref["url"])
        for it in item_map.values():
            if it.get("url") and it.get("raw_full_text"):
                cached_fulltext[it["url"]] = it["raw_full_text"]

        return {
            "daily_overview": overview_res.get("daily_overview", ""),
            "top_highlights": overview_res.get("top_highlights", []),
            **draft_sections,
            "_runtime": {
                "used_urls": used_urls,
                "cached_fulltext": cached_fulltext,
            },
        }
    except Exception as exc:
        print(f"[ai_digest] 第 3 级并发主笔撰稿失败: {exc}")
        return None


def _translate_single_full_article(
    api_key: str,
    item: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """对已抓取到公开完整正文的报道进行忠实、流畅的逐段完整中文翻译。"""
    raw_text = (item.get("raw_full_text") or "").strip()
    if not raw_text:
        return None

    prompt = f"""你是专业国际新闻翻译。请将以下来自 {item.get('source', '外媒')} 的英文报道**完整、忠实、流畅地逐段翻译为中文**（不要删减核心段落，保留新闻报道的客观语气与完整细节）。

【原文标题】
{item.get('title', '')}

【原文正文】
{raw_text}

请严格按以下 JSON 格式输出（不要输出 Markdown 代码块标记或多余文字）：
{{
  "zh_title": "准确流畅的中文标题",
  "key_point": "30-45 字的一句话全文核心提炼",
  "paragraphs": [
    "第一段完整中文译文...",
    "第二段完整中文译文..."
  ]
}}"""

    try:
        parsed = _call_deepseek_json(
            api_key=api_key,
            system_prompt="你是严谨专业的新闻笔译专家，忠实还原原文全部信息，只输出合法 JSON。",
            user_prompt=prompt,
            max_tokens=4000,
            temperature=0.2,
            timeout=120.0,
        )
        if not parsed:
            return None
        paras = [str(p).strip() for p in (parsed.get("paragraphs") or []) if str(p).strip()]
        if not paras:
            return None
        return {
            "zh_title": str(parsed.get("zh_title", "")).strip(),
            "key_point": str(parsed.get("key_point", "")).strip(),
            "zh_full_paragraphs": paras,
            "is_full_translation": True,
        }
    except Exception as exc:
        print(f"[ai_digest] 全文翻译失败（将回退摘要模式）: {exc}")
        return None


def translate_quick_briefs(
    brief_items: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """调用 DeepSeek：有完整公开正文的条目做逐段全文翻译，付费墙/受限条目基于官方导语做高质量摘要编译。"""
    if not brief_items:
        return brief_items

    api_key = _load_api_key()
    if not api_key:
        return brief_items

    enriched: List[Dict[str, Any]] = [dict(it) for it in brief_items]

    fulltext_indices = [i for i, it in enumerate(enriched) if it.get("raw_full_text")]
    if fulltext_indices:
        with ThreadPoolExecutor(max_workers=4) as pool:
            future_map = {
                pool.submit(_translate_single_full_article, api_key, enriched[idx]): idx
                for idx in fulltext_indices
            }
            for future in as_completed(future_map):
                idx = future_map[future]
                res = future.result()
                if res:
                    enriched[idx].update(res)

    summary_indices = [i for i, it in enumerate(enriched) if not it.get("is_full_translation")]
    if not summary_indices:
        return enriched

    lines = []
    for seq, idx in enumerate(summary_indices, start=1):
        it = enriched[idx]
        snippet = f" | 官方导语: {it['summary']}" if it.get("summary") else ""
        lines.append(f"[{seq}] ({it.get('source', '')}) {it.get('title', '')}{snippet}")

    prompt = f"""请将以下 {len(summary_indices)} 条海外主流媒体新闻逐条翻译并整理为中文速读，方便读者在手机上点击展开直接看懂核心脉络。

【待编译快讯列表】
{chr(10).join(lines)}

请严格按以下 JSON 格式输出（不要输出 Markdown 代码块标记或多余文字）：
{{
  "items": [
    {{
      "id": 1,
      "zh_title": "准确流畅的中文标题翻译（28字以内）",
      "zh_detail": "110-180 字的中文编译内容：忠实翻译原文标题与官方编辑导语中的所有事实细节，并补充简明客观背景；严禁编造原文未提及的具体数字或引语。",
      "key_point": "25-40 字的一句话核心看点或影响提示"
    }}
  ]
}}

要求：必须覆盖全部 {len(summary_indices)} 条，id 与输入编号 1~{len(summary_indices)} 一一对应。"""

    try:
        parsed = _call_deepseek_json(
            api_key=api_key,
            system_prompt="你是严谨专业的新闻翻译与国际编辑，只输出合法 JSON。",
            user_prompt=prompt,
            max_tokens=4200,
            temperature=0.25,
            timeout=120.0,
        )
        if parsed:
            trans_map = {
                int(x["id"]): x
                for x in parsed.get("items", [])
                if isinstance(x, dict) and str(x.get("id", "")).isdigit()
            }
            for seq, idx in enumerate(summary_indices, start=1):
                tr = trans_map.get(seq)
                if tr:
                    enriched[idx]["zh_title"] = tr.get("zh_title", "")
                    enriched[idx]["zh_detail"] = tr.get("zh_detail", "")
                    enriched[idx]["key_point"] = tr.get("key_point", "")
    except Exception as exc:
        print(f"[ai_digest] 快讯批量翻译失败（将回退原文标题）: {exc}")
    return enriched
