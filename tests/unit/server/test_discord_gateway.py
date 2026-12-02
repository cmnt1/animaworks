# AnimaWorks - Digital Anima Framework
# Copyright (C) 2026 AnimaWorks Authors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for Discord gateway routing logic."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.config.schemas import ExternalMessagingChannelConfig, SystemAgentConfig
from server.gateways import discord_gateway
from server.gateways.discord_gateway import (
    DiscordGatewayManager,
    _build_discord_annotation,
    _is_duplicate_id,
)

# ── _build_discord_annotation ────────────────────────────


class TestBuildDiscordAnnotation:
    def test_dm(self):
        result = _build_discord_annotation(is_dm=True, has_mention=False)
        assert "[discord:DM]" in result

    def test_channel_with_mention(self):
        result = _build_discord_annotation(is_dm=False, has_mention=True)
        assert "メンションされています" in result

    def test_channel_without_mention(self):
        result = _build_discord_annotation(is_dm=False, has_mention=False)
        assert "直接メンションはありません" in result


# ── _is_duplicate_id ─────────────────────────────────────


class TestIsDuplicateId:
    def test_first_call_not_duplicate(self):
        assert _is_duplicate_id("unique_test_id_001") is False

    def test_second_call_is_duplicate(self):
        _is_duplicate_id("unique_test_id_002")
        assert _is_duplicate_id("unique_test_id_002") is True


# ── DiscordGatewayManager routing ────────────────────────


class TestDiscordGatewayManagerRouting:
    @pytest.fixture
    def _mock_config(self, monkeypatch):
        """Provide a mock config for routing tests — must be applied before manager."""
        mock_cfg = MagicMock()
        mock_cfg.animas = {
            "sakura": MagicMock(aliases=["さくら"]),
            "kotoha": MagicMock(aliases=[]),
        }
        mock_cfg.external_messaging.discord.channel_members = {
            "ch1": ["sakura", "kotoha"],
            "ch2": ["kotoha"],
            "dm-sakura": ["sakura"],
        }
        mock_cfg.external_messaging.discord.default_anima = "sakura"
        mock_cfg.external_messaging.discord.board_mapping = {}

        monkeypatch.setattr(
            "server.gateways.discord_gateway.load_config",
            lambda: mock_cfg,
        )
        return mock_cfg

    @pytest.fixture
    def manager(self, _mock_config) -> DiscordGatewayManager:
        mgr = DiscordGatewayManager()
        mgr._build_anima_patterns()
        return mgr

    def test_detect_anima_by_name_in_text(self, manager: DiscordGatewayManager, _mock_config):
        discord_cfg = _mock_config.external_messaging.discord
        result = manager._detect_target_anima("sakuraに聞いて", "ch1", discord_cfg)
        assert result == "sakura"

    def test_detect_anima_by_japanese_alias(self, manager: DiscordGatewayManager, _mock_config):
        discord_cfg = _mock_config.external_messaging.discord
        result = manager._detect_target_anima("今日はさくらに連絡", "ch1", discord_cfg)
        assert result == "sakura"

    def test_detect_anima_single_member_channel(self, manager: DiscordGatewayManager, _mock_config):
        discord_cfg = _mock_config.external_messaging.discord
        result = manager._detect_target_anima("何か教えて", "dm-sakura", discord_cfg)
        assert result == "sakura"

    def test_detect_anima_no_match(self, manager: DiscordGatewayManager, _mock_config):
        discord_cfg = _mock_config.external_messaging.discord
        result = manager._detect_target_anima("こんにちは", "ch1", discord_cfg)
        assert result is None

    def test_is_anima_in_channel_member(self, _mock_config):
        discord_cfg = _mock_config.external_messaging.discord
        assert DiscordGatewayManager._is_anima_in_channel("sakura", "ch1", discord_cfg) is True

    def test_is_anima_not_in_channel(self, _mock_config):
        discord_cfg = _mock_config.external_messaging.discord
        assert DiscordGatewayManager._is_anima_in_channel("sakura", "ch2", discord_cfg) is False

    def test_is_anima_in_channel_no_config(self, _mock_config):
        """No membership config → allow all."""
        discord_cfg = _mock_config.external_messaging.discord
        assert DiscordGatewayManager._is_anima_in_channel("sakura", "unknown_ch", discord_cfg) is True

    def test_anima_name_regex_case_insensitive(self, manager: DiscordGatewayManager, _mock_config):
        discord_cfg = _mock_config.external_messaging.discord
        result = manager._detect_target_anima("Sakuraに聞いて", "ch1", discord_cfg)
        assert result == "sakura"


