"""Check delivery and optional measurement logic without live accounts."""

import datetime
import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        for p in (
            patch.dict(os.environ, RADAR_HOME=str(self.base)),
            patch.object(sys, "path", [str(SCRIPTS), *sys.path]),
            patch("builtins.print"),
        ):
            p.start()
            self.addCleanup(p.stop)
        now = datetime.datetime.now(ZoneInfo("Asia/Shanghai"))
        self.day = self.base / str(now.date())
        self.day.mkdir()
        pool = dict(
            time=now.isoformat(),
            mine=[],
            hot=0,
            questions={"123": dict(title="哪种方法更有效？", via=["搜索"])},
        )
        (self.day / "pool.json").write_text(json.dumps(pool))
        (self.day / "picks.json").write_text("[]")

    def cli(self, *args):
        with patch.object(sys, "argv", ["radar.py", *args]):
            runpy.run_path(str(SCRIPTS / "radar.py"), run_name="__main__")

    def test_open_once_or_skip(self):
        with patch("board_open.open_board") as op:
            self.cli("render")
            op.assert_called_once_with(self.base / "今日选题.html")
            self.cli("render", "--no-open")
            self.assertEqual(op.call_count, 1)

    def test_no_open_on_error(self):
        (self.day / "picks.json").unlink()
        with patch("board_open.open_board") as op, self.assertRaises(ValueError):
            self.addCleanup(op.assert_not_called)
            self.cli("render")

    def test_missing_total_is_not_zero(self):
        with (
            patch("comments.credential", return_value="stub"),
            patch("comments.API") as factory,
        ):
            api = factory.return_value
            api.remaining = {"question_discovery": 2}
            api.request.return_value = {"Items": [{}], "Paging": {"Limit": 1}}
            self.cli("observe", "123")
            log = self.base / "counts.json"
            self.assertFalse(log.exists())
            api.request.return_value = {"Paging": {"Totals": 0}}
            self.cli("observe", "123")
            self.assertEqual(list(json.loads(log.read_text())["123"].values()), [[0]])
