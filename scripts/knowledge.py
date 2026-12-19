"""Read only matching documents in the user's personal Zhihu knowledge bases."""

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile

from comments import API, Stop, TZ, content_url, credential, plain
from notes import tidy

KIND = "zhihu_kb"


def public_term(term):
    return (
        0 < len(term) <= 30
        and tidy(term) == plain(term, 30) == term
        and not re.search(r"[/\\@:\n=]|[0-9]{7,}|(?i:token|password)", term)
    )


def excerpt(value):
    if not isinstance(value, str) or re.search(
        r"(?i)password|token\s*[:=]|/Users/|/private/|[0-9]{11,}", value
    ):
        return ""
    return plain(tidy(value), 145)


def document(row):
    title = excerpt(row["DocName"])
    if not title:
        return None
    parts = row.get("Content") or []
    if not isinstance(parts, list):
        raise Stop("知识库检索结果格式异常")
    note = next((s for p in parts if (s := excerpt(p))), "")
    # File origins may contain signed download URLs. Only link public-style
    # Zhihu answer and article paths, without query strings or fragments.
    try:
        url = content_url(row.get("OriginUrl") or "")
    except (ValueError, TypeError, AttributeError):
        url = ""
    if not ("/answer/" in url or "/p/" in url):
        url = ""
    identity = row.get("RecallContentID") or (str(row["KnowledgeBaseID"]) + ":" + title)
    digest = hashlib.sha256(str(identity).encode()).hexdigest()
    return dict(kind=KIND, name=title, note=note, url=url, doc_hash=digest)


def collect(data, terms, use_keychain):
    items = data.setdefault("items", [])
    existing = {
        v.get("url") or v.get("doc_hash"): v for v in items if v.get("kind") == KIND
    }
    found = set()
    completed = 0
    reason = ""
    try:
        if not 1 <= len(terms) <= 4 or not all(map(public_term, terms)):
            raise Stop("请使用一至四个公开短词")
        api = API(credential(use_keychain), groups=("knowledge",))
        for term in dict.fromkeys(terms):
            rows = api(
                "knowledge/search", Query=term, RecallScopes=["personal"], Limit=10
            )
            if not isinstance(rows["Items"], list):
                raise Stop("知识库检索结果格式异常")
            for row in rows["Items"][:10]:
                doc = document(row)
                if not doc:
                    continue
                key = doc["url"] or doc["doc_hash"]
                if key not in existing:
                    items.append(doc)
                    existing[key] = doc
                elif doc["note"] and (
                    key not in found or not existing[key].get("note")
                ):
                    # Leave names and offsets intact for existing pick references.
                    existing[key]["note"] = doc["note"]
                found.add(key)
            completed += 1
    except Stop as exc:
        reason = {50002: "知识库检索暂不可用", 10001: "知识库请求参数不可用"}.get(
            exc.code, str(exc)
        )
    except (OSError, subprocess.SubprocessError, http.client.HTTPException):
        reason = "网络或本机授权不可用"
    except (KeyError, TypeError, ValueError, AttributeError):
        reason = "授权或接口数据格式异常"
    status = f"命中 {len(found)} · 个人知识库"
    if reason:
        if completed or found:
            status = f"命中 {len(found)} · 部分完成 · {reason}"
        else:
            status = f"读取失败 · {reason}"
    data.setdefault("status", {})[KIND] = status
    return status


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("terms", nargs="+")
    parser.add_argument("--use-cli-keychain", action="store_true")
    args = parser.parse_args()
    base = Path(
        os.getenv(
            "RADAR_HOME",
            Path(os.getenv("RADAR_WORKSPACE", Path.home() / "Documents/Codex"))
            / "知乎选题雷达",
        )
    )
    dest = base.expanduser() / str(dt.datetime.now(TZ).date()) / "notes.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(dest.read_text()) if dest.exists() else {}
    status = collect(data, args.terms, args.use_cli_keychain)
    with NamedTemporaryFile("w", dir=dest.parent, delete=False) as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=1)
    Path(tmp.name).replace(dest)
    print(status)
    return int(status.startswith("读取失败"))


if __name__ == "__main__":
    raise SystemExit(main())
