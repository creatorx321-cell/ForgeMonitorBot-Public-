import discord

from modules.status import ServerStatus


def status_embed(name: str, status: ServerStatus, stats: tuple[float, float] | None):
    card = discord.Embed(title=discord.utils.escape_markdown(name),
                         colour=0x2FBF93 if status.online else 0xDC765A,
                         timestamp=discord.utils.utcnow())
    card.add_field(name="服务器状态", value="🟢 在线" if status.online else "🟠 未响应")
    card.add_field(name="在线玩家", value=f"{status.players} / {status.capacity}" if status.online and status.capacity else "—")
    card.add_field(name="延迟", value=f"{status.latency_ms} ms" if status.online else "—")
    if status.online:
        card.add_field(name="游戏版本", value=discord.utils.escape_markdown(status.version) or "未知")
    if stats:
        card.add_field(name="本机 CPU", value=f"{stats[0]:.1f}%")
        card.add_field(name="本机内存", value=f"{stats[1]:.1f}%")
    card.set_footer(text="Forge Monitor  ·  上次检测")
    return card


def log_embed(name: str, events: list[str]):
    lines = [discord.utils.escape_markdown(event) for event in events]
    text = "\n".join(lines)
    if len(text) > 3400:
        text = text[:3390] + "\n…"
    return discord.Embed(title=discord.utils.escape_markdown(name) + "  ·  服务端日志",
                         colour=0x595ECC, timestamp=discord.utils.utcnow(), description=text)
