"""Discord lifecycle, read-only preflight and the two independent update loops."""

import asyncio
from collections.abc import Callable
import json
from pathlib import Path

import aiohttp
import discord

from config import ROOT, Settings, UserError
from modules.embeds import log_embed, status_embed
from modules.logs import LogTail
from modules.status import ServerStatus, probe, system_stats


def explain_error(exc: Exception) -> str:
    if isinstance(exc, discord.LoginFailure):
        return "Discord 登录失败，请核对机器人 Token。"
    if isinstance(exc, discord.NotFound):
        return "未找到 Discord 频道或服务器，请核对 ID 并确认机器人已受邀加入。"
    if isinstance(exc, discord.Forbidden):
        return "Discord 拒绝访问，请检查机器人的频道权限。"
    if isinstance(exc, discord.InvalidData):
        return "频道与 Discord 服务器不匹配，请核对 ID。"
    if isinstance(exc, discord.HTTPException):
        return f"Discord 请求失败（HTTP {exc.status}），请稍后重试。"
    if isinstance(exc, (PermissionError, FileNotFoundError)):
        return "无法访问本地文件，请检查目录和读写权限。"
    if isinstance(exc, (TimeoutError, OSError, aiohttp.ClientError, discord.ConnectionClosed)):
        return "连接失败或超时，请检查网络和 Discord 可用性。"
    if isinstance(exc, UserError):
        return str(exc)
    return f"执行失败（{type(exc).__name__}），请检查配置后重试。"


class ChannelError(UserError):
    """Validation messages generated locally, safe to display."""


async def resolve_channels(client: discord.Client, cfg: Settings):
    guild_id = cfg.guild_id
    if not guild_id:
        channel = await client.fetch_channel(cfg.status_channel)
        if not isinstance(channel, discord.TextChannel):
            raise ChannelError("请使用 Discord 服务器中的文字频道。")
        guild_id = channel.guild.id
    guild = await client.fetch_guild(guild_id)
    member = await guild.fetch_member(client.user.id)

    async def resolve(channel_id, status):
        title = "状态频道" if status else "日志频道"
        channel = await guild.fetch_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            raise ChannelError(f"{title}必须是文字频道。")
        permissions = channel.permissions_for(member)
        needs = [("view_channel", "查看频道"), ("send_messages", "发送消息"), ("embed_links", "嵌入链接")]
        if status:
            needs.append(("read_message_history", "读取历史消息"))
        missing = [name for key, name in needs if not getattr(permissions, key)]
        if missing:
            raise ChannelError(f"{title}缺少权限，请允许" + "、".join(missing) + "。")
        return channel

    status = await resolve(cfg.status_channel, True)
    logs = await resolve(cfg.log_channel, False) if cfg.log_channel else None
    return status, logs


async def check_discord(settings: Settings, token: str) -> str:
    async with discord.Client(intents=discord.Intents.none()) as client:
        await client.login(token)
        status, logs = await resolve_channels(client, settings)
        suffix = f"、#{logs.name}" if logs else ""
        return f"已验证 {client.user}，频道 #{status.name}{suffix} 权限正常。"


class StatusMessage:
    def __init__(self, root: Path, channel, bot_id: int):
        self.channel = channel
        self.bot_id = bot_id
        self.path = root / "data" / f"status_{bot_id}_{channel.id}.json"
        self.message = None

    async def _restore(self):
        try:
            info = json.loads(self.path.read_text(encoding="utf-8"))
            message_id = int(info["message_id"])
        except (FileNotFoundError, ValueError, TypeError, KeyError):
            return None
        try:
            message = await self.channel.fetch_message(message_id)
        except discord.NotFound:
            return None
        return message if message.author.id == self.bot_id else None

    async def publish(self, embed: discord.Embed):
        if self.message is None:
            self.message = await self._restore()
        if self.message is not None:
            try:
                await self.message.edit(embed=embed)
                return
            except discord.NotFound:
                self.message = None
        self.message = await self.channel.send(embed=embed)
        self.path.parent.mkdir(exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps({"message_id": self.message.id}), encoding="utf-8")
        temp.replace(self.path)


class MonitorClient(discord.Client):
    def __init__(self, settings: Settings, report: Callable[[str], None],
                 snapshot: Callable[[ServerStatus], None], root: Path = ROOT):
        super().__init__(intents=discord.Intents(guilds=True), allowed_mentions=discord.AllowedMentions.none())
        self.cfg = settings
        self.report = report
        self.snapshot = snapshot
        self.root = root
        self.pending_logs = []

    async def start(self, token: str, *, reconnect: bool = True):
        await self.login(token)
        status, logs = await resolve_channels(self, self.cfg)
        message = StatusMessage(self.root, status, self.user.id)
        workers = [asyncio.create_task(self._periodic(lambda: self._update(message), self.cfg.update_interval))]
        if logs:
            path = Path(self.cfg.minecraft_path) / "logs" / "latest.log"
            tail = LogTail(path, self.cfg.forward_chat)
            if not path.is_file():
                self.report("正在等待 logs/latest.log 出现，状态监控仍可使用。")
            workers.append(asyncio.create_task(self._periodic(lambda: self._logs(logs, tail), 2)))
        try:
            await self.connect(reconnect=reconnect)
        finally:
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    async def on_ready(self):
        self.report(f"Discord 已连接，当前机器人为 {self.user}。")

    async def on_disconnect(self):
        if not self.is_closed():
            self.report("Discord 连接中断，正在尝试恢复。")

    async def on_resumed(self):
        self.report("Discord 连接已恢复。")

    async def _periodic(self, operation, interval):
        backoff = 0
        while True:
            await self.wait_until_ready()
            try:
                await operation()
                if backoff:
                    self.report("监控任务已恢复。")
                backoff = 0
            except Exception as exc:
                backoff = min(120, max(10, backoff * 2, interval))
                self.report(f"{explain_error(exc)} 将在 {backoff} 秒后重试。")
            await asyncio.sleep(backoff or interval)

    async def _update(self, message):
        status = await probe(self.cfg.host, self.cfg.port)
        self.snapshot(status)
        stats = await asyncio.to_thread(system_stats) if self.cfg.show_system else None
        await message.publish(status_embed(self.cfg.server_name, status, stats))
        self.report("已更新 Discord 状态消息。" if status.online else "游戏服务器未响应，已更新 Discord 状态。")

    async def _logs(self, channel, tail):
        if not self.pending_logs:
            self.pending_logs = await asyncio.to_thread(tail.read_events)
        if self.pending_logs:
            await channel.send(embed=log_embed(self.cfg.server_name, self.pending_logs))
            self.report(f"已向日志频道推送 {len(self.pending_logs)} 条事件。")
            self.pending_logs = []
