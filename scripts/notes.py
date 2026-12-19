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
sources = [*roots, "feishu", "feishu_wiki", "flomo", "notion"]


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


def memo_search(terms, token):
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
    for i, q in enumerate(terms):
        args = {field: [q] if schema[field].get("type") == "array" else q}
        if "limit" in schema:
            args["limit"] = 6
        r = call(3 + i, "tools/call", dict(name="memo_search", arguments=args))
        results = r.get("structuredContent")
        if not results:
            results = json.loads(r["content"][0]["text"])
        if not isinstance(results.get("memos"), list):
            raise ValueError("flomo schema")
        rows = []
        for memo in results["memos"]:
            text = tidy(memo.get("content", ""))
            if not text:
                continue
            title = (text[:46] + "…") if len(text) > 46 else text
            rows.append((title, text, memo.get("url", ""), str(memo.get("id", ""))))
        yield rows


def round_robin(groups):
    from itertools import zip_longest

    for row in zip_longest(*groups):
        for result in row:
            if result is not None:
                yield result


def flomo(q, token):
    yield from round_robin(memo_search([q], token))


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


def lark(*args):
    cli = shutil.which("lark-cli") or str(home / ".local/bin/lark-cli")
    p = subprocess.run(
        [cli, *args, "--as", "user", "--format", "json"],
        capture_output=True,
        timeout=45,
        check=True,
    )
    return json.loads(p.stdout)["data"]


def wiki(terms, space):
    if not space:
        raise ValueError("MissingWikiSpace")
    page = ""
    while True:
        data = lark(
            "wiki",
            "+space-list",
            "--page-size",
            "50",
            *(["--page-token", page] if page else []),
        )
        sid = next((v["space_id"] for v in data["spaces"] if v["name"] == space), None)
        if sid:
            break
        page = data.get("page_token")
        if not data.get("has_more") or not page:
            raise ValueError("UnknownWikiSpace")
    yield from round_robin(feishu(t, sid) for t in terms)


def feishu(q, space_id=None):
    data = lark(
        "drive",
        "+search",
        "--query",
        q,
        "--page-size",
        "6",
        *(["--space-ids", space_id] if space_id else []),
    )
    for v in data["results"]:
        yield (
            v["title_highlighted"],
            v.get("summary_highlighted") or "",
            v["result_meta"].get("url", ""),
        )


skip = re.compile(
    r"(?i)^(?:[.]|node_modules$|target$|venv$|build$|dist$|__pycache__|Codex永久记忆|知乎选题雷达|zhihu-topic-radar|orangeq$|credentials|secrets?|password|密钥|密码|隐私|备份|cache$|logs?$|vendor$|Library$|auth$|AGENTS[.]md|SKILL[.]md)"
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
    parser.add_argument(
        "--wiki-space",
        help="知识库确切名称，默认使用本机 radar-sources.json 中的 wiki_space",
    )
    parser.add_argument(
        "--extend", action="store_true", help="追加新材料，保留本日已有引用序号"
    )
    a = parser.parse_args()
    base = Path(
        os.getenv(
            "RADAR_HOME",
            Path(os.getenv("RADAR_WORKSPACE", Path.home() / "Documents/Codex"))
            / "知乎选题雷达",
        )
    ).expanduser()
    day = base / str(dt.datetime.now(ZoneInfo("Asia/Shanghai")).date())
    day.mkdir(parents=True, exist_ok=True)
    config = base / "radar-sources.json"
    space = a.wiki_space or (
        json.loads(config.read_text()).get("wiki_space") if config.exists() else None
    )
    dest = day / "notes.json"
    prior = json.loads(dest.read_text()) if dest.exists() and a.extend else {}
    items = prior.get("items", [])
    states = prior.get("status", {})

    def ident(k, title, url, body, memo):
        if k == "flomo":
            return ("flomo", memo or (title, tidy(body)))
        return ("url", url) if url else (k, title, tidy(body))

    seen = {
        ident(
            v["kind"], v["name"], v.get("url", ""), v.get("note", ""), v.get("memo_id")
        ): v
        for v in items
    }

    def collect(k, it):
        found = set()
        try:
            for title, text, url, *props in it:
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
                if k == "flomo" and u.hostname not in [
                    "flomoapp.com",
                    "v.flomoapp.com",
                    "www.flomoapp.com",
                ]:
                    url = ""
                memo = props[0] if props else ""
                if (
                    k == "flomo"
                    and memo
                    and url
                    and u.hostname == "v.flomoapp.com"
                    and u.path == "/mine/"
                    and re.fullmatch(r"[A-Za-z0-9_-]{5,50}", memo)
                ):
                    url = "https://v.flomoapp.com/mine/?memo_id=" + memo
                key = ident(k, title, url, text, memo)
                if key in found:
                    continue
                found.add(key)
                if key not in seen:
                    v = dict(kind=k, name=title, note=tidy(text), url=url)
                    if memo:
                        v["memo_id"] = memo
                    items.append(v)
                    seen[key] = v
                if k == "feishu_wiki":
                    seen[key]["wiki_space"] = space
                if len(found) >= 12:
                    break
            states[k] = "命中 " + str(len(found))
        except Exception as e:
            states[k] = "读取未完成 · " + type(e).__name__ + str(getattr(e, "code", ""))

    chosen = a.source or list(roots)
    # Prefer verified wiki provenance when the same link is returned by global search.
    if "feishu_wiki" in chosen and "feishu" in chosen:
        chosen.remove("feishu_wiki")
        chosen.insert(chosen.index("feishu"), "feishu_wiki")
    for k in chosen:
        if k in roots:
            collect(k, local(roots[k], [s.lower() for s in a.terms]))
            continue
        token = os.getenv(
            {"notion": "NOTION_TOKEN", "flomo": "FLOMO_MCP_TOKEN"}.get(k, "LARK_UNUSED")
        )
        if k not in ("feishu", "feishu_wiki") and not token:
            states[k] = "待连接"
            continue
        if any(
            len(t) > 30 or not tidy(t) or re.search("[/@\\n]", t) or tidy(t) != t
            for t in a.terms
        ):
            states[k] = "需使用公开短词"
            continue
        if k == "feishu_wiki":
            if not space:
                states[k] = "待指定知识库"
                continue
            collect(k, wiki(a.terms, space))
            continue
        if k == "flomo":

            def memos():
                yield from round_robin(memo_search(a.terms, token))

            collect(k, memos())
            continue
        if k == "feishu":

            def docs():
                yield from round_robin(feishu(t) for t in a.terms)

            collect(k, docs())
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
