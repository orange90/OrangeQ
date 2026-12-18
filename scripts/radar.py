"""Local evidence, official public searches and a self-contained daily board."""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

os.umask(0o077)
home = Path.home()
root = Path(os.environ.get("RADAR_WORKSPACE", home / "Documents/Codex")).expanduser()
base = Path(os.environ.get("RADAR_HOME", root / "知乎选题雷达")).expanduser().resolve()
tz = ZoneInfo("Asia/Shanghai")
now = dt.datetime.now(tz)
day = base / str(now.date())
day.mkdir(parents=True, exist_ok=True)


def write(f, s):
    tmp = f.with_suffix(f.suffix + ".tmp")
    tmp.write_text(s)
    tmp.replace(f)


def dump(f, obj):
    write(f, json.dumps(obj, ensure_ascii=False, indent=1))


def read(f, fallback=None):
    return json.loads(f.read_text()) if f.exists() else fallback


def clean(s):
    s = re.sub(
        r"https?://\S+|[\w.+-]+@[\w.-]+|(?:/Users|/private)/\S+|[A-Za-z0-9_-]{30,}",
        "…",
        s,
    )
    return " ".join(s.split())[:200]


def safe(s):
    return not re.search(
        r"(?i)secret|密码|密钥|token\s*[:=]|bearer|cookie|api.key|验证码|身份证|1[3-9]\d{9}|<environment_context>|<app-context>|<INSTRUCTIONS>|^# AGENTS",
        s,
    )


def scan(a):
    folders = [Path(p).expanduser().resolve() for p in a.project]
    days = [now.date() - dt.timedelta(days=i) for i in range(a.days)]
    if not folders:
        folders = [
            f.resolve()
            for d in days
            for f in (root / str(d)).glob("*")
            if (f / "outputs").is_dir()
            and not f.is_symlink()
            and not f.name.startswith(".")
        ][:12]
    evidence = []
    for folder in folders:
        dest = folder / "outputs" if (folder / "outputs").is_dir() else folder
        if not dest.is_dir() or dest.is_symlink() or folder in (home, Path("/")):
            continue
        for p in sorted(dest.iterdir())[:100]:
            if (
                p.is_symlink()
                or not p.is_file()
                or not p.resolve().is_relative_to(folder)
                or p.name.startswith(("~", "."))
                or not safe(p.name)
                or p.suffix.lower()
                not in [
                    ".md",
                    ".txt",
                    ".pdf",
                    ".mp4",
                    ".html",
                    ".pptx",
                    ".sql",
                    ".csv",
                    ".docx",
                    ".png",
                ]
            ):
                continue
            info = ""
            if p.suffix.lower() in (".md", ".txt", ".sql"):
                with p.open(errors="ignore") as f:
                    s = f.read(1400)
                if not safe(s):
                    continue
                info = clean(s)
            evidence.append(dict(kind="文件", name=p.name, path=str(p), note=info))
    for d in days:
        for p in (
            Path(os.getenv("CODEX_HOME", home / ".codex")).expanduser()
            / "sessions"
            / d.strftime("%Y/%m/%d")
        ).glob("*.jsonl"):
            with p.open(errors="ignore") as f:
                try:
                    meta = json.loads(f.readline())["payload"]
                except (ValueError, KeyError):
                    continue
                if not isinstance(meta, dict) or not meta.get("cwd"):
                    continue
                if (
                    Path(meta.get("cwd", "")).resolve() not in folders
                    or meta.get("source", {}).__class__ is dict
                    and "subagent" in meta["source"]
                ):
                    continue
                lines = []
                for line in f:
                    if len(line) > 150000 or '"user"' not in line:
                        continue
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    msg = ev.get("payload", {})
                    if (
                        not isinstance(msg, dict)
                        or ev.get("type") != "response_item"
                        or msg.get("role") != "user"
                    ):
                        continue
                    t = (
                        " ".join(
                            z["text"]
                            for z in msg.get("content", [])
                            if isinstance(z, dict) and z.get("type") == "input_text"
                        )
                        .strip()
                        .split("## My request for Codex:")[-1]
                        .strip()
                    )
                    if t and safe(t) and not t.startswith(("<", "# ")):
                        lines.append((clean(t), ev.get("timestamp")))
                for t, stamp in lines[:1] + lines[1:][-5:]:
                    evidence.append(
                        dict(
                            kind="对话",
                            name=str(d) + " · " + Path(meta["cwd"]).name,
                            note=t,
                            time=stamp,
                        )
                    )
    dump(day / "local.json", evidence)
    print(day, len(evidence), "items")
    for i, v in enumerate(evidence):
        print(i, v["name"][:42], "")


def norm(s):
    return re.sub(r"[^a-z0-9一-鿿]", "", unicodedata.normalize("NFKC", s).lower())


