"""Create an offline example without opening a workspace or calling an API."""

import argparse
import json
from collections import Counter
from pathlib import Path


def build():
    rows = [
        (
            "工作方法",
            "先写这题",
            "从一条被改了三次的待办说起",
            "为什么 AI 会议纪要看上去很完整，散会后还是没人动手？",
            "你有一套改过三版的纪要模板，能让读者看到同一段讨论怎样写才有人接手。",
            "样本在比转写准确率。可以把两份纪要并排放，请读者判断明天该找谁、要交什么。",
            "你曾把会议质量和会后的行动联系起来。",
            "散会之前，先说清楚下次见面时桌上多什么。",
            "周会模板的第三次修改",
            [
                (
                    "feishu",
                    "周会纪要 · 三版对照",
                    "并排展示“下周跟进”在三版纪要里的写法，标出每次补上的信息。",
                ),
                (
                    "codex",
                    "行动项核对记录",
                    "把自动提取的负责人和截止日期逐项对回发言，标出原话没提到的条件。",
                ),
            ],
            """① 把一条“下周跟进”发给三位同事，让大家各自写下谁来做、什么时候交。三个人会给出几种答案？
② 同一段讨论，左边放自动生成的摘要，右边放改过的行动项。圈出负责人、交付物和截止时间。会议里没说清楚的条件留白，看看还有哪一句必须回去追问。
③ 下次开会时先翻出上次的纪要，数数有多少条可以直接打勾。最后聊聊哪次误解让你开始改模板，以及你后来删掉了哪个看似很重要的字段。""",
            [[12, 39, 2314], [21, 68, 4780], [28, 89, 7042], [33, 107, 9328]],
        ),
        (
            "知识管理",
            "从旧文延伸",
            "我给每张读书卡加了一句反问",
            "做了上千条读书笔记，写文章时为什么一条也想不起来？",
            "读书卡和最近的写作提纲可以交叉比较，找到记下来却从未引用的段落。",
            "挑三张卡片做演示，公开你会删掉的那一张。",
            "你曾记录过检索笔记时遇到的困难。",
            "书名记得住，找不到的是当初为什么划线。",
            "读书卡的检索实验",
            [
                (
                    "obsidian",
                    "读书卡 · 选择越多越好吗",
                    "把同一段摘抄的页码版、案例版和反问版排成三栏，遮住书名再试搜。",
                ),
                (
                    "obsidian",
                    "写作提纲 · 如何减少决策疲劳",
                    "沿着提纲里的引用回到卡片，看看真正用上的是原句还是旁边的批注。",
                ),
            ],
            """① 试着不输入书名，只搜今天准备回答的那个问题。先把能找回的三条笔记并排摆出来，问问读者哪一条最容易拿来写开头。
② 把同一段摘抄改写三次。第一版留书名和页码，第二版补一段自己的例子，第三版加一句“什么情况下它可能不成立”。用同一组词再找一遍，看看结果会有什么变化。
③ 最后选一张卡片写一小段，保留没用上的两张，讲清楚取舍。给读者留一个回去就能做的小实验。""",
            [[15, 101, 8230], [16, 112, 9107], [18, 129, 10803], [19, 135, 11406]],
        ),
        (
            "工作方法",
            "动手试试",
            "让新人只看交接文档做一次发布",
            "怎样判断一份交接文档有没有用？",
            "记录里的返工问题能变成具体的交接检查表。",
            "展示新人第一次停下来的地方，逐项解释缺失的前提。",
            "你重视把隐含步骤写清楚。",
            "到了最容易出错的地方，最好有一张结果图。",
            "交接演练笔记",
            [
                (
                    "workbuddy",
                    "预发布演练 · 新人操作时间线",
                    "圈出第一次停顿和当时的提问，定位交接手册里对应的那一步。",
                ),
                (
                    "feishu",
                    "版本发布手册 · 修订对照",
                    "把改动前后的验收步骤并排放，请另一位同事指出成功提示在哪里。",
                ),
            ],
            """① 让没做过这个项目的人拿到文档，在演练环境走一遍最简单的流程。原作者只观察，不做提示，记下对方第一次犹豫的地方。
② 把每一次追问和原来的句子放在一起。是权限没开通，还是找不到入口？走到最后一步，他怎么知道结果对了？挑两个地方，补上预期画面和出错后的处理办法。
③ 请第二位同事再走一次，看看同一个问题还会不会出现。最后写下你发现的那条大家一直以为理所当然的前提。""",
            [[6, 17, 1027], [8, 26, 1654], [9, 31, 2156], [12, 45, 3012]],
        ),
        (
            "知识管理",
            "留作对照",
            "用一周的搜索记录给标签做减法",
            "笔记到底应该先分类还是先搜索？",
            "检索清单提供了可复算的比较材料。",
            "从一条找不到的笔记开始，比较两种习惯的时间成本。",
            "你更关心检索结果能否复用。",
            "分类好看的那天，我还是没找到要用的图。",
            "资料归档小实验",
            [
                (
                    "codex",
                    "一周检索记录 · 十份材料",
                    "比较用文件名、项目名和用途描述找到同一份材料花了多少次搜索。",
                ),
                (
                    "workbuddy",
                    "归档试验 · 标签使用清单",
                    "把本周点过的标签和搜过的词列在一起，找出你想保留的两条规则。",
                ),
            ],
            """① 从最近一次找不到文件说起。回忆你最先想到的是文件名、项目名称，还是当时的一句讨论。把这三个词分别拿去搜索，记录哪次能直接打开原文。
② 挑一周里用过的十份材料，一半保留原目录，一半只加一句用途说明。过几天再找一遍，看看哪些词最有用，哪些标签从来没点过。
③ 说说实验中最意外的一次失败，给出你准备保留的两条整理规则。提醒读者，团队共用资料和个人草稿的需求可能不同。""",
            [[29, 124, 13836], [31, 142, 15214], [31, 149, 15698], [32, 152, 15904]],
        ),
    ]
    cards = []
    for i, (
        group,
        label,
        angle,
        title,
        why,
        gap,
        point,
        quote,
        name,
        materials,
        outline,
        counts,
    ) in enumerate(rows, 1):
        cards.append(
            dict(
                id=str(i),
                group=group,
                label=label,
                angle=angle,
                title=title,
                why=why,
                gap=gap,
                via=["示例问题"],
                samples=[],
                outline=outline,
                old=[dict(id=str(i), url="", point=point, quote=quote, title=name)],
                evidence=[
                    dict(kind=source, name=material_name, note=note, url="")
                    for source, material_name, note in materials
                ],
                log=[
                    [t + "+08:00", v]
                    for t, v in zip(
                        [
                            "2026-05-05T16:00",
                            "2026-05-07T16:00",
                            "2026-05-08T10:00",
                            "2026-05-08T16:00",
                        ],
                        counts,
                    )
                ],
            )
        )
    cards[1]["reader"] = dict(
        idea="写作时总想不起读过哪本书，读书卡上该多记什么？",
        fit="挑三张旧卡，把当时记下的追问与后来写的提纲放在一起，检查哪一张真的派上了用场。",
        title="我整理读书笔记的第一年",
        count=2,
    )
    materials = []
    for card in cards:
        for item in card["evidence"] + card["old"]:
            item["materialId"] = f"m{len(materials)}"
            materials.append(
                dict(
                    id=item["materialId"],
                    kind=item.get("kind", "知乎旧回答"),
                    name=item.get("name") or item["title"],
                )
            )
    for kind, name in [
        ("Obsidian", "咖啡烘焙记录"),
        ("文件", "短途旅行清单"),
        ("flomo", "家庭摄影心得"),
        ("飞书", "办公室搬迁计划"),
    ]:
        materials.append(dict(id=f"m{len(materials)}", kind=kind, name=name))
    candidates = [dict(id=c["id"], title=c["title"], via=c["via"]) for c in cards]
    for i, title in enumerate(
        [
            "如何开始学习园艺？",
            "怎么拍出好看的日落？",
            "如何改善居家照明？",
            "如何学习游泳？",
            "如何挑选通勤背包？",
            "搬家前有哪些准备工作？",
            "自制面包需要哪些工具？",
            "城市骑行需要注意什么？",
            "如何学习一门外语？",
            "怎么让孩子爱上画画？",
            "如何开始第一次露营？",
            "手冲咖啡有哪些技巧？",
            "如何欣赏古典音乐？",
            "怎样整理手机相册？",
            "雨天适合去哪里玩？",
            "如何设计一张明信片？",
            "怎样布置小书房？",
        ],
        5,
    ):
        candidates.append(dict(id=str(i), title=title, via=["示例问题"]))
    hits = Counter(x["kind"] for card in cards for x in card["evidence"])
    data = dict(
        demo=True,
        discussion=dict(
            status="ok",
            posts=5,
            checked=5,
            seen=5,
            comments=22,
            days=7,
            time="2026-05-08T16:00+08:00",
            reason="",
            rejected=[
                dict(
                    idea="换了纪要模板之后，全年项目延期率减少了多少？",
                    reason="只有三次会议记录，没有全年项目排期和实际交付日期。",
                    title="周会模板的第三次修改",
                )
            ],
        ),
        cards=cards,
        time="2026-05-08T16:00+08:00",
        answers=12,
        pool=len(candidates),
        candidates=candidates,
        materialPool=materials,
        hot=15,
        files=8,
        chats=16,
        sources={source: f"命中 {count}" for source, count in hits.items()},
    )
    template = (Path(__file__).resolve().parents[1] / "assets/board.html").read_text()
    return template.replace(
        "DATA_HERE", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("radar-demo.html"))
    path = parser.parse_args().output
    with path.open("x", encoding="utf-8") as out:
        out.write(build())
    print(path.resolve())
