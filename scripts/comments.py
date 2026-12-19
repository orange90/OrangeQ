"""Collect a bounded, private discussion sample on the current user's Zhihu posts."""

import argparse
import base64
import datetime as dt
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo
import html

TZ = ZoneInfo("Asia/Shanghai")
ALLOWED = {"answer", "article", "pin", "zvideo"}
ERRORS = {
    10001: "作品或参数不可用",
    20001: "知乎授权不可用",
    30001: "频率或额度受限",
    30002: "累计额度已用尽",
    30003: "访问受限",
    90001: "知乎服务暂不可用",
}


class Stop(Exception):
    def __init__(self, msg, code=0):
        super().__init__(msg)
        self.code = code


def credential(mac):
    key = os.getenv("ZHIHU_ACCESS_SECRET", "").strip()
    if not key and mac and sys.platform == "darwin":
        # Opt-in to the existing Zhihu CLI entry only. Never log security's output.
        result = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                "zhihu-cli",
                "-a",
                "access-secret",
                "-w",
            ],
            capture_output=True,
            timeout=25,
        )
        if not result.returncode:
            key = result.stdout.decode().strip()
            if key.startswith("go-keyring-base64:"):
                key = (
                    base64.b64decode(key.partition(":")[2], validate=True)
                    .decode()
                    .strip()
                )
    if not key:
        raise Stop("尚未取得知乎开放平台授权")
    return key


class API:
    def __init__(self, key, *, groups=("user_data", "creator")):
        self.key = key
        self.remaining = {}
        self.next_request = 0.0
        self.check(*groups)

    def request(self, path, **params):
        # One HTTPS origin, no redirects, no third-party proxies or cookies.
        conn = http.client.HTTPSConnection("developer.zhihu.com", timeout=18)
        try:
            search = path == "knowledge/search"
            conn.request(
                "POST" if search else "GET",
                "/api/v1/" + path + ("" if search else "?" + urlencode(params)),
                body=json.dumps(params, ensure_ascii=False).encode()
                if search
                else None,
                headers={
                    "Authorization": "Bearer " + self.key,
                    "X-Request-Timestamp": str(int(time.time())),
                    "Content-Type": "application/json",
                },
            )
            resp = conn.getresponse()
            if resp.status != 200:
                raise Stop(f"知乎接口 HTTP {resp.status}")
            payload = json.loads(resp.read(6_000_000))
            code = payload.get("Code")
            if code != 0 or "Data" not in payload:
                raise Stop(ERRORS.get(code, "知乎接口数据异常"), code)
            return payload["Data"]
        finally:
            conn.close()

    def check(self, *groups):
        rows = self.request("quota", APIIDs=",".join(groups))
        self.remaining = {
            x["APIID"]: int(x["RemainingQuota"])
            for x in rows
            if x.get("APIID") in groups
        }

    def __call__(self, name, **params):
        if name == "knowledge/search":
            group, path = "knowledge", name
        else:
            group = "user_data" if name == "contents" else "creator"
            path = "user/" + name
        if self.remaining.get(group, 0) < 1:
            raise Stop("未确认有剩余免费额度，停止读取")
        self.remaining[group] -= 1
        # Space calls shared by several creator endpoints. Do not retry throttled requests.
        if self.next_request > time.monotonic():
            time.sleep(max(0.0, self.next_request - time.monotonic()))
        self.next_request = time.monotonic() + 2.5
        return self.request(path, **params)


def plain(value, limit):
    text = html.unescape(str(value or ""))
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = re.sub(r"<[^>]*>", " ", text)
    text = re.sub(
        r"https?://\S+|[\w.+-]+@[\w.-]+|@[\w.-]+|(?<!\d)1[3-9]\d{9}(?!\d)|[A-Za-z0-9_-]{30,}",
        "…",
        text,
    )
    return " ".join(text.split())[:limit]


def content_url(v):
    u = urlsplit(v)
    if u.scheme != "https" or u.netloc not in (
        "www.zhihu.com",
        "zhuanlan.zhihu.com",
        "zhihu.com",
    ):
        return ""
    if not re.fullmatch(r"/(?:(?:question/\d+/)?answer|p|pin|zvideo)/\d+/?", u.path):
        return ""
    return "https://" + u.netloc + u.path.rstrip("/")


def pages(api, name, params, cap, issues):
    offset = 0
    for _ in range(cap):
        data = api(name, Offset=offset, **params)
        if not isinstance(data, dict) or not isinstance(data.get("Items"), list):
            raise Stop("知乎列表字段不完整")
        yield data["Items"]
        paging = data.get("Paging") or {}
        if paging.get("IsEnd") is True:
            return
        next_offset = str(paging.get("NextOffset", ""))
        if (
            paging.get("IsEnd") is not False
            or not next_offset.isdigit()
            or int(next_offset) <= offset
        ):
            issues.append("分页状态异常，停止翻页")
            return
        offset = int(next_offset)
    issues.append("达到采样页数上限")


def start(now, days):
    return dict(
        run=secrets.token_hex(10),
        time=now.isoformat(timespec="seconds"),
        days=days,
        status="ok",
        reason="",
        seen=0,
        checked=0,
        posts=[],
    )


