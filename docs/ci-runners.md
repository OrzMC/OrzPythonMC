# CI macOS Runner 策略（OrzPythonMC）

> **状态**：现行｜**最后更新**：2026-12-30
> 适用范围：`.github/workflows/ci.yml`、`.github/workflows/acceptance.yml`、`.github/workflows/release.yml`。

## 1. 结论

- **日常 PR / push 的 macOS 平台只跑 `macos-15-intel`**（独立 Intel 池，避开紧缺的 arm64 池，
  也避开 `macos-26-intel` 当前已知的偶发挂死），矩阵从 6 平台变为 5 平台
  （少的是 macOS arm64 这一格）。
- **主架构 arm64 验证保留在夜间**：`ci.yml` 增加每日 20:47 UTC `schedule`，矩阵恢复为完整
  6 平台（含 `macos-26` arm64），并跑完整 `test` + `binary` + `installer`；
  `workflow_dispatch -f full=true` 同样恢复 6 平台全量（合前重验收用法不变）。
- **`acceptance.yml`**：每日 primary 6 平台保留（含 `macos-26` arm64 真实验收）；新增
  `workflow_dispatch` 覆盖输入 `runner_macos_x86_64`（默认 `macos-15-intel`，可切
  `macos-26-intel`）与 `runner_macos_arm64`（默认 `macos-26`，可切 `macos-15`）。
- **`release.yml`**：默认 macOS arm64 `macos-26`、x86_64 `macos-15-intel`；新增
  `workflow_dispatch` 覆盖输入 `runner_macos_arm64` / `runner_macos_x86_64`，
  默认值不变以保证发布产物来源一致。
- job 名与 required checks 不变：`quality`、`test (ubuntu-latest, x86_64)`、`pr-title`
  仍由原 job 上报；新增的 `platforms` 只是秒级矩阵计算 job，不是必需检查。

## 2. 证据与工具链

- 官方容量问题：`actions/runner-images#15291`（arm64 macOS hosted 容量不足，15 分钟未分配自动取消，
  `timeout-minutes` 不延长排队）；`actions/runner#4833`。
- 本仓库实测：`Acceptance` 每日 run 的 `macos-15`（arm64）job 多次在 15 分钟后以
  `runner_id=0 / runner_name="" / steps=[]` 取消（2026-12-18/22/24/29 等），同 run 的
  `macos-15-intel` 多数成功，属于容量问题而非验收/代码失败。
- `macos-26-intel` 挂死：`actions/runner-images#15596`；本组织在 `OrzMCApp#186` 实测复现
  （iOS Simulator 构建超过 45 分钟上限、55 分钟才结束、cancel 确认延迟）。
- 项目为纯 Python 跨平台 CLI/库，要求 Python 3.10+（工具链 3.12），无仅 arm64 可用的原生依赖；
  x86_64 与 arm64 都在分发矩阵里（PyInstaller 6 平台 + 安装器 e2e）。
- `macos-15-intel` 镜像自带 Xcode/CommandLineTools 与系统 Python 依赖（uv 强制 only-managed）；
  `macos-15` 系列 **2027-08-02 开始弃用、2027-11-29 停止支持**（`runner-images#15456`）。
- 所有 runner 标签显式写版本，不使用 `macos-latest`。

## 3. 工作流 → Runner 对照

| 工作流 / job | 触发 | Runner | 理由 |
|---|---|---|---|
| `ci.yml` → `test` | PR / push / schedule / dispatch | 日常 5 平台（macOS `macos-15-intel`）；schedule / `full=true` 为完整 6 平台（补 `macos-26` arm64） | 日常避开 arm64 池；夜间/合前全量保留主架构覆盖 |
| `ci.yml` → `binary` / `installer` | push main / schedule / dispatch `full=true` | 同上（由 `platforms` job 生成矩阵） | 合并后日常只跑 5 平台；夜间 schedule 跑完整 6 平台含 arm64 |
| `acceptance.yml` → `primary` | 每日 04:23 UTC / dispatch | 6 平台不变；macOS `macos-15-intel` + `macos-26`（可输入覆盖） | 真实验收覆盖主架构；容量应急可手动切标签 |
| `acceptance.yml` → `backcompat` | dispatch `suite=full` | x86_64 三平台（macOS `macos-15-intel`，可覆盖） | 旧版本冒烟省 arm64 配额 |
| `release.yml` → `binary` | tag `v*` / dispatch | 6 平台不变；macOS 默认 `macos-26`（arm64）+ `macos-15-intel`（x86_64），可输入覆盖 | 6 平台资产必须齐全；默认主架构稳定标签 |

## 4. 验证与回退

- PR 上在 `macos-15-intel` 实跑完整 5 平台 CI；记录拿机等待、耗时与 job 结果在 PR 描述/HANDOFF。
- `workflow_dispatch -f full=true` 验证 6 平台矩阵与 `macos-26` arm64 路径。
- **回退**：`ci.yml` 的 `platforms` job 把自然日矩阵改回 6 平台（总是包含 `macos-15`/`macos-26`），
  或把 `macos-26` 仍排除但手动 `full=true`；`acceptance.yml` / `release.yml` 用 runner 输入覆盖回
  `macos-15` / `macos-26-intel`；不改 job 名、不改必需检查、不影响资产命名。
- 复核触发点：2027 年进入 `macos-15` 弃用倒计时前，或 `runner-images#15596` 修复后，评估把日常
  Intel 池切到 `macos-26-intel`。