class TestDiscordHumanTimeline:
    @pytest.mark.asyncio
    async def test_discord_message_records_human(self, tmp_path, monkeypatch):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        from server.gateways.discord_gateway import DiscordGatewayManager

        discord_cfg = MagicMock(channel_members={"dm-sakura": ["sakura"]}, board_mapping={}, default_anima="sakura")
        cfg = MagicMock()
        cfg.external_messaging.discord = discord_cfg
        monkeypatch.setattr("server.gateways.discord_gateway.load_config", lambda: cfg)
        monkeypatch.setattr("server.gateways.discord_gateway.get_data_dir", lambda: tmp_path)
        (tmp_path / "animas" / "sakura").mkdir(parents=True)

        mgr = DiscordGatewayManager()
        mgr._bot_user_id = "BOT"
        mgr._known_anima_names = set()
        mgr._anima_name_re = None
        message = SimpleNamespace(
            id="discord-msg-1",
            content="hello from discord",
            webhook_id=None,
            guild=None,
            mentions=[],
            reference=None,
            author=SimpleNamespace(id="D_ALICE", display_name="Alice", name="Alice", bot=False),
            channel=SimpleNamespace(id="dm-sakura", name="dm-sakura"),
        )

        with (
            patch("server.gateways.discord_gateway.Messenger") as messenger_cls,
            patch("core.hub.timeline_human.resolve_person", return_value="alice"),
            patch("core.hub.timeline_human.record_human") as record_human,
        ):
            messenger_cls.return_value.receive_external.return_value = SimpleNamespace(id="inbox-1")
            await mgr._handle_message(message)

        record_human.assert_called_once_with(
            person="alice",
            anima="sakura",
            text="hello from discord",
            via="discord",
            ref="inbox-1",
        )