def collect(api, report, limit=15, page_limit=3):
    since = (
        int(dt.datetime.fromisoformat(report["time"]).timestamp())
        - 86400 * report["days"]
    )
    issues = []
    selected = {}
    try:
        for rows in pages(
            api,
            "contents",
            dict(ContentType="all", SortField="ts", SortOrder="desc", Limit=50),
            3,
            issues,
        ):
            past_window = False
            for v in rows:
                stamp = v.get("CreatedAt")
                if not str(stamp).isdigit() or int(stamp) <= 0:
                    issues.append("有作品缺少发布时间")
                    continue
                if int(stamp) < since:
                    past_window = True
                    continue
                if v.get("ContentType") not in ALLOWED:
                    continue
                url = content_url(v["Url"])
                if url:
                    selected[url] = v
                else:
                    issues.append("跳过无法核对链接的作品")
            if len(selected) > limit or past_window:
                break
        report["seen"] = len(selected)
        if len(selected) > limit:
            issues.append("仅检查最近一批作品")
        for index, (url, v) in enumerate(list(selected.items())[:limit], 1):
            report["checked"] += 1
            post = dict(
                url=url,
                title=plain(v["Title"], 170)
                or "无标题"
                + {
                    "answer": "回答",
                    "pin": "想法",
                    "zvideo": "视频",
                    "article": "文章",
                }[v["ContentType"]],
                summary=plain(v.get("Summary"), 800),
                kind=v["ContentType"],
                published=v["CreatedAt"],
                comments=[],
            )
            # Keep only a per-run reference for threading, never an author identifier.
            ids = {}

            def ref(cid):
                return (
                    ids.setdefault(str(cid), f"p{index}c{len(ids) + 1}")
                    if cid and str(cid) != "0"
                    else ""
                )

            seen = set()
            success = False
            try:
                for rows in pages(
                    api,
                    "content_comments",
                    dict(ContentUrl=url, Order="reverse", Limit=50),
                    page_limit,
                    issues,
                ):
                    if not success:
                        report["posts"].append(post)
                        success = True
                    for row in rows:
                        root = row.get("Comment") or {}
                        for x in [root, *(row.get("Children") or [])]:
                            cid = ref(x.get("ID"))
                            text = plain(x.get("Content"), 650)
                            if not cid or not text or cid in seen:
                                continue
                            seen.add(cid)
                            parent = (
                                ""
                                if x is root
                                else ref(
                                    x.get("ReplyID")
                                    or x.get("RootID")
                                    or root.get("ID")
                                )
                            )
                            post["comments"].append(
                                dict(
                                    id=cid,
                                    parent=parent,
                                    text=text,
                                    self=x.get("IsAuthor"),
                                )
                            )
                if post["comments"]:
                    detail = api("content_detail", ContentUrl=url)
                    body = plain(detail.get("Body"), 12001)
                    if body:
                        post["excerpt"] = body[:12000]
                        post["truncated"] = len(body) > 12000
                    else:
                        issues.append("部分作品仅有摘要")
            except Stop as err:
                if err.code != 10001:
                    raise
                issues.append("部分作品正文或评论不可用")
    except Stop as err:
        issues.append(str(err))
    except (
        KeyError,
        ValueError,
        AttributeError,
        TypeError,
        OSError,
        http.client.HTTPException,
    ):
        issues.append("读取中断或返回字段异常")
    if issues:
        report["status"] = "partial" if report["posts"] else "unavailable"
        report["reason"] = "、".join(dict.fromkeys(issues))
    return report


def save(report, root):
    folder = root / report["time"][:10]
    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=folder, mode="w", encoding="utf-8", delete=False
    ) as handle:
        json.dump(report, handle, ensure_ascii=False, indent=1)
    Path(handle.name).replace(folder / "comments.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--limit", type=int, default=15)
    parser.add_argument("--pages", type=int, default=3)
    parser.add_argument(
        "--use-cli-keychain",
        action="store_true",
        help="使用 macOS 上已配置的知乎 CLI 授权",
    )
    a = parser.parse_args()
    if not (1 <= a.days <= 365 and 1 <= a.limit <= 50 and 1 <= a.pages <= 10):
        parser.error("days 1–365，limit 1–50，pages 1–10")
    os.umask(0o077)
    base = Path(
        os.getenv("RADAR_WORKSPACE", Path.home() / "Documents/Codex")
    ).expanduser()
    root = Path(os.getenv("RADAR_HOME", base / "知乎选题雷达")).expanduser().resolve()
    report = start(dt.datetime.now(TZ), a.days)
    try:
        api = API(credential(a.use_cli_keychain))
        collect(api, report, a.limit, a.pages)
    except Stop as exc:
        report.update(status="unavailable", reason=str(exc))
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        subprocess.SubprocessError,
        http.client.HTTPException,
    ):
        report.update(status="unavailable", reason="授权或额度查询失败")
    save(report, root)
    print(
        report["status"],
        len(report["posts"]),
        "篇",
        sum(len(x["comments"]) for x in report["posts"]),
        "条",
        report["reason"],
    )
    return 1 if report["status"] == "unavailable" else 0


if __name__ == "__main__":
    sys.exit(main())
