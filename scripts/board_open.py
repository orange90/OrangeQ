"""Request one local dashboard launch, respecting the host's browser policy."""

import os
import subprocess
import sys
from pathlib import Path


def open_board(target):
    if not target.is_file():
        raise SystemExit(f"尚未生成看板：{target}")
    guard = (
        Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
        / "browser-guard/open_brave.py"
    )
    if not guard.is_file():
        print(f"HOST_OPEN_REQUIRED 请由 Codex 按宿主浏览器规则立即打开：{target}")
        return
    try:
        subprocess.run(
            [sys.executable, str(guard), str(target)], check=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(
            f"Brave 打开失败，未切换浏览器。看板已保留：{target}（{exc}）"
        ) from None
    print(f"已向 Brave 发送打开请求：{target}")
