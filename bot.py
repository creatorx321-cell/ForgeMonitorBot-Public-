"""Console entry point and shared bot lifecycle."""

import asyncio
import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QLockFile

from config import ROOT, Settings, UserError, load_settings, load_token, validate
from modules.client import MonitorClient, explain_error
from modules.status import ServerStatus


async def serve(
    settings: Settings,
    token: str,
    report: Callable[[str], None],
    snapshot: Callable[[ServerStatus], None],
    root: Path = ROOT,
) -> None:
    validate(settings, token)
    data = root / "data"
    data.mkdir(exist_ok=True)
    lock = QLockFile(str(data / "monitor.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if lock.error() == QLockFile.LockError.LockFailedError:
            raise UserError("本目录已有机器人在运行，请先停止原来的实例。")
        raise UserError("无法写入 data 目录，请把程序放到有写入权限的文件夹。")
    try:
        async with MonitorClient(settings, report, snapshot, root) as client:
            await client.start(token)
    finally:
        lock.unlock()


def main() -> int:
    try:
        cfg, token = load_settings(), load_token()
        validate(cfg, token)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        asyncio.run(serve(cfg, token, print, lambda status: None))
    except KeyboardInterrupt:
        print("监控已停止。")
    except Exception as exc:
        print(explain_error(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
