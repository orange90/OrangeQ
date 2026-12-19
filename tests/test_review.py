"""Offline checks using entirely fictional posts, comments and works."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from review import apply_review  # noqa: E402

sys.path.pop(0)


class Review(unittest.TestCase):
    def setUp(self):
        self.post = dict(
            title="例会怎么开？",
            url="https://www.zhihu.com/question/1/answer/2?tracking=test#private",
            excerpt="正文只供比对",
            comments=[
                dict(
                    id="p1c1",
                    text="如何核对交接时的负责人？",
                    parent="",
                    author="private",
                ),
                dict(id="p1c2", parent="p1c1", text="还是需要更细的操作记录"),
                dict(id="p1c3", text="能否比较不同产品的费用？", parent=""),
            ],
        )
        self.snapshot = dict(
            run="batch-1",
            time="2026-05-02T10:00:00+08:00",
            status="ok",
            seen=4,
            checked=1,
            days=7,
            posts=[self.post],
        )
        self.idea = dict(
            refs=["p1c1", "p1c2"],
            id="5",
            idea="交接表中哪些栏位需要复核？",
            fit="用修订前后的模板逐项演示责任人变更。",
            raw="额外字段不能透传",
        )
        self.rejected = dict(
            refs=["p1c3"],
            idea="购买成本如何比较？",
            reason="没有两种方案的历史报价。",
        )
        self.decisions = dict(
            run="batch-1", only=True, ideas=[self.idea, self.rejected]
        )
        self.card = dict(
            id="5",
            title="怎样避免交接遗漏？",
            evidence=[
                dict(
                    index=0, name="工作交接表", kind="文件", note="对比模板中负责人一列"
                )
            ],
        )
        self.data = dict(cards=[self.card])

    def apply(self):
        apply_review(self.data, self.snapshot, self.decisions)

    def test_reader_signal_only_contains_approved_fields(self):
        self.apply()
        result = self.data["discussion"]
        self.assertEqual(
            [result[k] for k in ("seen", "checked", "posts", "comments")], [4, 1, 1, 3]
        )
        self.assertEqual(len(result["rejected"]), 1)
        self.assertEqual(result["rejected"][0]["reason"], self.rejected["reason"])
        self.assertEqual(
            self.card["reader"],
            dict(
                title=self.post["title"],
                url="https://www.zhihu.com/question/1/answer/2",
                fit=self.idea["fit"],
                idea=self.idea["idea"],
                count=2,
            ),
        )
        board = json.dumps(self.data, ensure_ascii=False)
        for raw in (
            "batch-1",
            "p1c1",
            "private",
            "tracking",
            self.idea["raw"],
            self.post["excerpt"],
            self.post["comments"][0]["text"],
        ):
            self.assertNotIn(raw, board)

    def test_zero_matches_is_a_valid_result(self):
        self.data["cards"] = []
        self.decisions.update(
            ideas=[self.rejected], reason="只有费用方面的提问，缺少对照。"
        )
        self.apply()
        self.assertEqual(self.data["discussion"]["reason"], self.decisions["reason"])
        self.assertEqual(self.data["cards"], [])

    def test_empty_and_unavailable_are_distinct(self):
        self.data["cards"] = []
        self.decisions["ideas"] = []
        self.snapshot["posts"] = []
        self.apply()
        self.assertEqual(self.data["discussion"]["comments"], 0)
        empty = self.data["discussion"]["reason"]
        self.snapshot.update(status="unavailable", reason="未能读取评论")
        self.apply()
        self.assertNotEqual(self.data["discussion"]["reason"], empty)
        self.assertEqual(self.data["discussion"]["reason"], self.snapshot["reason"])

    def test_partial_result_preserves_coverage_and_leaves_other_cards_alone(self):
        self.snapshot.update(status="partial", reason="第二篇未读取", checked=2)
        self.decisions["only"] = False
        other = dict(id="6")
        self.data["cards"].append(other)
        self.card["evidence"] = [
            dict(note_index=0, kind="notes", name="改稿记录", note="标出漏填的一项")
        ]
        self.apply()
        self.assertEqual(self.data["discussion"]["posts"], 1)
        self.assertEqual(self.data["discussion"]["checked"], 2)
        self.assertNotIn("reader", other)

    def test_cannot_pad_results_or_assign_a_signal_twice(self):
        self.decisions["ideas"] = [self.rejected]
        with self.assertRaises(ValueError):
            self.apply()
        self.decisions["ideas"] = [self.idea, dict(self.idea, refs=["p1c3"])]
        with self.assertRaises(ValueError):
            self.apply()
        self.assertNotIn("reader", self.card)

    def test_legacy_data_and_no_manual_reader_field(self):
        prior = deepcopy(self.data)
        apply_review(self.data, None, None)
        self.assertEqual(self.data, prior)
        self.card["reader"] = {"idea": "填充"}
        with self.assertRaises(ValueError):
            apply_review(self.data, None, None)

    def test_requires_matching_snapshot_and_real_references(self):
        for overrides in (
            dict(run="older"),
            dict(status="unavailable"),
            dict(posts=[]),
        ):
            with self.subTest(snapshot=overrides), self.assertRaises(ValueError):
                apply_review(
                    self.data, dict(self.snapshot, **overrides), self.decisions
                )
        for refs in ([], ["missing"], ["p1c1", "p1c1"], ["p1c3"], ["p1c2"]):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                self.idea["refs"] = refs
                self.apply()

    def test_cannot_mix_posts_or_use_own_replies(self):
        second = dict(
            self.post,
            url="https://zhuanlan.zhihu.com/p/7",
            comments=[dict(id="p2c1", text="如何签字？")],
        )
        self.snapshot.update(posts=[self.post, second], checked=2)
        self.idea["refs"] = ["p1c1", "p2c1"]
        with self.assertRaises(ValueError):
            self.apply()
        self.idea["refs"] = ["p1c1"]
        for flag in ("self", "excluded"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                self.post["comments"][0][flag] = True
                self.apply()
            del self.post["comments"][0][flag]

    def test_rejects_original_question_and_missing_evidence(self):
        for overrides in (
            dict(title="例会怎么开！ - 知乎"),
            dict(id="1"),
            dict(evidence=[]),
            dict(evidence=[dict(index=-1, kind="文件", name="材料", note="对比用")]),
            dict(evidence=[dict(index=0, kind="文件", name="材料", note=" ")]),
        ):
            with self.subTest(card=overrides), self.assertRaises(ValueError):
                candidate = dict(self.card, **overrides)
                self.idea["id"] = candidate["id"]
                apply_review(dict(cards=[candidate]), self.snapshot, self.decisions)

    def test_rejects_raw_comments_and_identifying_details(self):
        for raw in (
            "@example",
            "原句为" + self.post["comments"][0]["text"],
            "内部编号p1c2",
            "本地 /demo/notes.md",
            "<img>",
        ):
            with self.subTest(text=raw), self.assertRaises(ValueError):
                self.idea["idea"] = raw
                self.apply()

    def test_only_public_work_urls(self):
        for url in (
            "https://www.zhihu.com.fake.example/answer/1",
            "https://www.zhihu.com/people/name",
            "https://other@www.zhihu.com/p/7",
            "file:///demo",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.post["url"] = url
                self.apply()
