"""Validate comment provenance. Only publish the review's anonymized summaries."""

import datetime as dt
import re
import unicodedata
from urllib.parse import urlsplit


def _require(valid, message):
    if not valid:
        raise ValueError(message)


def _normal(text):
    return "".join(
        c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum()
    )


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _number(value):
    return type(value) is int and value >= 0


def _work(post):
    """Keep a public work URL, discarding query, fragment and tracking metadata."""
    url = urlsplit(post.get("url", ""))
    path = url.path.rstrip("/")
    match = re.fullmatch(
        r"/(?:(?:question/([0-9]+)/)?answer|p|pin|zvideo)/[0-9]+", path
    )
    _require(
        url.scheme == "https"
        and url.netloc in {"zhihu.com", "www.zhihu.com", "zhuanlan.zhihu.com"}
        and match,
        "评论来源必须指向自己的知乎作品",
    )
    title = post.get("title") or "已发布作品"
    _require(_text(title), "请核实作品标题")
    return {"title": title.strip(), "url": f"https://{url.netloc}{path}"}, match[1]


_PRIVATE = re.compile(
    r"[@＠<>]|://|(?:^|[^a-z0-9一-鿿])(?:[a-z]:)?[\\/]|(?:~|\.\.)[/\\]"
    r"|\d{11,}|(?:bearer\s+|(?:token|secret|cookie|密码|密钥)\s*[:=])",
    re.I,
)


def _summarizer(comments, run):
    # The review may contain untrusted text. Drop all identifiers and source fields,
    # and fail closed on verbatim comments or common sensitive strings in summaries.
    ids = {run, *comments}
    originals = {_normal(c["text"]) for _, c in comments.values()} - {""}

    def summary(value):
        _require(_text(value), "请填写匿名追问概括、匹配依据或未入选的具体原因")
        value = " ".join(value.split())
        text = unicodedata.normalize("NFKC", value)
        _require(
            len(text) <= 500 and not _PRIVATE.search(text), "概括中含敏感信息或过长"
        )
        norm = _normal(text)
        _require(norm, "请填写有效的概括")
        _require(
            not ids.intersection(re.findall(r"[a-zA-Z0-9_-]+", text)),
            "请勿在概括中包含内部编号",
        )
        if norm in originals or any(len(raw) >= 8 and raw in norm for raw in originals):
            raise ValueError("请概括评论，不要复制评论原文")
        return value

    return summary


def _has_material(card):
    # render has resolved each index against the local file or notes snapshot.
    return any(
        isinstance(item, dict)
        and _number(item.get("note_index", item.get("index")))
        and all(_text(item.get(field)) for field in ("name", "kind", "note"))
        for item in card.get("evidence", [])
    )


def apply_review(data, snapshot, decisions):
    """Attach validated reader signals to rendered cards, or leave legacy data alone."""
    cards = {c["id"]: c for c in data["cards"]}
    _require(len(cards) == len(data["cards"]), "问题编号重复")
    _require(not any("reader" in c for c in cards.values()), "请从复核记录生成 reader")
    if snapshot is None and decisions is None:
        return
    _require(
        isinstance(snapshot, dict) and isinstance(decisions, dict),
        "缺少评论快照或复核记录",
    )
    run = snapshot.get("run")
    _require(
        _text(run) and run == decisions.get("run"), "评论快照已更新，请重新核对本轮评论"
    )
    status, posts = snapshot.get("status"), snapshot.get("posts")
    _require(
        status in ("ok", "partial", "unavailable") and isinstance(posts, list),
        "评论读取状态无效",
    )
    _require(status != "unavailable" or not posts, "读取失败时不得混入历史评论")
    ideas = decisions.get("ideas")
    _require(
        type(decisions.get("only")) is bool and isinstance(ideas, list),
        "请指定 only 和 ideas",
    )
    days, checked = snapshot.get("days"), snapshot.get("checked")
    seen = snapshot.get("seen", checked)
    _require(
        all(map(_number, (days, checked, seen))) and days and checked >= len(posts),
        "作品统计无效",
    )
    stamp = snapshot.get("time")
    _require(_text(stamp), "缺少评论采集时间")
    dt.datetime.fromisoformat(stamp)

    comments, works, prior_titles, prior_ids = {}, [], set(), set()
    for index, post in enumerate(posts):
        work, qid = _work(post)
        works.append(work)
        prior_titles.add(_normal(work["title"].removesuffix(" - 知乎")))
        prior_ids.add(qid)
        _require(isinstance(post.get("comments"), list), "缺少作品评论列表")
        for comment in post["comments"]:
            key = comment.get("id")
            _require(
                _text(key) and key not in comments and _text(comment.get("text")),
                "评论缺少内容或编号重复",
            )
            comments[key] = (index, comment)

    summary = _summarizer(comments, run)

    used, accepted, rejected = set(), {}, []
    for idea in ideas:
        refs = idea.get("refs")
        _require(isinstance(refs, list) and refs, "每条灵感都要关联评论")
        for key in refs:
            _require(
                _text(key) and key in comments and key not in used,
                "评论不存在或已被引用",
            )
            used.add(key)
        sources = {comments[key][0] for key in refs}
        _require(len(sources) == 1, "同一条灵感的引用应来自同一篇作品")
        rows = [comments[key][1] for key in refs]
        _require(
            not any(c.get("self") or c.get("excluded") for c in rows),
            "本人回复或已排除的评论不能作为读者线索",
        )
        work = works[sources.pop()]
        item = dict(
            title=summary(work["title"]),
            url=work["url"],
            idea=summary(idea.get("idea")),
        )
        if "id" not in idea:
            rejected.append(dict(item, reason=summary(idea.get("reason"))))
            continue
        _require(not idea.get("reason"), "不能同时入选和拒绝同一灵感")
        _require(
            any(not c.get("parent") or c.get("self") is False for c in rows),
            "身份未核实的跟帖不能单独支撑新题",
        )
        qid = idea["id"]
        _require(
            _text(qid) and qid in cards and qid not in accepted,
            "请核对入选题号，避免重复入选",
        )
        card = cards[qid]
        title = card.get("title")
        _require(
            _text(title)
            and qid not in prior_ids
            and _normal(title.removesuffix(" - 知乎")) not in prior_titles,
            "入选问题与已发布作品重复或缺少标题",
        )
        _require(_has_material(card), "缺少可核对的个人材料及具体用法")
        accepted[qid] = dict(item, fit=summary(idea.get("fit")), count=len(refs))

    _require(
        not decisions["only"] or accepted.keys() == cards.keys(),
        "仅看评论时不能用其他选题补位",
    )
    reasons = [
        summary(v) for v in (snapshot.get("reason"), decisions.get("reason")) if v
    ]
    reason = " ".join(dict.fromkeys(reasons))
    if status == "unavailable":
        reason = (
            reasons[0] if snapshot.get("reason") else "未能读取评论，暂时无法判断。"
        )
    elif not reason and not accepted:
        reason = "本轮没有找到既能回应读者追问、又有合适材料的新题。"
    data["discussion"] = dict(
        status=status,
        time=stamp,
        days=days,
        seen=seen,
        checked=checked,
        posts=len(works),
        comments=len(comments),
        reason=reason,
        rejected=rejected,
    )
    for qid, item in accepted.items():
        cards[qid]["reader"] = item
