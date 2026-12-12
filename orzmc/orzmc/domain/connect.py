"""Client connect target (`orzmc client -s`) — pure parsing & argument assembly.

契约见父仓库 `docs/spec/behavior.md` B12(语言无关;Swift 侧对应
`Game/Plan/ClientConnect.swift`)。全部为纯函数:不联网、不碰文件系统。

要点(都是实测结论,别凭直觉改):

- **参数族按版本分叉**:1.19.x 及以前只认 `--server <host>` + `--port <n>`;
  1.20 起(含 `26.x` 新编号)只认 `--quickPlayMultiplayer <host:port>`。
  官方 `Main` 调用了 `allowsUnrecognizedOptions()`,**传错族不会报错、只是静默忽略**
  (客户端停在主菜单),所以必须自己判定 + 在覆盖时告警。
- **不传 `--quickPlayPath`**:`QuickPlayLog.of(null)` 退化为 INACTIVE,该参数非必需;
  传了反而会在游戏目录里写日志文件。
- **quick play 族至多一个**:`Main` 对多个 quick play 选项直接抛
  `IllegalArgumentException("Only one quick play option can be specified")`(启动即崩)。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_PORT = 25565
QUICK_PLAY = "quick-play"
LEGACY = "legacy"
AUTO = "auto"
CONNECT_MODES = (AUTO, QUICK_PLAY, LEGACY)

# 版本 id → 参数族的分界点:1.20 起才有 quick play(1.19.4 仍用 server/port)。
_QUICK_PLAY_SINCE = (1, 20)
_VERSION_RE = re.compile(r"(\d+)\.(\d+)")


class ConnectError(ValueError):
    """直连参数非法;`code` 可直接作为 CLI 错误码(见 `cli-surface.md` §6.1)。"""

    code = "E_USAGE"


class ConnectUnsupported(ConnectError):
    """目标合法但该参数族不支持(例如 legacy 模式下的 IPv6 目标)。"""

    code = "E_UNSUPPORTED"


@dataclass(frozen=True)
class ConnectTarget:
    """归一化后的直连目标(`requested` 保留用户原样输入,便于回显/排查)。"""

    requested: str
    host: str
    port: int

    @property
    def address(self) -> str:
        """传给游戏的地址串:`host:port`;IPv6 走 `[host]:port`(Guava HostAndPort 语法)。"""
        return f"[{self.host}]:{self.port}" if ":" in self.host else f"{self.host}:{self.port}"


def parse_target(text: str) -> ConnectTarget:
    """解析 `host` / `host:port` / `[v6]` / `[v6]:port`(端口缺省 25565)。

    端口**总是**显式输出(`ConnectTarget.address` 一定带端口),所以「不写端口」与
    「写 25565」归一成同一个目标,便于断言与排查。
    """
    if not isinstance(text, str) or not text or any(ch.isspace() for ch in text):
        raise ConnectError("目标不能为空或包含空白(写法: host[:port])")
    if "://" in text:
        raise ConnectError("目标不要带协议前缀(只写 host[:port])")

    host, port_text = text, None
    if text.startswith("["):
        end = text.find("]")
        if end < 0:
            raise ConnectError("IPv6 目标缺少 ']'(写法: [::1]:25565)")
        host, rest = text[1:end], text[end + 1 :]
        if rest:
            if not rest.startswith(":"):
                raise ConnectError("']' 之后只能是 ':port'")
            port_text = rest[1:]
    elif text.count(":") == 1:
        host, port_text = text.split(":", 1)
    elif ":" in text:
        raise ConnectError("IPv6 目标必须加方括号(写法: [::1]:25565)")

    if not host:
        raise ConnectError("目标缺少主机名(写法: host[:port])")

    port = DEFAULT_PORT
    if port_text is not None:
        if not port_text.isdigit():
            raise ConnectError(f"端口必须是整数: {port_text!r}")
        port = int(port_text)
        if not 1 <= port <= 65535:
            raise ConnectError(f"端口越界(1-65535): {port}")
    return ConnectTarget(requested=text, host=host, port=port)


def resolve_mode(version: str | None, override: str = AUTO) -> tuple[str, str]:
    """选定参数族 → ``(mode, reason)``。

    `reason` 只是给人看的/给样例断言的依据,取值固定为
    `forced` / `version>=1.20` / `version<=1.19` / `unknown-version`。
    """
    if override not in CONNECT_MODES:
        raise ConnectError(f"未知的直连参数族: {override!r}(可选 {'|'.join(CONNECT_MODES)})")
    if override != AUTO:
        return override, "forced"
    match = _VERSION_RE.search(version or "")
    if match is None:
        # 快照式 id(如 23w14a):按现代版处理并提示,可用 --connect-mode 覆盖。
        return QUICK_PLAY, "unknown-version"
    major, minor = int(match.group(1)), int(match.group(2))
    if major >= 2 or (major, minor) >= _QUICK_PLAY_SINCE:
        return QUICK_PLAY, "version>=1.20"
    return LEGACY, "version<=1.19"


def mode_notices(mode: str, reason: str, version: str | None) -> list[str]:
    """需要写到 stderr 的提示(`B11` 不静默);无提示时返回空列表。"""
    if reason == "unknown-version":
        return [
            f"无法从版本 id {version!r} 判定直连参数族,已按 quick-play 处理;"
            "若客户端停在主菜单,用 --connect-mode legacy 重试"
        ]
    if reason == "forced":
        # 覆盖时按用户要求执行,但选错族会静默不生效 —— 必须说清楚。
        if mode == LEGACY and _is_modern(version):
            return [f"版本 {version} 不支持 --server/--port(1.20 起已移除),连接会被静默忽略"]
        if mode == QUICK_PLAY and not _is_modern(version):
            return [f"版本 {version} 不支持 quick play,连接会被静默忽略;用 --connect-mode legacy"]
    return []


def connect_args(target: ConnectTarget, mode: str) -> list[str]:
    """把目标拼成游戏参数(追加到 game 参数末尾,见 B12「位置」)。"""
    if mode == QUICK_PLAY:
        return ["--quickPlayMultiplayer", target.address]
    if ":" in target.host:
        # 旧版把 host 当字符串交给 ServerAddress,裸 IPv6 未验证 → 明确不支持而不是静默失败。
        raise ConnectUnsupported("legacy 模式不支持 IPv6 目标(用 --connect-mode quick-play)")
    return ["--server", target.host, "--port", str(target.port)]


def _is_modern(version: str | None) -> bool:
    match = _VERSION_RE.search(version or "")
    if match is None:
        return True
    major, minor = int(match.group(1)), int(match.group(2))
    return major >= 2 or (major, minor) >= _QUICK_PLAY_SINCE
