"""Check the boundary between a verified review and an offline HTML report."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

CLI = Path(__file__).resolve().parents[1] / "scripts" / "radar.py"


class BoardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.date = datetime.now(ZoneInfo("Asia/Shanghai"))
        self.save(
            "comments",
            dict(
                time=self.date.isoformat(),
                days=7,
                run="sample",
                status="ok",
                checked=1,
                posts=[
                    dict(
                        url="https://www.zhihu.com/answer/11",
                        title="周会纪要",
                        comments=[
                            dict(
                                id="temp1",
                                text="今年所有团队迟交的项目还剩几件？",
                                parent="",
                            )
                        ],
                    )
                ],
            ),
        )
        self.save(
            "review",
            dict(
                run="sample",
                only=True,
                ideas=[
                    dict(
                        refs=["temp1"],
                        idea="整年延期频率变化如何？",
                        reason="缺少全年统计。",
                    )
                ],
            ),
        )
        self.save("comment-picks", [])

    def save(self, key, data):
        for date in [self.date, self.date + timedelta(days=1)]:
            folder = self.root / str(date.date())
            folder.mkdir(exist_ok=True)
            (folder / (key + ".json")).write_text(json.dumps(data), encoding="utf-8")

    def cli(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, "-B", CLI, *args],
            env=dict(os.environ, RADAR_HOME=str(self.root)),
            capture_output=True,
        )
        self.assertEqual(
            result.returncode == 0, ok, result.stderr.decode(errors="replace")
        )

    def test_empty_stays_empty(self):
        daily = self.root / "今日选题.html"
        daily.write_text("existing", encoding="utf-8")
        self.save("picks", [{"id": "1"}])
        self.cli("render", "--no-open")
        self.assertEqual(daily.read_text(encoding="utf-8"), "existing")
        html = (self.root / "评论选题.html").read_text(encoding="utf-8")
        self.assertNotIn("今年所有团队", html)
        data = json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(data["cards"], [])
        self.assertEqual(data["discussion"]["comments"], 1)
        self.assertEqual(data["discussion"]["rejected"][0]["reason"], "缺少全年统计。")

    def test_stale_review_rejected(self):
        self.save("review", dict(run="old", only=True, ideas=[]))
        self.cli("render", "--no-open", ok=False)
        self.assertFalse((self.root / "评论选题.html").exists())

    def test_answered_exclusion_and_undo(self):
        self.cli("answered", "1", "2", "2")
        path = self.root / "answered.json"
        self.assertEqual(json.loads(path.read_text()), ["1", "2"])
        self.cli("answered", "2", "--undo")
        self.assertEqual(json.loads(path.read_text()), ["1"])
