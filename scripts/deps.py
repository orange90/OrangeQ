"""Read-only by default. Install only named, pinned skills after user consent."""

import argparse
import os
import shutil
import hashlib
import tempfile
import zipfile
import stat
import sys
from pathlib import Path
from urllib.request import urlopen

home = Path.home()
dest = Path(os.environ.get("CODEX_HOME", home / ".codex")) / "skills"
rev = "ed1250820a5838b150a94488a8ecde50a0bdf009"
packages = {
    "zhihu": (
        "https://developer-cdn.zhihu.com/zhihu-cli/releases/stable/skill/0.8.1/zhihu-cli-skill-0.8.1.zip",
        "a7dafb1879b4b2c43659308f541d8f675df447d6721bed144c67ff28bdba27fc",
        "",
        ["zhihu"],
    ),
    "feishu": (
        "https://codeload.github.com/larksuite/cli/zip/" + rev,
        "49cb2797afba7fdcb5e252cc0432ab431764dc68d1b6165804f4010fffa512ed",
        "cli-" + rev + "/skills/",
        ["lark-shared", "lark-drive"],
    ),
}


def find(name):
    for d in [dest, home / ".agents/skills"]:
        if (d / name / "SKILL.md").is_file():
            return d / name


def install(provider):
    url, sha, prefix, names = packages[provider]
    missing = [n for n in names if not find(n)]
    if not missing:
        return
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as td:
        tmp = Path(td)
        archive = tmp / "official.zip"
        with urlopen(url, timeout=45) as src:
            archive.write_bytes(src.read(24 * 1024 * 1024))
        if hashlib.sha256(archive.read_bytes()).hexdigest() != sha:
            raise ValueError("SHA256 校验失败，未安装")
        with zipfile.ZipFile(archive) as z:
            for n in missing:
                for f in z.infolist():
                    if f.is_dir() or not f.filename.startswith(prefix + n + "/"):
                        continue
                    rel = Path(f.filename[len(prefix) :])
                    if (
                        ".." in rel.parts
                        or "\\" in f.filename
                        or stat.S_ISLNK(f.external_attr >> 16)
                    ):
                        raise ValueError("不安全的归档")
                    target = tmp / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(z.read(f))
                    if target.suffix == ".sh":
                        target.chmod(0o755)
                if (
                    not (tmp / n / "SKILL.md").is_file()
                    or (dest / n).exists()
                    or (dest / n).is_symlink()
                ):
                    raise ValueError("目录冲突或包结构改变")
            for n in missing:
                (tmp / n).rename(dest / n)
                print("已安装", n)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--install", nargs="+", choices=list(packages))
    a = p.parse_args()
    failed = False
    for k in a.install or []:
        try:
            install(k)
        except Exception as e:
            print(k, "安装失败", type(e).__name__, str(e)[:110])
            failed = True
    for name in ["zhihu", "lark-shared", "lark-drive"]:
        print(name, find(name) or "缺少 Skill")
    for k, f in [
        (
            "知乎",
            Path(
                os.getenv(
                    "ZHIHU_CLI",
                    home / "Library/Application Support/zhihu-cli/current/zhihu-cli",
                )
            ),
        ),
        ("飞书", Path(shutil.which("lark-cli") or home / ".local/bin/lark-cli")),
    ]:
        print(
            k,
            f
            if f.is_file() and os.access(f, os.X_OK)
            else "未定位 CLI，请通过官方初始化确认",
        )
    for name in ["NOTION_TOKEN", "FLOMO_MCP_TOKEN"]:
        print(name, "已设置，需试读" if os.getenv(name) else "未设置，可用宿主连接器")
    sys.exit(int(failed))


if __name__ == "__main__":
    main()
