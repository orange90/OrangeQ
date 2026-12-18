"""Bounded, read-only local and cloud note search. No third-party Python packages."""

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import urllib.request as web
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

home = Path.home()
roots = {
    "obsidian": Path(os.getenv("OBSIDIAN_VAULT", home / "Documents/obsidian")),
    "codex": Path(os.getenv("RADAR_WORKSPACE", home / "Documents/Codex")),
    "workbuddy": Path(os.getenv("WORKBUDDY_DIR", home / "WorkBuddy")),
}
sources = [*roots, "feishu", "flomo", "notion"]


class NoRedirect(web.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, token, obj, extra=None):
    headers = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        **(extra or {}),
    }
    req = web.Request(url, json.dumps(obj).encode(), headers)
    with web.build_opener(NoRedirect()).open(req, timeout=20) as resp:
        session = resp.headers.get("Mcp-Session-Id")
        if resp.status == 202:
            return {}, session
        if resp.headers.get_content_type() == "text/event-stream":
            for line in resp:
                if line.startswith(b"data:"):
                    msg = json.loads(line[5:])
                    if msg.get("id") == obj.get("id"):
                        return msg, session
            raise ValueError("no response")
        return json.loads(resp.read(4000000)), session


def flomo(q, token):
    headers = {}

    def call(i, m, p):
        body = dict(jsonrpc="2.0", method=m, params=p)
        if i:
            body["id"] = i
        r, s = request("https://flomoapp.com/mcp", token, body, headers)
        if s:
            headers["Mcp-Session-Id"] = s
        if "error" in r or r.get("result", {}).get("isError"):
            raise ValueError("MCP")
        return r.get("result", {})

    init = call(
        1,
        "initialize",
        dict(
            protocolVersion="2025-03-26",
            capabilities={},
            clientInfo=dict(name="topic-radar", version="1"),
        ),
    )
    headers["MCP-Protocol-Version"] = init["protocolVersion"]
    call(None, "notifications/initialized", {})
    t = next(
        x for x in call(2, "tools/list", {})["tools"] if x["name"] == "memo_search"
    )
    schema = t["inputSchema"]["properties"]
    field = next(
        k for k in ["keyword", "query", "keywords", "search", "q"] if k in schema
    )
    args = {field: [q] if schema[field].get("type") == "array" else q}
    if "limit" in schema:
        args["limit"] = 5
    r = call(3, "tools/call", dict(name="memo_search", arguments=args))

    def walk(x):
        if isinstance(x, list):
            for y in x:
                yield from walk(y)
        elif isinstance(x, dict):
            body = x.get("content") or x.get("text")
            if isinstance(body, str):
                if body.strip().startswith(("[", "{")):
                    try:
                        yield from walk(json.loads(body))
                        return
                    except ValueError:
                        pass
                yield "flomo · " + q, body, x.get("url", "")
            else:
                for y in x.values():
                    yield from walk(y)

    yield from walk(r.get("structuredContent") or r.get("content", []))


def notion(q, token):
    r, _ = request(
        "https://api.notion.com/v1/search",
        token,
        dict(query=q, filter={"property": "object", "value": "page"}, page_size=10),
        {"Notion-Version": "2026-12-01", "Accept": "application/json"},
    )
    for v in r["results"]:
        title = "".join(
            t.get("plain_text", "")
            for prop in v["properties"].values()
            if prop.get("type") == "title"
            for t in prop["title"]
        )
        yield title, "仅标题匹配", v.get("url", "")


def feishu(q):
    cli = shutil.which("lark-cli") or str(home / ".local/bin/lark-cli")
    p = subprocess.run(
        [
            cli,
            "drive",
            "+search",
            "--as",
            "user",
            "--query",
            q,
            "--page-size",
            "6",
            "--format",
            "json",
        ],
        capture_output=True,
        timeout=45,
        check=True,
    )
    for v in json.loads(p.stdout)["data"]["results"]:
        yield (
            v["title_highlighted"],
            v.get("summary_highlighted") or "",
            v["result_meta"].get("url", ""),
        )


skip = re.compile(
    r"(?i)^(?:[.]|node_modules$|target$|venv$|build$|dist$|__pycache__|Codex.*记忆|知乎选题雷达|zhihu-topic-radar|credentials|secrets?|password|密钥|密码|隐私|备份|cache$|logs?$|vendor$|Library$|auth$|AGENTS[.]md|SKILL[.]md)"
)


