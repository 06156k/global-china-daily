"""DeepSeek AI 深度精读编译引擎：将海外主流媒体 RSS 提炼为免跳外链的完整中文日报。"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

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


def _format_candidates(items: List[Dict[str, Any]], prefix: str) -> str:
    lines: List[str] = []
    for idx, it in enumerate(items, start=1):
        snippet = f" | 摘要: {it['summary']}" if it.get("summary") else ""
        region = f"/{it['region']}" if it.get("region") else ""
        lines.append(
            f"[{prefix}{idx}] ({it['source']}{region}, {it.get('published_str', '')}) {it['title']}{snippet}"
        )
    return "\n".join(lines) if lines else "（今日暂无候选条目）"


def _attach_links(
    articles: List[Dict[str, Any]],
    candidates: List[Dict[str, Any]],
    prefix: str,
) -> List[Dict[str, Any]]:
    """根据 AI 返回的 ref_indices 挂接原始报道链接，方便读者按需核查原文。"""
    enriched: List[Dict[str, Any]] = []
    for art in articles:
        refs = []
        raw_indices = art.get("ref_indices") or []
        for r in raw_indices:
            idx_str = str(r).upper().replace(prefix, "").strip()
            if idx_str.isdigit():
                pos = int(idx_str) - 1
                if 0 <= pos < len(candidates):
                    c = candidates[pos]
                    refs.append(
                        {
                            "source": c["source"],
                            "title": c["title"],
                            "url": c["url"],
                        }
                    )
        art["references"] = refs
        enriched.append(art)
    return enriched


def generate_daily_digest(
    news_bundle: Dict[str, Any],
    report_date: str,
) -> Optional[Dict[str, Any]]:
    """调用 DeepSeek 将三大板块的英文/外媒候选报道编译成深度中文日报 JSON。"""
    api_key = _load_api_key()
    if not api_key:
        print("[ai_digest] 未检测到 DEEPSEEK_API_KEY，跳过 AI 编译，将使用原始快讯降级渲染。")
        return None

    china_items = news_bundle.get("china", [])
    global_items = news_bundle.get("global", [])
    ai_items = news_bundle.get("ai", [])
    if not (china_items or global_items or ai_items):
        return None

    china_text = _format_candidates(china_items, "C")
    global_text = _format_candidates(global_items, "G")
    ai_text = _format_candidates(ai_items, "A")

    prompt = f"""你是一位供职于顶级国际新闻编辑部的资深总编，精通中英文、国际政治经济与前沿 AI 科技。
今天是 {report_date}。请基于以下从路透社、美联社、FT、彭博、纽约时报、华尔街日报、BBC、经济学人、日经亚洲、南华早报、联合早报、半岛电视台及硅谷科技媒体抓取的最新一手报道，撰写一份**内容详实、客观立体、手机上无需点开外链就能彻底看懂**的《海外视野每日精读》。

【候选池 1：海外主流媒体涉华报道 (编号 C1~C{len(china_items)})】
{china_text}

【候选池 2：全球重要新闻 (编号 G1~G{len(global_items)})】
{global_text}

【候选池 3：AI 与通信前沿动态 (编号 A1~A{len(ai_items)})】
{ai_text}

请严格按以下 JSON 格式输出（禁止输出 Markdown 代码块标记或任何多余解释文字）：
{{
  "daily_overview": "150-220 字的今日全景导读：用流畅的新闻综述笔法，把今日【海外看中国】【全球要闻】【AI前沿】三条主线串起来，提炼出今天最值得关注的宏观风向。",
  "top_highlights": [
    "今日必看 1（25-40字，适合手机推送通知预览，直击核心事实）",
    "今日必看 2（25-40字）",
    "今日必看 3（25-40字）"
  ],
  "china_focus": [
    {{
      "title": "精炼中文标题（24字以内，信息密度高）",
      "tag": "分类标签（如：中美经贸 / 宏观政策 / 产业链 / 地缘外交 / 科技博弈 / 社会观察）",
      "sources": ["报道媒体简写1", "报道媒体简写2"],
      "fact_detail": "180-280 字的完整事件脉络：讲清楚谁发声或采取了什么行动、核心数据/政策/时间节点是什么、前因后果是什么，让读者不点原文也能完整掌握。",
      "media_angle": "70-120 字的外媒视角拆解：点明这些海外媒体报道的侧重点或叙事框架；若多家不同地区媒体（如欧美 vs 日经/早报）同时报道，对比它们的口径差异。",
      "impact": "50-90 字的延伸影响与后续观察点：这件事对中国经济/企业/外交或全球格局意味着什么？接下来关注什么信号？",
      "ref_indices": ["C1", "C4"]
    }}
  ],
  "global_headlines": [
    {{
      "title": "精炼中文标题（24字以内）",
      "tag": "分类标签（如：地缘政治 / 宏观央行 / 欧美政局 / 能源贸易 / 亚太中东）",
      "sources": ["报道媒体简写"],
      "fact_detail": "160-240 字的完整事件脉络，交代清楚关键人物、数据与局势演变。",
      "why_it_matters": "70-110 字的深度解读：这件事为何重要？对全球经济、金融市场或中国有什么外溢影响？",
      "ref_indices": ["G1"]
    }}
  ],
  "ai_frontier": [
    {{
      "title": "精炼中文标题（24字以内）",
      "tag": "分类标签（如：大模型进展 / 芯片算力 / AI应用 / 中美AI竞合 / 6G与通信 / 卫星与算网 / 资本与监管）",
      "sources": ["报道媒体简写"],
      "fact_detail": "150-230 字的完整动态还原：谁发布了什么产品/模型/标准/技术/政策，核心亮点或参数变化是什么。",
      "tech_takeaway": "70-110 字的产业与技术信号：这背后的商业逻辑、标准演进、竞争格局变化或对行业的影响是什么？",
      "ref_indices": ["A1"]
    }}
  ]
}}

