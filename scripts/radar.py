"""Local evidence, official public searches and a self-contained daily board."""

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit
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


def question_id(url, allow_answer=False):
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.netloc not in {"zhihu.com", "www.zhihu.com"}:
        return None
    tail = r"(?:/answer/[0-9]+)?" if allow_answer else ""
    match = re.fullmatch(r"/question/([1-9][0-9]*)" + tail + r"/?", parsed.path)
    return match[1] if match else None


def exclusions(mine):
    titles = {norm(x["Title"].removesuffix(" - 知乎")) for x in mine}
    ids = set(read(base / "answered.json", []))
    ids.update(filter(None, (question_id(x["Url"], True) for x in mine)))
    return titles, ids


def recommend(a):
    """Append actual Zhihu recommendation results without touching search times."""
    path = day / "pool.json"
    pool = read(path)
    if not pool:
        raise SystemExit("没有当日问题池，请先执行 fetch")
    if a.input:
        payload = json.loads(a.input.read_text())
        stamp = dt.datetime.fromtimestamp(a.input.stat().st_mtime, tz)
        if stamp.date() != now.date():
            raise SystemExit("仅导入当日问题推荐快照，请检查文件时间")
    else:
        import http.client
        from comments import API, Stop, credential

        try:
            api = API(credential(a.use_cli_keychain), groups=("question_discovery",))
            if api.remaining.get("question_discovery", 0) < 1:
                raise Stop("问题发现额度不足，未读取推荐")
            payload = api.request("user/question_recommendations", Count=10)
            stamp = dt.datetime.now(tz)
        except Stop as exc:
            raise SystemExit(str(exc)) from None
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            subprocess.SubprocessError,
            http.client.HTTPException,
        ):
            raise SystemExit("知乎推荐读取失败，保留原问题池") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("Items"), list):
        raise SystemExit("推荐快照应为含 Items 的接口 Data 对象")
    titles, answered = exclusions(pool["mine"])
    qs = {
        k: v
        for k, v in pool["questions"].items()
        if k not in answered and norm(v["title"]) not in titles
    }
    seen = set()
    for item in payload["Items"]:
        if not isinstance(item, dict) or not isinstance(item.get("Url"), str):
            raise SystemExit("推荐问题字段异常，保留原问题池")
        qid = question_id(item["Url"])
        title = item.get("Title")
        if not qid or not isinstance(title, str) or not title.strip():
            raise SystemExit("推荐问题链接或标题异常，保留原问题池")
        title = title.strip().removesuffix(" - 知乎")
        if qid in answered or norm(title) in titles or qid in seen:
            continue
        seen.add(qid)
        q = qs.setdefault(qid, dict(title=title, via=[], samples=[]))
        if "知乎推荐" not in q["via"]:
            q["via"].append("知乎推荐")
        print(qid, q["title"][:55])
    pool.update(
        questions=qs,
        recommendedAt=stamp.isoformat(timespec="minutes"),
        recommendationCount=len(seen),
    )
    dump(path, pool)
    print(
        "接口返回",
        len(payload["Items"]),
        "道，去重排除后",
        len(seen),
        "道，问题池",
        len(qs),
        "道",
    )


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

    existing = read(day / "pool.json", {}) if a.extend else {}
    if a.extend and not existing:
        raise ValueError("没有当日问题池，请先执行 fetch")
    mine = (
        existing["mine"]
        if existing
        else call(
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
    )
    mine = [
        {k: x.get(k) for k in ["Title", "Url", "Summary", "CreatedAt", "LikeCount"]}
        for x in mine
    ]
    for x in mine:
        x["Url"] = x["Url"].split("?")[0]
    titles, answered = exclusions(mine)
    qs = {k: v for k, v in existing.get("questions", {}).items() if k not in answered}

    def add(x, source):
        u = urlsplit(x["Url"])
        m = re.match(r"/question/(\d+)(?:/|$)", u.path)
        if u.hostname not in ["zhihu.com", "www.zhihu.com"] or not m:
            return
        id = m[1]
        t = x["Title"].removesuffix(" - 知乎")
        if id in answered or norm(t) in titles:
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

    misses = []
    try:
        hot = [] if existing or a.skip_hot else call("hot")
    except (RuntimeError, KeyError, ValueError, OSError, subprocess.TimeoutExpired):
        if not a.resilient:
            raise
        hot = []
        misses.append("hot")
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
        try:
            results = call("search", "zhihu", "--query", query, "--count", "10")
        except (RuntimeError, KeyError, ValueError, OSError, subprocess.TimeoutExpired):
            if not a.resilient:
                raise
            misses.append(query)
            continue
        for x in results:
            add(x, "搜索 · " + query)
    existing.update(
        time=existing.get("time", now.isoformat(timespec="minutes")),
        searched=now.isoformat(timespec="minutes"),
        mine=mine,
        questions=qs,
        hot=existing.get("hot", len(hot)),
        queries=list(
            dict.fromkeys(
                existing.get("queries", []) + [t for t in a.query if t not in misses]
            )
        ),
        misses=misses,
    )
    dump(day / "pool.json", existing)
    print(len(mine), "answers", len(qs), "candidates")
    for k, v in qs.items():
        print(k, v["title"][:55])


def observe(a):
    """Totals is optional. Never turn the page size or a missing field into a count."""
    import http.client
    import time
    from comments import API, Stop, credential

    pool = read(day / "pool.json")["questions"]
    ids = list(dict.fromkeys(a.ids))
    if len(ids) > 10 or any(not q.isdigit() or q not in pool for q in ids):
        raise SystemExit("只检查当日问题池中的 1–10 个问题")
    log = read(base / "counts.json", {})
    measured = checked = 0
    try:
        api = API(credential(a.use_cli_keychain), groups=("question_discovery",))
        for i, q in enumerate(ids):
            if i >= api.remaining.get("question_discovery", 0):
                break
            if i:
                time.sleep(2.5)
            payload = api.request(
                "content/question_answers",
                QuestionUrl="https://www.zhihu.com/question/" + q,
                Limit=1,
            )
            checked += 1
            total = (payload.get("Paging") or {}).get("Totals")
            if type(total) is int and total >= 0:
                stamp = dt.datetime.now(tz).isoformat(timespec="minutes")
                log.setdefault(q, {}).setdefault(stamp, [total])
                measured += 1
                print(q, total)
            else:
                print(q, "缺少回答总数")
    except (
        http.client.HTTPException,
        OSError,
        Stop,
        KeyError,
        TypeError,
        ValueError,
        subprocess.SubprocessError,
        AttributeError,
    ):
        print("未能继续读取接口总数")
    if measured:
        dump(base / "counts.json", log)
    print(f"核对 {checked} 道，取得 {measured} 道回答总数，共 {len(ids)} 道候选")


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


def answered(a):
    """Only for question IDs the author has confirmed or the page marks as answered."""
    path = base / "answered.json"
    known = set(read(path, []))
    if not all(re.fullmatch("[0-9]+", v) for v in a.ids):
        raise ValueError("仅限已答问题的纯数字 ID")
    if a.undo:
        known.difference_update(a.ids)
    else:
        known.update(a.ids)
    dump(path, sorted(known))
    print("已排除", len(known), "道本人已答题")


def _note_url(raw, kind):
    """Keep local file links and HTTPS document links without credentials."""
    try:
        u = urlsplit(raw or "")
        if (
            kind == "flomo"
            and u.scheme == "https"
            and u.netloc == "v.flomoapp.com"
            and u.path == "/mine/"
            and re.fullmatch(r"memo_id=[A-Za-z0-9_-]{5,50}", u.query)
        ):
            return u._replace(fragment="").geturl()
        if u.scheme == "https" and u.hostname and u.username is None:
            return u._replace(query="", fragment="").geturl()
        if (
            u.scheme == "file"
            and u.netloc in ("", "localhost")
            and (kind in ("obsidian", "codex", "workbuddy") or kind.startswith("目录 "))
        ):
            return Path(os.path.normpath(unquote(u.path))).as_uri()
    except ValueError:
        pass
    return ""


def _answer_id(raw):
    try:
        u = urlsplit(raw or "")
    except ValueError:
        return None
    if u.scheme != "https" or u.netloc not in ("www.zhihu.com", "zhihu.com"):
        return None
    match = re.fullmatch(r"/(?:question/[0-9]+/)?answer/([1-9][0-9]*)/?", u.path)
    return match[1] if match else None


def material_pool(local, notes, mine):
    """Build the animation from the input snapshots, independently of picks.

    Node IDs never contain paths or text. Aliases let any of the original
    evidence indices resolve to the same node after cross-source deduplication.
    """
    rows, canonical, aliases = [], {}, {}

    def add(key, identity, kind, name, url="", **extra):
        if key in aliases:
            return
        aliases[key] = canonical.setdefault(identity, key)
        if aliases[key] != key:
            return
        title = clean(name) if safe(name) else ""
        row = dict(id=key, kind=kind, name=title or f"{kind}（标题已隐藏）", **extra)
        if url and title:
            row["url"] = url
        rows.append(row)

    for i, v in enumerate(local):
        key = f"l{i}"
        if v["kind"] == "文件":
            url = Path(os.path.normpath(v["path"])).as_uri()
            add(key, url, "文件", Path(v["name"]).name, url)
        else:
            stamp = v.get("time")
            identity = ("chat", v["name"], stamp) if stamp else key
            text = v.get("note", "")
            # Never include the message body, project path or session metadata.
            excerpt = clean(text).lstrip("[… ")[:42] if safe(text) else ""
            add(
                key,
                identity,
                "对话",
                "Codex 对话",
                time=stamp,
                excerpt=excerpt or "对话短摘已隐藏",
            )
    for i, v in enumerate(notes):
        key, kind = f"n{i}", v["kind"]
        url = _note_url(v.get("url"), kind)
        # flomo searches may return distinct notes with a shared app URL and
        # identical headings. Only merge them when the memo ID is available.
        if kind == "flomo":
            memo = v.get("memo_id") or v.get("memoId")
            identity = ("memo", str(memo)) if memo else key
        else:
            identity = url or key
        add(key, identity, kind, v["name"], url)
    for v in mine:
        aid = _answer_id(v.get("Url"))
        if aid:
            key = "a" + aid
            add(
                key,
                key,
                "知乎旧回答",
                v["Title"],
                f"https://www.zhihu.com/answer/{aid}",
            )
    return rows, aliases


def render(a):
    from review import apply_review

    review = read(day / "review.json") if not a.without_comments else None
    snapshot = read(day / "comments.json") if review is not None else None
    if review is not None and (not isinstance(review, dict) or not snapshot):
        raise ValueError("评论复核记录缺少对应快照")
    only = review is not None and review.get("only") is True
    pool = read(day / "pool.json")
    if not pool and snapshot:
        pool = dict(mine=[], questions={}, time=snapshot["time"], hot=0)
    if not pool:
        raise ValueError("请先生成当日问题池")
    local = read(day / "local.json", [])
    log = read(base / "counts.json", {})
    notes = read(day / "notes.json", {"items": [], "status": {}})
    cards = read(
        day / ("comment-picks.json" if only else "picks.json"),
        [] if review and only else None,
    )
    if not isinstance(cards, list):
        raise ValueError("缺少本轮选题复核，确认无匹配时请明确写入 []")
    _, excluded = exclusions(pool["mine"])
    materials, aliases = (
        material_pool(local, notes["items"], pool["mine"])
        if cards or not only
        else ([], {})
    )
    for c in cards:
        if [
            line.strip()[:1] for line in c["outline"].splitlines() if line.strip()
        ] != list("①②③"):
            raise ValueError("每道题只写三步提纲")
        k = c["id"]
        if k in excluded:
            raise ValueError("已答过该题，请从新选题中移除")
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
            v = next(
                v
                for v in pool["mine"]
                if _answer_id(v["Url"]) == x["id"] and x["quote"] in v["Summary"]
            )
            assert x["quote"] and x["point"]
            x.update(
                url=f"https://www.zhihu.com/answer/{x['id']}",
                title=v["Title"],
                materialId=aliases["a" + x["id"]],
            )
        for x in c["evidence"]:
            if "note_index" in x:
                if type(x["note_index"]) is not int or x["note_index"] < 0:
                    raise ValueError("笔记序号无效")
                if "excerpt" in x:
                    raise ValueError("excerpt 仅支持可核验的本机记录")
                v = notes["items"][x["note_index"]]
                if x.get("match") != v["name"] or x.get("source") != v["kind"]:
                    raise ValueError("请重新核对笔记引用 " + str(x["note_index"]))
                x.update(
                    kind=v["kind"],
                    name=v["name"],
                    url=_note_url(v.get("url"), v["kind"]),
                    materialId=aliases[f"n{x['note_index']}"],
                )
                continue
            if type(x["index"]) is not int or x["index"] < 0:
                raise ValueError("材料序号无效")
            v = local[x["index"]]
            if x.get("match", v["name"]) != v["name"]:
                raise ValueError("请重新核对材料引用")
            if v["kind"] == "文件" and not Path(v["path"]).is_file():
                raise ValueError("引用的本机文件已不存在")
            if "excerpt" in x:
                quote = x["excerpt"]
                if not (
                    isinstance(quote, str)
                    and 2 <= len(quote) <= 48
                    and safe(quote)
                    and clean(quote) == quote
                    and quote in v.get("note", "")
                ):
                    raise ValueError("请提供本地原文中连续的 2 至 48 字安全短摘")
            x.update(
                kind=v["kind"], name=v["name"], materialId=aliases[f"l{x['index']}"]
            )
            if v["kind"] == "文件":
                x["url"] = Path(v["path"]).as_uri()
            else:
                x.update(time=v["time"])
    candidates = [
        dict(id=k, title=q["title"], via=q["via"])
        for k, q in pool["questions"].items()
        if k not in excluded and re.fullmatch(r"[1-9][0-9]*", k)
    ]
    data = dict(
        sources=notes["status"],
        collection=read(day / "collection.json", {}),
        cards=cards,
        materialPool=materials,
        time=pool["time"],
        answers=len(pool["mine"]),
        pool=len(candidates),
        candidates=candidates,
        recommendedAt=pool.get("recommendedAt"),
        hot=pool["hot"],
        files=sum(x["kind"] == "文件" for x in local),
        chats=sum(x["kind"] == "对话" for x in local),
    )
    apply_review(data, snapshot, review)
    if "discussion" in data:
        for c in cards:
            if "reader" not in c:
                continue
            if [
                line.strip()[:1] for line in c["outline"].splitlines() if line.strip()
            ] != list("①②③"):
                raise ValueError("评论题只写三步提纲")
            for x in c["evidence"]:
                if (
                    not x["note"].strip()
                    or not x.get("match")
                    or x.get("match") != x["name"]
                ):
                    raise ValueError("评论题每份材料需用 match 核对原名并注明具体用途")
                if (
                    x.get("kind") == "文件"
                    and not Path(local[x["index"]]["path"]).is_file()
                ):
                    raise ValueError("引用的本机文件已不存在")
    template = (Path(__file__).resolve().parents[1] / "assets/board.html").read_text()

    def output(name, payload):
        html = template.replace(
            "DATA_HERE", json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
        )
        for dest in (day / name, base / name):
            write(dest, html)
        print(base / name)

    if review is not None:
        # The focused page never substitutes today's regular cards for an empty review.
        focused = [c for c in cards if c.get("reader")]
        focus_ids = {c["id"] for c in focused}
        selected = [q for q in candidates if q["id"] in focus_ids]
        output(
            "评论选题.html",
            dict(
                data,
                cards=focused,
                materialPool=materials if focused else [],
                candidates=selected,
                pool=len(selected),
                commentsOnly=True,
            ),
        )
    if not only:
        output("今日选题.html", data)
    if not a.no_open:
        from board_open import open_board

        open_board(base / ("评论选题.html" if only else "今日选题.html"))


parser = argparse.ArgumentParser()
subs = parser.add_subparsers(dest="action", required=True)
p = subs.add_parser("scan")
p.add_argument("--project", action="append", default=[])
p.add_argument("--days", type=int, default=5)
p = subs.add_parser("fetch")
p.add_argument("query", nargs="*")
p.add_argument("--skip-hot", action="store_true")
p.add_argument(
    "--resilient", action="store_true", help="部分来源失败时保留其他实时结果"
)
p.add_argument(
    "--extend", action="store_true", help="追加公开关键词，保留当日问题及原采样时间"
)
p = subs.add_parser("recommend", help="将知乎官方推荐追加到当日问题池")
source = p.add_mutually_exclusive_group()
source.add_argument("--input", type=Path, help="只读导入当天接口 Data 快照，不访问网络")
source.add_argument(
    "--use-cli-keychain", action="store_true", help="使用 macOS 上已配置的知乎 CLI 授权"
)
p = subs.add_parser("answered")
p.add_argument("ids", nargs="+")
p.add_argument("--undo", action="store_true")
p = subs.add_parser("observe", help="核对候选题的回答总数并记录快照")
p.add_argument("ids", nargs="+")
p.add_argument("--use-cli-keychain", action="store_true")
p = subs.add_parser("record")
p.add_argument("pairs", nargs="+")
p.add_argument("--at")
p = subs.add_parser("render")
p.add_argument("--no-open", action="store_true", help="仅生成文件，不打开 Brave")
p.add_argument("--without-comments", action="store_true", help="本轮仅生成普通选题")
a = parser.parse_args()
globals()[a.action](a)
