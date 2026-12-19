"""Offline API fixtures. No credential lookup or network access."""

import importlib.util
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "comments.py"
spec = importlib.util.spec_from_file_location("comments", SOURCE)
comments = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comments)
NOW = datetime(2026, 5, 8, 16, tzinfo=comments.TZ)


def post(kind="answer", path="answer/1", age=0):
    host = "zhuanlan" if kind == "article" else "www"
    return dict(
        ContentType=kind,
        Title=kind,
        Url=f"https://{host}.zhihu.com/{path}?from=test",
        CreatedAt=int(NOW.timestamp()) - age,
    )


def page(*items, more=None):
    return dict(Items=list(items), Paging=dict(IsEnd=more is None, NextOffset=more))


class Discussions(unittest.TestCase):
    def collect(self, *responses):
        self.api = Mock(side_effect=responses)
        return comments.collect(self.api, comments.start(NOW, 7))

    def test_recent_supported_posts_only(self):
        week = 7 * 86400
        report = self.collect(
            page(
                post(),
                post(),
                post("article", "p/2"),
                post("pin", "pin/3"),
                post("zvideo", "zvideo/4", week),
                post("question", "question/5"),
                post("answer", "answer/6", week + 1),
            ),
            page(),
            page(),
            page(),
            page(),
        )
        self.assertEqual(report["status"], "ok")
        self.assertEqual(
            [x["kind"] for x in report["posts"]], ["answer", "article", "pin", "zvideo"]
        )
        self.assertEqual(report["checked"], 4)
        self.assertNotIn("?from", str(report))

    def test_empty_pages_threads_and_privacy(self):
        rid = 2**62
        row = dict(
            Comment=dict(
                ID=rid,
                RootID=rid,
                AuthorToken="hidden-reader",
                Content="<p>如何对照？</p> @someone a@example.org",
            ),
            Children=[
                dict(ID=rid + 1, RootID=rid, Content="补充背景", IsAuthor=True),
                dict(ID=rid + 2, ReplyID=rid + 1, RootID=rid, Content="还有疑问"),
            ],
        )
        report = self.collect(
            page(more="7"),
            page(post()),
            page(more=12),
            page(row, more=31),
            page(row),
            {"Body": "<script>unsafe</script><p>原文</p>"},
        )
        self.assertEqual(report["status"], "ok")
        self.assertEqual(
            [c.kwargs.get("Offset") for c in self.api.call_args_list],
            [0, 7, 0, 12, 31, None],
        )
        root, child, reply = report["posts"][0]["comments"]
        self.assertEqual(root["parent"], "")
        self.assertEqual(child["parent"], root["id"])
        self.assertEqual(reply["parent"], child["id"])
        self.assertTrue(child["self"])
        self.assertEqual(report["posts"][0]["excerpt"], "原文")
        for marker in (str(rid), "hidden-reader", "@someone", "example.org", "unsafe"):
            self.assertNotIn(marker, str(report))

    def test_invalid_cursor_stops(self):
        for cursor in (None, "bad", 0, 7):
            with self.subTest(cursor=cursor):
                bad_page = {
                    "Items": [],
                    "Paging": {"IsEnd": False, "NextOffset": cursor},
                }
                report = self.collect(page(post()), page(more=7), bad_page)
                self.assertEqual(report["status"], "partial")
                self.assertIn("分页", report["reason"])
                self.assertEqual(self.api.call_count, 3)

    def test_empty_does_not_mean_failed(self):
        empty = self.collect(page(post()), page())
        self.assertEqual(empty["status"], "ok")
        self.assertEqual(empty["posts"][0]["comments"], [])
        failed = self.collect(page(post()), comments.Stop("受限", 30001))
        self.assertEqual(failed["status"], "unavailable")
        self.assertEqual(failed["posts"], [])
        partial = self.collect(
            page(post(), post("pin", "pin/2")), page(), comments.Stop("受限", 30001)
        )
        self.assertEqual(partial["status"], "partial")
        self.assertEqual(len(partial["posts"]), 1)
        self.assertEqual(partial["checked"], 2)

    def test_private_snapshot(self):
        report = self.collect(page())
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["seen"], 0)
        with tempfile.TemporaryDirectory() as tmp:
            comments.save(report, Path(tmp))
            target = Path(tmp) / NOW.date().isoformat() / "comments.json"
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), report)
            if os.name == "posix":
                self.assertEqual(target.stat().st_mode & 0o077, 0)