严格要求：
1. **数量要求**：`china_focus` 输出 **5~6 篇**；`global_headlines` 输出 **5~6 篇**；`ai_frontier` 输出 **5~6 篇**（其中**必须包含 1~2 篇通信行业前沿报道**，如 6G、5G-A、AI-RAN、3GPP 标准、卫星直连、光通信或华为/中兴/爱立信/诺基亚/高通动态，只要候选池中有相关条目）。
2. **去重聚类**：如果多条候选新闻讲的是同一件事（例如 Reuters、FT、日经都报道了同一项关税或政策），请合并为一篇深度条目，把相关编号都放进 `ref_indices`，并在 `media_angle` 中做多视角对比。
3. **客观严谨**：只基于候选池中提供的标题、摘要与公认背景事实展开，严禁编造具体数字、引语或不存在的政策；遇到标题信息有限的条目，如实陈述已知事实并重点分析背景脉络。
4. **中文表达**：地名、机构名、人名使用规范中文译名（首次提及专业缩写可保留英文，如 Fed、TSMC、LLM），语言像《财新》或《经济学人·商论》一样克制、有信息量、无标题党。"""

    try:
        sess = requests.Session()
        sess.trust_env = False
        resp = sess.post(
            DEEPSEEK_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [
                    {
                        "role": "system",
                        "content": "你是严谨客观、文字精炼的顶级国际新闻与科技总编，只输出合法 JSON。",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.3,
                "max_tokens": 5800,
                "response_format": {"type": "json_object"},
            },
            timeout=140.0,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            return None

        parsed["china_focus"] = _attach_links(parsed.get("china_focus", []), china_items, "C")
        parsed["global_headlines"] = _attach_links(parsed.get("global_headlines", []), global_items, "G")
        parsed["ai_frontier"] = _attach_links(parsed.get("ai_frontier", []), ai_items, "A")
        return parsed
    except Exception as exc:
        print(f"[ai_digest] DeepSeek API 调用失败: {exc}")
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
        sess = requests.Session()
        sess.trust_env = False
        resp = sess.post(
            DEEPSEEK_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [
                    {
                        "role": "system",
                        "content": "你是严谨专业的新闻笔译专家，忠实还原原文全部信息，只输出合法 JSON。",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
                "max_tokens": 4000,
                "response_format": {"type": "json_object"},
            },
            timeout=120.0,
        )
        resp.raise_for_status()
        parsed = json.loads(resp.json()["choices"][0]["message"]["content"])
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
    """调用 DeepSeek：有完整公开正文的条目做逐段全文翻译，付费墙/受限条目做高质量摘要编译。"""
    if not brief_items:
        return brief_items

    api_key = _load_api_key()
    if not api_key:
        return brief_items

    enriched: List[Dict[str, Any]] = [dict(it) for it in brief_items]

    # 1. 对已抓取到公开完整正文的条目，并发执行逐段全文中文翻译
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

    # 2. 对未获取到全文（如 FT/WSJ/Bloomberg 等付费墙媒体）的条目，批量生成准确中文标题与摘要编译
    summary_indices = [i for i, it in enumerate(enriched) if not it.get("is_full_translation")]
    if not summary_indices:
        return enriched

    lines = []
    for seq, idx in enumerate(summary_indices, start=1):
        it = enriched[idx]
        snippet = f" | 摘要: {it['summary']}" if it.get("summary") else ""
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
      "zh_detail": "110-170 字的中文编译内容：忠实翻译原文标题与摘要信息，并补充必要的客观事件背景脉络；严禁编造原文未提及的具体数字或引语。",
      "key_point": "25-40 字的一句话核心看点或影响提示"
    }}
  ]
}}

要求：必须覆盖全部 {len(summary_indices)} 条，id 与输入编号 1~{len(summary_indices)} 一一对应。"""

    try:
        sess = requests.Session()
        sess.trust_env = False
        resp = sess.post(
            DEEPSEEK_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [
                    {
                        "role": "system",
                        "content": "你是严谨专业的新闻翻译与国际编辑，只输出合法 JSON。",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.25,
                "max_tokens": 4200,
                "response_format": {"type": "json_object"},
            },
            timeout=120.0,
        )
        resp.raise_for_status()
        parsed = json.loads(resp.json()["choices"][0]["message"]["content"])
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