def fetch(a):
    cli = os.environ.get(
        "ZHIHU_CLI",
        str(home / "Library/Application Support/zhihu-cli/current/zhihu-cli"),
    )

    def call(*args):
        r = subprocess.run([cli, *args], capture_output=True, timeout=55)
        if r.returncode:
            raise RuntimeError("知乎 CLI 调用失败，请检查 status 和额度")
        data = json.loads(r.stdout)
        if data.get("Code") != 0:
            raise ValueError("接口未成功")
        return data["Data"]["Items"]

    mine = call(
        "me",
        "contents",
        "--type",
        "answer",
        "--sort",
        "ts",
        "--order",
        "desc",
        "--offset",
        "0",
        "--limit",
        "50",
    )
    mine = [
        {k: x.get(k) for k in ["Title", "Url", "Summary", "CreatedAt", "LikeCount"]}
        for x in mine
    ]
    for x in mine:
        x["Url"] = x["Url"].split("?")[0]
    titles = {norm(x["Title"]) for x in mine}
    qs = {}

    def add(x, source):
        u = urlsplit(x["Url"])
        m = re.match(r"/question/(\d+)(?:/|$)", u.path)
        if u.hostname not in ["zhihu.com", "www.zhihu.com"] or not m:
            return
        id = m[1]
        t = x["Title"].removesuffix(" - 知乎")
        if norm(t) in titles:
            return
        q = qs.setdefault(id, dict(title=t, via=[], samples=[]))
        if source not in q["via"]:
            q["via"].append(source)
        if "/answer/" in u.path:
            link = "https://www.zhihu.com" + u.path
            if all(k["url"] != link for k in q["samples"]):
                q["samples"].append(
                    dict(
                        url=link,
                        text=x.get("ContentText", "")[:155],
                        created=x.get("CreateTime"),
                    )
                )

    hot = call("hot")
    for i, x in enumerate(hot):
        add(x, "热榜 " + str(i + 1))
    for query in a.query:
        if (
            not query.strip()
            or clean(query) != query
            or not safe(query)
            or len(query) > 80
            or re.search(r"[/@\n]", query)
        ):
            raise ValueError("请只使用公开话题词")
        for x in call("search", "zhihu", "--query", query, "--count", "10"):
            add(x, "搜索 · " + query)
    dump(
        day / "pool.json",
        dict(
            time=now.isoformat(timespec="minutes"),
            mine=mine,
            questions=qs,
            hot=len(hot),
            queries=a.query,
        ),
    )
    print(len(mine), "answers", len(qs), "candidates")
    for k, v in qs.items():
        print(k, v["title"][:55])


def record(a):
    log = read(base / "counts.json", {})
    for pair in a.pairs:
        q, values = pair.split("=")
        n, *extra = values.split(",")
        assert q.isdigit() and n.isdigit()
        stamp = dt.datetime.fromisoformat(a.at) if a.at else now
        stamp = stamp.astimezone(tz) if stamp.tzinfo else stamp.replace(tzinfo=tz)
        assert stamp <= now
        log.setdefault(q, {})[stamp.isoformat(timespec="minutes")] = [int(n)] + [
            int(i) for i in extra
        ]
    dump(base / "counts.json", log)


def render(a):
    pool = read(day / "pool.json")
    local = read(day / "local.json")
    log = read(base / "counts.json", {})
    notes = read(day / "notes.json", {"items": [], "status": {}})
    cards = read(day / "picks.json")
    assert cards and len({c["id"] for c in cards}) == len(cards)
    for c in cards:
        k = c["id"]
        q = pool["questions"][k]
        c.update(
            title=q["title"],
            via=q["via"],
            samples=q["samples"][:3],
            log=sorted(log.get(k, {}).items()),
        )
        assert (
            150 <= len(c["outline"]) <= 260
            and c["old"]
            and c["evidence"]
            and c["angle"]
            and c["gap"]
            and c["group"]
        )
        for x in c["old"]:
            v = next(v for v in pool["mine"] if v["Url"].endswith("/" + x["id"]))
            assert x["quote"] and x["quote"] in v["Summary"] and x["point"]
            x.update(url=v["Url"], title=v["Title"])
        for x in c["evidence"]:
            if "note_index" in x:
                v = notes["items"][x["note_index"]]
                if x.get("match") != v["name"] or x.get("source") != v["kind"]:
                    raise ValueError("请重新核对笔记引用 " + str(x["note_index"]))
                x.update(kind=v["kind"], name=v["name"], url=v.get("url", ""))
                continue
            v = local[x["index"]]
            x.update(kind=v["kind"], name=v["name"])
            if v["kind"] == "文件":
                x["url"] = Path(v["path"]).as_uri()
            else:
                x.update(time=v["time"])
    data = dict(
        sources=notes["status"],
        cards=cards,
        time=pool["time"],
        answers=len(pool["mine"]),
        pool=len(pool["questions"]),
        hot=pool["hot"],
        files=sum(x["kind"] == "文件" for x in local),
        chats=sum(x["kind"] == "对话" for x in local),
    )
    html = (
        (Path(__file__).resolve().parents[1] / "assets/board.html")
        .read_text()
        .replace(
            "DATA_HERE", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
        )
    )
    for p in [day / "今日选题.html", base / "今日选题.html"]:
        write(p, html)
    print(base / "今日选题.html")


parser = argparse.ArgumentParser()
subs = parser.add_subparsers(dest="action", required=True)
p = subs.add_parser("scan")
p.add_argument("--project", action="append", default=[])
p.add_argument("--days", type=int, default=5)
p = subs.add_parser("fetch")
p.add_argument("query", nargs="*")
p = subs.add_parser("record")
p.add_argument("pairs", nargs="+")
p.add_argument("--at")
subs.add_parser("render")
a = parser.parse_args()
globals()[a.action](a)
