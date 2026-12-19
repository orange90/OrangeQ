import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parents[1]


def board_data(page):
    return json.loads(page.split('id="data">', 1)[1].split("</script>", 1)[0])


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(
            HOME=tmp.name,
            USERPROFILE=tmp.name,
            RADAR_HOME=tmp.name,
            RADAR_WORKSPACE=tmp.name,
            CODEX_HOME=tmp.name,
            PYTHONUTF8="1",
            TZ="UTC",
        )
        for key in ("PATH", "SYSTEMROOT"):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def cli(self, script, *args):
        subprocess.run(
            [sys.executable, "-B", BASE / "scripts" / script, *args],
            cwd=self.root,
            env=self.env,
            stdout=subprocess.DEVNULL,
            check=True,
        )

    def demo(self):
        self.cli("demo.py")
        return board_data((self.root / "radar-demo.html").read_text(encoding="utf-8"))

    def test_demo(self):
        data = self.demo()
        self.assertTrue(data["demo"])
        self.assertEqual(data["hot"], 15)
        self.assertEqual(len(data["cards"]), 4)
        log = data["cards"][0]["log"]
        self.assertEqual(log[-1][1][0] - log[1][1][0], 12)

    def test_demo_has_materials_and_no_personal_links(self):
        data = self.demo()
        payload = json.dumps(data, ensure_ascii=False)
        self.assertNotIn(str(self.root), payload)
        self.assertNotRegex(payload, r"(?i)(?:https?|file)://|[\w.+-]+@[\w.-]+\.[a-z]+")
        hits = Counter()
        for card in data["cards"]:
            with self.subTest(card=card["id"]):
                self.assertGreaterEqual(len(card["evidence"]), 2)
                for material in card["evidence"]:
                    self.assertTrue(
                        material["name"].strip() and material["note"].strip()
                    )
                    self.assertFalse(material.get("url"))
                    hits[material["kind"]] += 1
                self.assertEqual(
                    [line[:1] for line in card["outline"].splitlines()], list("①②③")
                )
                self.assertGreaterEqual(len(card["log"]), 2)
                for _, metrics in card["log"]:
                    self.assertEqual(len(metrics), 3)
                    self.assertTrue(all(type(x) is int and x >= 0 for x in metrics))
        self.assertEqual(data["sources"], {k: f"命中 {v}" for k, v in hits.items()})

    def test_record_converts_offsets_and_preserves_local_dates(self):
        self.cli("radar.py", "record", "--at", "2024-02-29T23:55", "7=4")
        self.cli("radar.py", "record", "--at", "2024-02-29T16:05+00:00", "7=8,9,100")
        log = json.loads((self.root / "counts.json").read_text(encoding="utf-8"))
        self.assertEqual(
            log["7"],
            {"2024-02-29T23:55+08:00": [4], "2024-03-01T00:05+08:00": [8, 9, 100]},
        )

    def test_render_escapes_embedded_script_closing_tag(self):
        # An imported note can contain HTML. Preserve it as JSON text only.
        raw = '示例 </script><script>example()</script> & "摘录"'
        data = self.demo()
        card = data["cards"][0]
        card["evidence"] = [
            {"note_index": 0, "source": "notes", "match": raw, "note": raw}
        ]
        old = card["old"][0]
        files = {
            "pool": {
                "questions": {card["id"]: card},
                "mine": [
                    {
                        "Url": "https://www.zhihu.com/answer/" + old["id"],
                        "Title": old["title"],
                        "Summary": old["quote"],
                    }
                ],
                "hot": data["hot"],
                "time": data["time"],
            },
            "picks": [card],
            "local": [],
            "notes": {"status": {}, "items": [{"kind": "notes", "name": raw}]},
        }
        # A render started at midnight may read tomorrow's directory.
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        for date in (today, today + timedelta(days=1)):
            day = self.root / str(date)
            day.mkdir()
            for key, value in files.items():
                (day / (key + ".json")).write_text(json.dumps(value), encoding="utf-8")
        self.cli("radar.py", "render", "--no-open")
        html = (self.root / "今日选题.html").read_text(encoding="utf-8")
        self.assertNotIn("</script><script>example()", html)
        self.assertEqual(board_data(html)["cards"][0]["evidence"][0]["name"], raw)

    def test_local(self):
        folder = self.root / "notes"
        folder.mkdir()
        (folder / "ideas.md").write_text("sample topic", encoding="utf-8")
        (folder / ".hidden.md").write_text("sample topic", encoding="utf-8")
        self.cli("notes.py", "sample", "--dir", str(folder))
        notes = json.loads(
            next(self.root.glob("*/notes.json")).read_text(encoding="utf-8")
        )
        self.assertEqual([i["name"] for i in notes["items"]], ["ideas.md"])