def local(root, terms):
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError()
    if root in (home, Path("/"), home / ".codex", home / ".workbuddy"):
        raise PermissionError()
    best = []
    seen = 0
    for path, dirs, files in os.walk(root):
        dirs[:] = (
            sorted(
                [
                    d
                    for d in dirs
                    if not skip.search(d) and not (Path(path) / d).is_symlink()
                ],
                reverse=True,
            )
            if len(Path(path).relative_to(root).parts) < 6
            else []
        )
        for f in sorted(files):
            p = Path(path) / f
            if (
                skip.search(f)
                or p.suffix.lower()
                not in [".md", ".txt", ".org", ".markdown", ".mdx", ".srt"]
                or p.is_symlink()
                or not p.is_file()
            ):
                continue
            if seen >= 2400:
                break
            seen += 1
            try:
                with p.open(errors="ignore") as h:
                    t = h.read(48000)
                stamp = p.stat().st_mtime
            except OSError:
                continue
            s = t.lower()
            matches = [w for w in terms if w in s or w in f.lower()]
            if not matches:
                continue
            idx = min([s.index(w) for w in matches if w in s] or [0])
            score = 3 * sum(w in f.lower() for w in matches) + len(matches)
            best.append((score, stamp, f, t[max(0, idx - 40) : idx + 115], p.as_uri()))
        if seen >= 2400:
            break
    for _, __, f, t, u in sorted(best, reverse=True)[:12]:
        yield f, t, u


def tidy(s):
    t = html.unescape(re.sub("<[^>]*>", "", str(s)))
    t = re.sub(
        r"https?://\S+|[\w.+-]+@[\w.-]+|(?:/Users|/private)/\S+|[A-Za-z0-9_-]{28,}|1[3-9]\d{9}",
        "…",
        t,
    )
    if re.search(
        "(?i)密码|密钥|cookie|bearer|api.key|secret|身份证|验证码|token[=:]", t
    ):
        return ""
    return " ".join(t.split())[:145]


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("terms", nargs="+")
    parser.add_argument("--source", action="append", choices=sources)
    parser.add_argument("--dir", action="append", default=[])
    parser.add_argument("--import-json", type=Path)
    a = parser.parse_args()
    base = Path(
        os.getenv("RADAR_HOME", roots["codex"].expanduser() / "知乎选题雷达")
    ).expanduser()
    day = base / str(dt.datetime.now(ZoneInfo("Asia/Shanghai")).date())
    day.mkdir(parents=True, exist_ok=True)
    items = []
    states = {}
    seen = set()

    def collect(k, it):
        start = len(items)
        try:
            for title, text, url in it:
                title = tidy(title)
                url = url or ""
                if not title:
                    continue
                u = urlsplit(url)
                if not (
                    (u.scheme == "file" and (k in roots or k.startswith("目录")))
                    or (u.scheme == "https" and u.hostname and not u.username)
                ):
                    url = ""
                if url.startswith("https:"):
                    url = url.split("?")[0].split("#")[0]
                name = (k, title, url or tidy(text))
                if name in seen:
                    continue
                seen.add(name)
                items.append(dict(kind=k, name=title, note=tidy(text), url=url))
                if len(items) - start >= 12:
                    break
            states[k] = "命中 " + str(len(items) - start)
        except Exception as e:
            states[k] = "读取未完成 · " + type(e).__name__ + str(getattr(e, "code", ""))

    for k in a.source or ([] if a.dir or a.import_json else list(roots)):
        if k in roots:
            collect(k, local(roots[k], [s.lower() for s in a.terms]))
            continue
        token = os.getenv(
            {"notion": "NOTION_TOKEN", "flomo": "FLOMO_MCP_TOKEN"}.get(k, "LARK_UNUSED")
        )
        if k != "feishu" and not token:
            states[k] = "待连接"
            continue
        if any(
            len(t) > 30 or not tidy(t) or re.search("[/@\\n]", t) or tidy(t) != t
            for t in a.terms
        ):
            states[k] = "需使用公开短词"
            continue
        collect(
            k,
            (
                row
                for t in a.terms
                for row in (feishu(t) if k == "feishu" else globals()[k](t, token))
            ),
        )
    for i, v in enumerate(a.dir):
        collect("目录 " + str(i + 1), local(Path(v), [t.lower() for t in a.terms]))
    if a.import_json:
        for k, rows in json.loads(a.import_json.read_text()).items():
            if k not in ("flomo", "notion", "其他笔记", "feishu"):
                raise ValueError(k)
            collect(
                k, ((x["title"], x.get("snippet", ""), x.get("url", "")) for x in rows)
            )
    dest = day / "notes.json"
    temp = dest.with_suffix(".tmp")
    temp.write_text(
        json.dumps(dict(status=states, items=items), ensure_ascii=False, indent=1)
    )
    temp.replace(dest)
    print(states)
    for i, x in enumerate(items):
        print(i, x["kind"], x["name"][:55])


if __name__ == "__main__":
    main()
