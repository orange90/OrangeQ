import json
import unittest
import subprocess
import sys
import tempfile
import os
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


class Offline(unittest.TestCase):
    def test_demo(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(
                [sys.executable, BASE / "scripts/demo.py"], cwd=d, check=True
            )
            page = (Path(d) / "radar-demo.html").read_text()
            data = json.loads(page.split('id="data">', 1)[1].split("</script>", 1)[0])
            self.assertTrue(data["demo"])
            self.assertEqual(data["hot"], 15)
            self.assertNotIn("file:///", json.dumps(data))
            self.assertEqual(len(data["cards"]), 4)
            self.assertEqual(
                data["cards"][0]["log"][-1][1][0] - data["cards"][0]["log"][1][1][0], 12
            )

    def test_local(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "ideas.md").write_text("sample topic")
            (root / ".hidden.md").write_text("sample topic")
            subprocess.run(
                [sys.executable, BASE / "scripts/notes.py", "sample", "--dir", d],
                env=dict(os.environ, RADAR_HOME=d),
                check=True,
            )
            notes = json.loads(next(root.glob("*/notes.json")).read_text())
            self.assertEqual([i["name"] for i in notes["items"]], ["ideas.md"])
