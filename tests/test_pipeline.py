"""核心管线单元测试：验证三级漏斗的去重、多媒共振、7天跨日记忆、两阶段引用挂接与渲染归档。"""

import tempfile
import unittest
from pathlib import Path

from src.ai_digest import _attach_links_from_map, _build_item_registry
from src.fetcher import (
    _annotate_cross_source_resonance,
    _is_noise,
    _normalize_title_key,
    _select_balanced,
    _strip_google_news_suffix,
)
from src.history import load_prior_history, save_today_history
from src.notifier import _build_notification_payload
from src.renderer import render_html_report, select_quick_briefs, update_archive_index


class TestPipeline(unittest.TestCase):
    def test_strip_google_news_suffix(self) -> None:
        title, outlet = _strip_google_news_suffix("China unveils new stimulus plan - Financial Times")
        self.assertEqual(title, "China unveils new stimulus plan")
        self.assertEqual(outlet, "Financial Times")

    def test_noise_filter(self) -> None:
        self.assertTrue(_is_noise("Best Deals on Laptops Today", ["best deals"]))
        self.assertFalse(_is_noise("China trade surplus beats forecast", ["best deals"]))

    def test_normalize_title_key(self) -> None:
        self.assertEqual(
            _normalize_title_key("US-China Tariff Talks Resume!"),
            _normalize_title_key("us china tariff talks resume"),
        )

    def test_cross_source_resonance_detection(self) -> None:
        items = [
            {"title": "Ericsson and Nvidia unveil new 6G AI-RAN testbed architecture", "summary": "", "source": "Light Reading"},
            {"title": "Nvidia partners with Ericsson on 6G AI-RAN architecture testbed", "summary": "", "source": "Reuters"},
            {"title": "Unrelated coffee harvest in Brazil rises", "summary": "", "source": "Bloomberg"},
        ]
        _annotate_cross_source_resonance(items)
        self.assertEqual(items[0]["resonance_sources"], 2)
        self.assertEqual(items[1]["resonance_sources"], 2)
        self.assertEqual(items[2]["resonance_sources"], 1)

    def test_history_memory_excludes_prior_days_but_keeps_same_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hpath = Path(tmp) / "seen_history.json"
            sample_digest = {
                "china_focus": [
                    {
                        "title": "旧事件标题",
                        "tag": "中美经贸",
                        "references": [
                            {"source": "FT", "title": "Old FT Story on Tariffs", "url": "https://www.ft.com/content/abc?utm=1"}
                        ],
                    }
                ],
                "global_headlines": [],
                "ai_frontier": [],
            }
            save_today_history(hpath, "2026-12-12", sample_digest, memory_days=7)

            # 同一天（2026-12-12）手动重跑：不应屏蔽当天刚写入的 URL
            same_day = load_prior_history(hpath, "2026-12-12", memory_days=7)
            self.assertEqual(len(same_day["seen_urls"]), 0)

            # 次日（2026-12-13）早报运行：应精确屏蔽昨日已报 URL 与标题指纹，并加载历史事件台账
            next_day = load_prior_history(hpath, "2026-12-13", memory_days=7)
            self.assertIn("https://www.ft.com/content/abc", next_day["seen_urls"])
            self.assertEqual(len(next_day["recent_events"]), 1)
            self.assertIn("旧事件标题", next_day["recent_events"][0])

    def test_registry_and_cross_bucket_links(self) -> None:
        bundle = {
            "china": [{"title": "China story", "source": "FT", "url": "https://ft.com/1", "region": "欧洲"}],
            "global": [{"title": "Global story", "source": "Reuters", "url": "https://reuters.com/2", "region": "全球"}],
            "ai": [],
        }
        imap, _ = _build_item_registry(bundle)
        articles = [{"title": "合并报道", "ref_indices": ["C1", "G1"]}]
        enriched = _attach_links_from_map(articles, imap)
        self.assertEqual(len(enriched[0]["references"]), 2)

    def test_select_balanced_caps_single_feed(self) -> None:
        items = [
            {"title": f"Headline {i}", "feed_name": "FeedA", "score": 20 - i}
            for i in range(6)
        ] + [
            {"title": f"Other {i}", "feed_name": "FeedB", "score": 10 - i}
            for i in range(4)
        ]
        selected = _select_balanced(items, limit=6, max_per_feed=3)
        feed_a_count = sum(1 for x in selected if x["feed_name"] == "FeedA")
        self.assertEqual(feed_a_count, 3)
        self.assertEqual(len(selected), 6)

    def test_render_and_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reports_dir = Path(tmp)
            (reports_dir / "2026-12-12.html").write_text("old", encoding="utf-8")
            (reports_dir / "2026-12-13.html").write_text("new", encoding="utf-8")
            archive = update_archive_index(reports_dir, max_days=30)
            self.assertEqual(archive[0]["date"], "2026-12-13")

            html_out = render_html_report(
                report_date="2026-12-13",
                generated_at_bjt="2026-12-13 07:30",
                config={"project": {"name": "测试日报"}, "limits": {"quick_brief_count": 5}},
                news_bundle={"china": [], "global": [], "ai": [], "meta": {"ok_feeds": 1, "total_feeds": 2}},
                digest={
                    "daily_overview": "测试导读",
                    "top_highlights": ["焦点一", "焦点二"],
                    "china_focus": [
                        {
                            "title": "外媒关注中国产业升级",
                            "tag": "产业链",
                            "sources": ["FT"],
                            "fact_detail": "详细事件内容。",
                            "media_angle": "外媒视角拆解。",
                            "impact": "后续观察。",
                            "references": [],
                        }
                    ],
                    "global_headlines": [],
                    "ai_frontier": [],
                },
                archive_dates=archive,
            )
            self.assertIn("外媒关注中国产业升级", html_out)
            self.assertIn("2026-12-12.html", html_out)

    def test_incremental_quick_briefs_excludes_used(self) -> None:
        bundle = {
            "china_politics": [],
            "china": [
                {"title": "Used story", "url": "https://example.com/1", "score": 20},
                {"title": "Fresh story", "url": "https://example.com/2", "score": 15},
            ],
            "global": [],
            "ai": [],
        }
        briefs = select_quick_briefs(bundle, limit=10, exclude_urls={"https://example.com/1"})
        self.assertEqual(len(briefs), 1)
        self.assertEqual(briefs[0]["url"], "https://example.com/2")

    def test_notification_payload(self) -> None:
        payload = _build_notification_payload(
            "2026-12-20",
            {
                "daily_overview": "总览测试",
                "top_highlights": ["要点1", "要点2", "要点3"],
                "china_politics": [{"title": "政局新闻", "watchlist_hits": ["政治局"]}],
                "china_focus": [],
                "global_headlines": [],
                "ai_frontier": [{"title": "6G新进展", "watchlist_hits": ["6G"]}],
            },
            {"meta": {"ok_feeds": 35, "total_feeds": 38}},
        )
        self.assertIn("2026-12-20", payload["title"])
        self.assertIn("要点1", payload["body"])
        self.assertIn("关注命中 2", payload["subtitle"])
        self.assertEqual(len(payload["watchlist_items"]), 2)


if __name__ == "__main__":
    unittest.main()
