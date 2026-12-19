# ChatGPT 桌面版 Codex 多模型路由插件

此项目用于 Windows 上的 ChatGPT 桌面版 Codex。安装脚本从 WSL 调用 Windows 原生 Codex CLI，并将插件与角色配置写入 Windows 用户目录；不会回退到 WSL 自身的 Codex 配置。请在项目目录的 WSL 终端操作。

## 安装

需要 Python 3 和 Windows ChatGPT 桌面版 Codex 已安装并完成基本配置。安装脚本依赖 `tomlkit`，先在项目目录执行：

```bash
python3 -m pip install --target .deps -r requirements.txt
PYTHONPATH=$PWD/.deps python3 install.py --check
```

`--check` 只读检查 Windows CLI、模型目录及插件相关命令，不安装或修改配置。检查通过后执行：

```bash
PYTHONPATH=$PWD/.deps python3 install.py
```

默认桌面规划模型为 `gpt-6.2-sol`。ChatGPT 中可用的 `gpt-6.3-astra` 需要显式选择，并且 Windows Codex 模型目录必须支持该模型：

```bash
PYTHONPATH=$PWD/.deps python3 install.py --planner gpt-6.3-astra
```

安装前脚本会备份现有 `config.toml`，写入管理的配置与个人 marketplace，并通过 Windows Codex CLI 安装插件；插件列表确认已安装且启用后才算完成。脚本会检查 Windows 模型目录中规划模型、执行角色和审查角色的可用性。不要把本机 `config.toml`、模型目录输出或登录状态详情贴到公开位置。

## 在新会话中使用

插件安装并启用后，**新开一个 Codex 会话**，可在请求中显式调用 `$cost-router` 或 `$multi-model-router:cost-router`。路由规则会先核实当前会话实际模型和可用工具；配置文件里的模型名不代表会话已经切换到该模型。不能核实时应说明，而不是声称已切换。

例如：

- 低难度：“$cost-router 帮我把这个函数改名并更新调用点，先检查引用，完成后跑相关测试。”
- 高难度：“$cost-router 分析这次认证改造，先检查边界和现有测试，再规划执行；修改完成后用独立审查角色检查并发、安全和回归风险。”

这些是路由示例，不保证每个桌面端版本都能按请求指定子代理角色、模型或推理档位；实际能力以当前会话提供的工具和模型为准。规则要求可委派执行使用 `worker_luna`，低档复核使用 `reviewer_luna`，复杂或高风险审查使用 `reviewer_sol`，但规则本身不能强制桌面端提供这些能力。

## 权限与规则边界

角色配置中的 `sandbox_mode`、`approval_policy` 等字段会影响工具权限和审批行为；调整它们可能扩大可写范围或减少确认步骤。安装默认值是 `workspace-write` 和 `on-request`。请理解改动后果再调整，并保持最小必要权限。

插件技能中的角色分工、先检查工具、验证后交付等内容属于模型遵循的工作规则，不是操作系统级硬限制，也不能替代 Codex 沙盒、审批设置或人工复核。规则与真实能力冲突时应说明限制，不可假报执行或验证结果。

## 回滚与恢复

移除插件可使用 Windows Codex CLI：

```bash
codex plugin remove multi-model-router
```

随后在 Windows 用户目录删除安装生成的 `.agents/plugins/marketplace.json` 中 `multi-model-router` 条目，以及 `.codex/local-plugins/multi-model-router` 和 `.codex/agents/{worker_luna,reviewer_luna,reviewer_sol}.toml`。若要恢复旧配置，从安装时生成的 `config.toml.bak.*` 备份还原；个人原有配置或 marketplace 内容应根据对应备份恢复，不要直接覆盖其他自定义设置。

更多插件格式与构建说明见 [OpenAI 官方插件文档](https://developers.openai.com/plugins/build/plugins)。本仓库说明不代表已在终端用户设备完成安装验证。
