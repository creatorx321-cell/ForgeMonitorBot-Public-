from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from config import Settings
from modules.client import ChannelError, MonitorClient, StatusMessage, check_discord, explain_error, resolve_channels
from modules.embeds import status_embed
from modules.status import ServerStatus


def missing():
    return discord.NotFound(SimpleNamespace(status=404, reason="missing"), "missing")


class DiscordTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cfg = Settings(status_channel=123456789012345678, guild_id=223456789012345678)
        self.channel = MagicMock(spec=discord.TextChannel)
        self.channel.id = self.cfg.status_channel
        self.channel.name = "status"
        self.channel.permissions_for.return_value = discord.Permissions.all()
        self.channel.send = AsyncMock()
        self.channel.fetch_message = AsyncMock()
        self.guild = MagicMock()
        self.guild.fetch_member = AsyncMock()
        self.guild.fetch_channel = AsyncMock(return_value=self.channel)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    async def test_preflight_read_only(self):
        with patch("modules.client.discord.Client") as client:
            session = client.return_value.__aenter__.return_value
            session.login = AsyncMock()
            session.fetch_guild = AsyncMock(return_value=self.guild)
            result = await check_discord(self.cfg, "fake")
            self.assertIn("#status", result)
            self.channel.send.assert_not_awaited()
            self.channel.permissions_for.return_value = discord.Permissions.none()
            with self.assertRaisesRegex(ChannelError, "发送消息"):
                await resolve_channels(session, self.cfg)

    async def test_persist_edit_recreate_and_change_bot(self):
        msg = AsyncMock()
        msg.id = 7123
        msg.author.id = 123
        self.channel.send.return_value = msg
        self.channel.fetch_message.return_value = msg
        first = StatusMessage(self.root, self.channel, 123)
        embed = status_embed("Demo", ServerStatus(False), None)
        await first.publish(embed)
        restarted = StatusMessage(self.root, self.channel, 123)
        await restarted.publish(embed)
        msg.edit.assert_awaited_once()
        self.channel.send.assert_awaited_once()
        msg.edit.side_effect = missing()
        await restarted.publish(embed)
        self.assertEqual(self.channel.send.await_count, 2)
        self.channel.fetch_message.side_effect = missing()
        await StatusMessage(self.root, self.channel, 123).publish(embed)
        await StatusMessage(self.root, self.channel, 124).publish(embed)
        self.assertEqual(self.channel.send.await_count, 4)

    async def test_no_duplicate_on_transient_failure(self):
        self.channel.send.return_value.id = 456
        await StatusMessage(self.root, self.channel, 123).publish(discord.Embed())
        self.channel.fetch_message.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            await StatusMessage(self.root, self.channel, 123).publish(discord.Embed())
        self.channel.send.assert_awaited_once()

    async def test_log_retry_and_no_mentions(self):
        tail = MagicMock()
        tail.read_events.return_value = ["@everyone"]
        async with MonitorClient(self.cfg, lambda _: None, lambda _: None) as client:
            self.assertFalse(client.allowed_mentions.everyone)
            self.channel.send.side_effect = [TimeoutError, None]
            with self.assertRaises(TimeoutError):
                await client._logs(self.channel, tail)
            await client._logs(self.channel, tail)
            tail.read_events.assert_called_once()
            self.assertFalse(client.pending_logs)

    def test_private_details_excluded(self):
        for error in (ValueError("private"), discord.LoginFailure("private"), OSError("private")):
            self.assertNotIn("private", explain_error(error))
        card = status_embed("Demo", ServerStatus(False, error="private"), None)
        self.assertNotIn("private", str(card.to_dict()))
        self.assertNotIn("CPU", str(card.to_dict()))
