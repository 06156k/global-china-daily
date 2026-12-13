"""核心管线单元测试：验证去重、评分、降级渲染与归档索引。"""

import tempfile
import unittest
from pathlib import Path

from src.fetcher import _is_noise, _normalize_title_key, _select_balanced, _strip_google_news_suffix
from src.notifier import _build_notification_payload
from src.renderer import render_html_report, update_archive_index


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

    def test_notification_payload(self) -> None:
        payload = _build_notification_payload(
            "2026-12-13",
            {"top_highlights": ["要点1", "要点2", "要点3"]},
        )
        self.assertIn("2026-12-13", payload["title"])
        self.assertIn("要点1", payload["body"])


if __name__ == "__main__":
    unittest.main()