class TestExternalDiscordAddresses:
    channel_id = 1001
    thread_id = 1002
    request_id = 2001
    reply_id = 2002
    bot_id = 3001
    owner_id = 3002
    gateway_id = 123

    @pytest.fixture
    def routing(self, tmp_path, monkeypatch):
        board_id = str(self.channel_id)
        config = ExternalMessagingChannelConfig(
            channel_members={board_id: ["sakura", "sora", "mira"]},
            board_mapping={board_id: "administration"},
            default_anima="mira",
            suppress_channel_fallback_for=[str(self.bot_id)],
        )
        cfg = SimpleNamespace(
            external_messaging=SimpleNamespace(discord=config),
            animas={name: SimpleNamespace(aliases=[]) for name in ("sakura", "sora", "mira")},
        )
        monkeypatch.setattr(discord_gateway, "load_config", lambda: cfg)
        monkeypatch.setattr(discord_gateway, "get_data_dir", lambda: tmp_path)
        monkeypatch.setattr(discord_gateway, "get_shared_dir", lambda: tmp_path)
        monkeypatch.setattr(discord_gateway, "_is_duplicate_id", lambda _: False)
        monkeypatch.setattr(DiscordGatewayManager, "_is_anima_in_channel", staticmethod(lambda *args: True))
        monkeypatch.setattr(
            "core.messaging.discord_webhooks.get_webhook_manager",
            lambda: SimpleNamespace(
                lookup_thread_anima=lambda _: None,
            ),
        )
        monkeypatch.setattr(discord_gateway.debate_threads, "load_entry", lambda _: None)
        inbox = MagicMock()
        inbox.return_value.receive_external.return_value = None
        board = MagicMock()
        monkeypatch.setattr(discord_gateway, "Messenger", inbox)
        monkeypatch.setattr(discord_gateway, "_route_to_board", board)
        for name in cfg.animas:
            (tmp_path / "animas" / name).mkdir(parents=True)

        manager = DiscordGatewayManager()
        manager._bot_user_id = self.gateway_id
        manager._build_anima_patterns()
        return SimpleNamespace(manager=manager, config=config, inbox=inbox, board=board)

    @staticmethod
    def user(user_id, name, *, bot=False):
        return SimpleNamespace(id=user_id, display_name=name, name=name, bot=bot)

    def events(self, in_thread):
        channel = SimpleNamespace(
            id=self.thread_id if in_thread else self.channel_id,
            parent_id=self.channel_id if in_thread else None,
            name="arithmetic" if in_thread else "administration",
        )
        bot = self.user(self.bot_id, "External assistant", bot=True)
        request = SimpleNamespace(
            id=self.request_id,
            type=0,
            content=f"<@{self.bot_id}> 2+3",
            mentions=[bot],
            author=self.user(self.owner_id, "Owner"),
            webhook_id=None,
            guild=object(),
            channel=channel,
            reference=None,
        )
        reply = SimpleNamespace(
            id=self.reply_id,
            type=19,
            content="5",
            mentions=[],
            author=bot,
            webhook_id=None,
            guild=request.guild,
            channel=channel,
            reference=SimpleNamespace(message_id=request.id, channel_id=channel.id, resolved=request),
        )
        channel.fetch_message = AsyncMock(return_value=request)
        return request, reply

    @pytest.mark.asyncio
    @pytest.mark.parametrize("in_thread", [False, True], ids=["channel", "public-thread"])
    @pytest.mark.parametrize("fallback", ["lead", "single-member", "first-member", "server-default"])
    async def test_request_and_native_reply_replay(self, routing, in_thread, fallback):
        channel_id = str(self.channel_id)
        if fallback == "lead":
            routing.config.anima_mapping[channel_id] = "sakura"
        elif fallback == "single-member":
            routing.config.channel_members[channel_id] = ["sakura"]
        elif fallback == "server-default":
            routing.config.channel_members = {}
        request, reply = self.events(in_thread)
        if in_thread:
            reply.reference.resolved = None

        await routing.manager._handle_message(request)
        await routing.manager._handle_message(reply)

        routing.inbox.assert_not_called()
        assert [call.kwargs["message_id"] for call in routing.board.call_args_list] == [
            str(self.request_id),
            str(self.reply_id),
        ]
        assert [call.kwargs["external_kind"] for call in routing.board.call_args_list] == ["user", "bot"]
        assert all(
            call.args[0] == channel_id and call.kwargs["source"] == "discord" for call in routing.board.call_args_list
        )
        assert reply.channel.fetch_message.await_count == int(in_thread)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("in_thread", [False, True], ids=["channel", "thread"])
    @pytest.mark.parametrize("side", ["request", "reply"])
    @pytest.mark.parametrize("explicit", ["anima-text", "anima-mention", "gateway-mention"])
    async def test_explicit_anima_addresses_are_respected(self, routing, in_thread, side, explicit):
        request, reply = self.events(in_thread)
        message = request if side == "request" else reply
        if explicit == "anima-text":
            message.content += " sora"
            expected = "sora"
        elif explicit == "anima-mention":
            message.content += " <@456>"
            message.mentions.append(self.user(456, "sora"))
            expected = "sora"
        else:
            message.content += f" <@{self.gateway_id}>"
            message.mentions.append(self.user(self.gateway_id, "Gateway", bot=True))
            expected = "mira"

        await routing.manager._handle_message(message)

        assert routing.inbox.call_args.args[1] == expected
        assert routing.inbox.return_value.receive_external.call_args.kwargs["external_thread_ts"] == (
            str(self.thread_id) if in_thread else ""
        )
        routing.board.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "case",
        [
            "plain",
            "reply-ping",
            "raw-token-only",
            "other-author",
            "other-parent",
            "other-channel",
            "non-reply",
            "bot-announcement",
            "other-notification",
            "unresolved-parent",
            "disabled",
            "dm",
        ],
    )
    async def test_unrelated_messages_keep_their_routing(self, routing, case):
        request, reply = self.events(False)
        message = reply
        if case in {"plain", "reply-ping", "raw-token-only", "disabled", "dm"}:
            message = request
        if case == "plain":
            request.content = "hello"
            request.mentions = []
        elif case == "reply-ping":
            request.content = "hello"
        elif case == "raw-token-only":
            request.mentions = []
        elif case == "other-author":
            reply.author = self.user(321, "Other bot", bot=True)
        elif case == "other-parent":
            request.content = "hello"
        elif case == "other-channel":
            reply.reference.channel_id = self.thread_id
        elif case == "non-reply":
            reply.type = 0
        elif case in {"bot-announcement", "other-notification"}:
            reply.reference = None
            if case == "other-notification":
                reply.author = self.user(321, "Other bot", bot=True)
        elif case == "unresolved-parent":
            reply.reference.resolved = None
            reply.channel.fetch_message.side_effect = LookupError
        elif case == "disabled":
            routing.config.suppress_channel_fallback_for = []
        elif case == "dm":
            request.guild = None
            routing.config.channel_members[str(self.channel_id)] = ["sakura"]

        await routing.manager._handle_message(message)

        assert routing.inbox.call_args.args[1] == "sakura"
        routing.board.assert_called_once()

    @pytest.mark.asyncio
    async def test_account_display_name_is_not_an_anima_address(self, routing):
        request, _ = self.events(False)
        request.mentions[0].display_name = "sakura"
        await routing.manager._handle_message(request)
        routing.inbox.assert_not_called()
        assert "@sakura" in routing.board.call_args.args[1]

    @pytest.mark.asyncio
    async def test_anima_reply_mapping_still_takes_precedence(self, routing, monkeypatch):
        request, reply = self.events(True)
        request.reference = SimpleNamespace(
            message_id=reply.id,
            channel_id=reply.channel.id,
            resolved=reply,
        )
        monkeypatch.setattr(
            "core.messaging.discord_webhooks.get_webhook_manager",
            lambda: SimpleNamespace(
                lookup_thread_anima=lambda _: "sora",
            ),
        )
        await routing.manager._handle_message(request)
        assert routing.inbox.call_args.args[1] == "sora"

    @pytest.mark.asyncio
    async def test_existing_system_agent_keeps_board_only_routing(self, routing):
        _, message = self.events(False)
        message.author = self.user(321, "Other bot", bot=True)
        message.reference = None
        message.content = "sakura notification"
        routing.config.system_agents["321"] = SystemAgentConfig(name="Notifier")
        await routing.manager._handle_message(message)
        routing.inbox.assert_not_called()
        assert routing.board.call_args.args[2] == "Notifier"
        assert routing.board.call_args.kwargs["source"] == "system_agent"

    @pytest.mark.asyncio
    async def test_debate_thread_only_delivers_to_explicitly_named_participant(self, routing, monkeypatch):
        request, reply = self.events(True)
        reply.content = "sora"
        debate = {"participants": ["sakura", "sora", "mira"]}
        monkeypatch.setattr(discord_gateway.debate_threads, "load_entry", lambda _: debate)
        monkeypatch.setattr(discord_gateway.debate_threads, "append_to_record", MagicMock())
        start_turn = MagicMock()
        monkeypatch.setattr(discord_gateway.debate_threads, "start_human_turn", start_turn)
        monkeypatch.setattr(discord_gateway.debate_threads, "recent_history", AsyncMock(return_value=[]))
        deliver = MagicMock()
        monkeypatch.setattr(routing.manager, "_deliver_debate", deliver)

        await routing.manager._handle_message(request)
        start_turn.assert_not_called()
        deliver.assert_not_called()
        await routing.manager._handle_message(reply)
        deliver.assert_called_once()
        assert deliver.call_args.args[1] == [("sora", True)]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("source_kind", ["excluded-reply", "external-mention", "ordinary-reply", "no-source"])
    @pytest.mark.parametrize("inline_reference", [False, True])
    async def test_public_thread_notices_follow_excluded_source(self, routing, source_kind, inline_reference):
        routing.config.require_own_message_for_reply_fallback = ["sakura"]
        original, anchor = self.events(False)
        parent = anchor.channel
        if source_kind == "external-mention":
            anchor = original
        elif source_kind == "ordinary-reply":
            original.content = "hello"
            original.mentions = []
        anchor.reference = (
            SimpleNamespace(message_id=original.id, channel_id=parent.id, resolved=None)
            if anchor is not original
            else None
        )

        async def fetch_parent_message(message_id):
            if message_id == anchor.id and source_kind != "no-source":
                return anchor
            if message_id == original.id:
                return original
            raise LookupError

        parent.fetch_message = AsyncMock(side_effect=fetch_parent_message)
        thread = SimpleNamespace(
            id=anchor.id,
            parent_id=parent.id,
            parent=parent,
            name="arithmetic",
            fetch_message=AsyncMock(side_effect=LookupError),
        )
        created = SimpleNamespace(
            id=2003,
            type=SimpleNamespace(value=18),
            author=original.author,
            guild=original.guild,
            webhook_id=None,
            content="arithmetic",
            mentions=[],
            channel=parent,
            reference=SimpleNamespace(message_id=None, channel_id=thread.id),
        )
        starter = SimpleNamespace(
            id=2004,
            type=SimpleNamespace(value=21),
            author=original.author,
            guild=original.guild,
            webhook_id=None,
            content="",
            mentions=[],
            channel=thread,
            reference=SimpleNamespace(
                message_id=anchor.id,
                channel_id=parent.id,
                resolved=(
                    SimpleNamespace(**{**vars(anchor), "channel": thread})
                    if inline_reference and source_kind != "no-source"
                    else None
                ),
            ),
        )
        request, reply = self.events(True)
        request.id = 2005
        request.channel = thread
        reply.id = 2006
        reply.channel = thread
        reply.content = "11"
        reply.reference = SimpleNamespace(message_id=request.id, channel_id=thread.id, resolved=request)

        events = [created, starter, request, reply]
        for event in events:
            await routing.manager._handle_message(event)

        expected = ["sakura", "sakura"] if source_kind in {"ordinary-reply", "no-source"} else []
        assert [call.args[1] for call in routing.inbox.call_args_list] == expected
        assert [call.kwargs["message_id"] for call in routing.board.call_args_list] == [
            str(event.id) for event in events
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("in_thread", [False, True], ids=["channel", "thread"])
    @pytest.mark.parametrize(
        ("case", "expected"),
        [
            ("botkun", []),
            ("another-human", []),
            ("deleted-reference", []),
            ("missing-reference", []),
            ("own-reply-map", ["sakura"]),
            ("own-channel-webhook", ["sakura"]),
            ("unverified-webhook", []),
            ("other-anima-map", ["sora"]),
            ("other-anima-webhook", ["sora"]),
            ("named-sakura", ["sakura"]),
            ("gateway-mention", ["sakura"]),
            ("gateway-reply-ping-only", []),
            ("plain", ["sakura"]),
            ("normal-other-anima-fallback", ["sora"]),
            ("named-external-account", []),
        ],
    )
    async def test_sakura_only_receives_verified_or_explicit_native_replies(
        self, routing, monkeypatch, in_thread, case, expected
    ):
        routing.config.require_own_message_for_reply_fallback = ["sakura"]
        routing.config.default_anima = "sakura"
        request, parent = self.events(in_thread)
        # Discord includes an implicit reply ping in the mentions list.
        parent.content = "previous message"
        request.type = SimpleNamespace(value=19)
        request.content = "Copied request text"
        request.mentions = [parent.author]
        request.reference = SimpleNamespace(message_id=parent.id, channel_id=request.channel.id, resolved=parent)
        request.channel.fetch_message = AsyncMock(return_value=parent)
        lookup = MagicMock(return_value=None)
        managed = MagicMock(side_effect=lambda channel, webhook: (channel, webhook) == (str(self.channel_id), "111"))
        monkeypatch.setattr(
            "core.messaging.discord_webhooks.get_webhook_manager",
            lambda: SimpleNamespace(lookup_thread_anima=lookup, is_managed_webhook=managed),
        )
        if case == "another-human":
            parent.author = self.user(444, "Another person")
        elif case == "deleted-reference":
            request.reference.resolved = SimpleNamespace(id=parent.id)
            request.channel.fetch_message.side_effect = LookupError
        elif case == "missing-reference":
            request.reference = None
        elif case == "own-reply-map":
            lookup.return_value = "sakura"
        elif case == "other-anima-map":
            lookup.return_value = "sora"
        elif case in {"own-channel-webhook", "unverified-webhook", "other-anima-webhook"}:
            name = "sora" if case == "other-anima-webhook" else "sakura"
            parent.author = self.user(111, name, bot=True)
            parent.webhook_id = 111 if case == "own-channel-webhook" else 999
            if case == "unverified-webhook":
                # Reject the unverified Sakura route without forwarding it
                # to the channel's Sora fallback.
                routing.config.channel_members[str(self.channel_id)] = ["sora", "sakura"]
        elif case == "named-sakura":
            request.content = "sakura please check"
        elif case in {"gateway-mention", "gateway-reply-ping-only"}:
            request.mentions = [self.user(self.gateway_id, "Gateway", bot=True)]
            if case == "gateway-mention":
                request.content = f"<@{self.gateway_id}> please check"
        elif case == "plain":
            request.type = 0
            request.reference = None
        elif case == "normal-other-anima-fallback":
            routing.config.channel_members[str(self.channel_id)] = ["sora", "sakura"]
        elif case == "named-external-account":
            request.content = f"<@{self.bot_id}> please check"

        await routing.manager._handle_message(request)

        assert [call.args[1] for call in routing.inbox.call_args_list] == expected
        routing.board.assert_called_once()
        assert routing.board.call_args.kwargs["message_id"] == str(request.id)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("fallback", ["channel-map", "one-member", "server-default", "debate-participant"])
    async def test_all_implicit_sakura_reply_paths_are_restricted(self, routing, monkeypatch, fallback):
        routing.config.require_own_message_for_reply_fallback = ["sakura"]
        routing.config.default_anima = "sakura"
        request, parent = self.events(fallback == "debate-participant")
        request.type = 19
        request.content = "Follow up"
        request.mentions = []
        request.reference = SimpleNamespace(message_id=parent.id, channel_id=parent.channel.id, resolved=parent)
        channel_id = str(self.channel_id)
        if fallback == "channel-map":
            routing.config.anima_mapping[channel_id] = "sakura"
        elif fallback == "one-member":
            routing.config.channel_members[channel_id] = ["sakura"]
        elif fallback == "server-default":
            routing.config.channel_members.clear()
        else:
            debate = {"participants": ["sakura", "sora"]}
            monkeypatch.setattr(discord_gateway.debate_threads, "load_entry", lambda _: debate)
            monkeypatch.setattr(discord_gateway.debate_threads, "append_to_record", MagicMock())
            monkeypatch.setattr(discord_gateway.debate_threads, "start_human_turn", MagicMock())
            monkeypatch.setattr(discord_gateway.debate_threads, "recent_history", AsyncMock(return_value=[]))
            deliver = MagicMock()
            monkeypatch.setattr(routing.manager, "_deliver_debate", deliver)

        await routing.manager._handle_message(request)

        routing.inbox.assert_not_called()
        routing.board.assert_called_once()
        if fallback == "debate-participant":
            assert deliver.call_args.args[1] == [("sora", False)]
