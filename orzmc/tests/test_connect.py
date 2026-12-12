"""Client connect target (`-s/--server`) — 契约 B12 的纯函数用例。

规范在父仓库 `docs/spec/behavior.md` B12;Swift 侧对应行为由同一批
`client-plan/connect-*` 黄金样例约束。
"""

from __future__ import annotations

import pytest

from orzmc.domain.connect import (
    CONNECT_MODES,
    ConnectError,
    ConnectTarget,
    ConnectUnsupported,
    connect_args,
    mode_notices,
    parse_target,
    resolve_mode,
)


class TestParseTarget:
    def test_host_only_defaults_to_25565(self) -> None:
        target = parse_target("example.com")
        assert target == ConnectTarget(requested="example.com", host="example.com", port=25565)
        # 端口总是显式输出(B12「地址归一」)
        assert target.address == "example.com:25565"

    def test_explicit_port(self) -> None:
        target = parse_target("example.com:25566")
        assert target.host == "example.com"
        assert target.port == 25566
        assert target.address == "example.com:25566"

    def test_ipv6_needs_brackets_and_gets_them_back(self) -> None:
        assert parse_target("[::1]").address == "[::1]:25565"
        target = parse_target("[2001:db8::1]:25566")
        assert target.host == "2001:db8::1"
        assert target.address == "[2001:db8::1]:25566"

    def test_srv_style_hostname_kept_verbatim(self) -> None:
        target = parse_target("mc.Example.COM:25565")
        assert target.host == "mc.Example.COM"
        assert target.address == "mc.Example.COM:25565"

    @pytest.mark.parametrize(
        ("text", "hint"),
        [
            ("", "不能为空"),
            ("   ", "不能为空"),
            ("exa mple.com", "空白"),
            ("minecraft://example.com", "协议前缀"),
            (":25565", "缺少主机名"),
            ("example.com:abc", "端口必须是整数"),
            ("example.com:0", "端口越界"),
            ("example.com:65536", "端口越界"),
            ("::1", "方括号"),
            ("[::1", "缺少 ']'"),
            ("[::1]x", "']' 之后"),
        ],
    )
    def test_invalid_targets_are_usage_errors(self, text: str, hint: str) -> None:
        with pytest.raises(ConnectError) as excinfo:
            parse_target(text)
        assert hint in str(excinfo.value)
        assert excinfo.value.code == "E_USAGE"


class TestResolveMode:
    @pytest.mark.parametrize(
        ("version", "mode", "reason"),
        [
            ("1.16.5", "legacy", "version<=1.19"),
            ("1.19.4", "legacy", "version<=1.19"),
            ("1.20", "quick-play", "version>=1.20"),
            ("1.20.4", "quick-play", "version>=1.20"),
            ("26.3", "quick-play", "version>=1.20"),
            ("26.4.1-rc-1", "quick-play", "version>=1.20"),
            ("1.20-pre1", "quick-play", "version>=1.20"),
            ("23w14a", "quick-play", "unknown-version"),
            (None, "quick-play", "unknown-version"),
        ],
    )
    def test_boundary_is_1_20(self, version: str | None, mode: str, reason: str) -> None:
        assert resolve_mode(version) == (mode, reason)

    def test_forced_override_wins(self) -> None:
        assert resolve_mode("1.20.4", "legacy") == ("legacy", "forced")
        assert resolve_mode("1.16.5", "quick-play") == ("quick-play", "forced")

    def test_unknown_override_is_usage_error(self) -> None:
        with pytest.raises(ConnectError) as excinfo:
            resolve_mode("1.20.4", "auto2")
        assert excinfo.value.code == "E_USAGE"
        assert "auto|quick-play|legacy" in str(excinfo.value)


class TestConnectArgs:
    def test_quick_play_uses_single_address_token(self) -> None:
        target = parse_target("example.com:25566")
        assert connect_args(target, "quick-play") == ["--quickPlayMultiplayer", "example.com:25566"]

    def test_quick_play_never_passes_quick_play_path(self) -> None:
        args = connect_args(parse_target("example.com"), "quick-play")
        assert "--quickPlayPath" not in args

    def test_legacy_splits_host_and_port(self) -> None:
        target = parse_target("example.com")
        assert connect_args(target, "legacy") == ["--server", "example.com", "--port", "25565"]

    def test_legacy_rejects_ipv6_explicitly(self) -> None:
        with pytest.raises(ConnectUnsupported) as excinfo:
            connect_args(parse_target("[::1]:25566"), "legacy")
        assert excinfo.value.code == "E_UNSUPPORTED"


class TestModeNotices:
    def test_no_notice_for_matching_family(self) -> None:
        mode, reason = resolve_mode("1.20.4")
        assert mode_notices(mode, reason, "1.20.4") == []
        mode, reason = resolve_mode("1.19.4")
        assert mode_notices(mode, reason, "1.19.4") == []

    def test_unknown_version_is_announced(self) -> None:
        mode, reason = resolve_mode("23w14a")
        notices = mode_notices(mode, reason, "23w14a")
        assert len(notices) == 1
        assert "--connect-mode legacy" in notices[0]

    @pytest.mark.parametrize(
        ("version", "override", "expect_ignored"),
        [
            ("1.20.4", "legacy", True),
            ("26.3", "legacy", True),
            ("1.19.4", "quick-play", True),
            ("1.19.4", "legacy", False),
            ("1.20.4", "quick-play", False),
        ],
    )
    def test_mismatched_override_warns_about_silent_ignore(
        self, version: str, override: str, expect_ignored: bool
    ) -> None:
        mode, reason = resolve_mode(version, override)
        notices = mode_notices(mode, reason, version)
        assert bool(notices) is expect_ignored
        if expect_ignored:
            assert "静默忽略" in notices[0]


def test_connect_modes_are_the_documented_set() -> None:
    assert CONNECT_MODES == ("auto", "quick-play", "legacy")
