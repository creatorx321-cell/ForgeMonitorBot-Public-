"""Configuration shared by the standalone Windows app and the console bot."""

from dataclasses import asdict, dataclass
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

from dotenv import dotenv_values, set_key

ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


class UserError(ValueError):
    """Locally written messages safe for the desktop and console."""


@dataclass(frozen=True)
class Settings:
    guild_id: int = 0
    status_channel: int = 0
    log_channel: int = 0
    minecraft_path: str = ""
    host: str = "127.0.0.1"
    port: int = 25565
    update_interval: int = 30
    server_name: str = "Minecraft"
    show_system: bool = False
    forward_chat: bool = False


def validate_address(host: str, port: int) -> None:
    if not 1 <= port <= 65535:
        raise ValueError("游戏端口必须在 1 到 65535 之间。")
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_unspecified:
            return
    except ValueError:
        try:
            domain = host.rstrip(".").encode("idna").decode()
        except UnicodeError:
            domain = ""
        if len(domain) <= 253 and all(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", part)
                                      for part in domain.split(".")):
            return
    raise ValueError("请填写有效的 IP 或主机名，端口需单独填写。")


def detect_server(directory: Path) -> tuple[str, int]:
    try:
        content = (directory / "server.properties").read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        raise ValueError("请确认服务端目录中有可读取的 server.properties。") from None
    props = dict(re.findall(r"^[ \t]*(server-ip|server-port)[ \t]*[=:][ \t]*(.*)$", content, re.M))
    host = props.get("server-ip", "").strip().replace("\\:", ":").strip("[]")
    if host in ("", "0.0.0.0", "*"):
        host = "127.0.0.1"
    elif host in ("::", "0:0:0:0:0:0:0:0"):
        host = "::1"
    raw_port = props.get("server-port", "25565").strip()
    if not re.fullmatch("[0-9]{1,5}", raw_port):
        raise ValueError("server.properties 中的 server-port 无效。")
    port = int(raw_port)
    validate_address(host, port)
    return host, port


def _json_settings(root: Path) -> dict:
    path = root / "config.json"
    try:
        values = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(values, dict):
            raise ValueError
        return values
    except FileNotFoundError:
        return {}
    except ValueError:
        raise ValueError("无法解析 config.json，请备份后修复格式或将其移走，再重开程序。") from None


def load_settings(root: Path = ROOT) -> Settings:
    data = _json_settings(root)
    values = asdict(Settings())
    for key, default in values.items():
        value = data.get(key, default)
        if type(default) is int and isinstance(value, str) and re.fullmatch("[0-9]{1,20}", value):
            value = int(value)
        if type(value) is not type(default):
            raise ValueError(f"config.json 中 {key} 的类型不正确，请参考 config.example.json。")
        values[key] = value
    if values["minecraft_path"]:
        path = Path(values["minecraft_path"])
        if not path.is_absolute():
            path = root / path
            values["minecraft_path"] = str(path)
        if "host" not in data or "port" not in data:
            try:
                host, port = detect_server(path)
            except ValueError:
                pass  # Old profiles may reference a removed or moved directory.
            else:
                values["host"] = data.get("host", host)
                if "port" not in data:
                    values["port"] = port
    return Settings(**values)


def load_token(root: Path = ROOT) -> str:
    try:
        local = dotenv_values(root / ".env", interpolate=False, encoding="utf-8-sig")
    except UnicodeError:
        raise ValueError(".env 必须使用 UTF-8 编码。") from None
    return (local.get("DISCORD_TOKEN") or os.environ.get("DISCORD_TOKEN", "")).strip()


def validate(settings: Settings, token: str, *, check_path: bool = True) -> None:
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,512}", token):
        raise ValueError("请粘贴 Discord 机器人的 Token，不要包含空格或 Bot 前缀。")
    if not settings.status_channel:
        raise ValueError("请填写状态频道 ID。")
    for name, value in (("状态频道", settings.status_channel), ("日志频道", settings.log_channel),
                        ("Discord 服务器", settings.guild_id)):
        if value and not 10**14 <= value < 2**64:
            raise ValueError(f"{name} ID 无效，请在 Discord 中复制完整的数字 ID。")
    if not 10 <= settings.update_interval <= 3600:
        raise ValueError("状态刷新间隔请设置为 10 至 3600 秒。")
    if not settings.server_name.strip() or len(settings.server_name) > 100:
        raise ValueError("服务器名称请填写 1 至 100 个字符。")
    validate_address(settings.host, settings.port)
    if settings.log_channel and check_path:
        if not settings.minecraft_path or not Path(settings.minecraft_path).is_dir():
            raise ValueError("请先选择服务端目录。只需要状态消息时，请清空日志频道 ID。")


def save_settings(settings: Settings, token: str, root: Path = ROOT) -> None:
    validate(settings, token)
    current = _json_settings(root)
    current.update(asdict(settings))
    for key in tuple(current):
        if key.lower() in ("token", "discord_token"):
            del current[key]
    with NamedTemporaryFile("w", encoding="utf-8", dir=root, suffix=".tmp", delete=False) as f:
        temp = Path(f.name)
    try:
        temp.write_text(json.dumps(current, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")
        env = root / ".env"
        if dotenv_values(env, interpolate=False, encoding="utf-8-sig").get("DISCORD_TOKEN") != token:
            encoding = "utf-8-sig" if env.exists() and env.read_bytes().startswith(b"\xef\xbb\xbf") else "utf-8"
            set_key(str(env), "DISCORD_TOKEN", token, quote_mode="never", encoding=encoding)
        temp.replace(root / "config.json")
    finally:
        temp.unlink(missing_ok=True)
