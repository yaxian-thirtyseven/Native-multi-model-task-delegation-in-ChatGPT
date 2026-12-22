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

安装器在 Windows 的 `.codex/AGENTS.md` 合并一段批处理和代码任务提示，仅在技能可用时生效。卸载时可删除 `cost-router:batch:start` 和 `cost-router:batch:end` 标记之间的内容及标记。插件安装并启用后，**新开一个 Codex 会话**，可在请求中显式调用 `$cost-router` 或 `$multi-model-router:cost-router`。路由规则会先核实当前会话实际模型和可用工具；配置文件里的模型名不代表会话已经切换到该模型。不能核实时应说明，而不是声称已切换。

例如：

- 低难度：“$cost-router 帮我把这个函数改名并更新调用点，先检查引用，完成后跑相关测试。”
- 高难度：“$cost-router 分析这次认证改造，先检查边界和现有测试，再规划执行；修改完成后用独立审查角色检查并发、安全和回归风险。”

主线程在操作前规划一次。单项微调和简单查询直接做。可逐项核验的批量任务（如多份报告改名、转 PDF 和核对名单）即使脚本很短也整批交给 Luna，包含工具探测、执行、校验和汇总。DeepSeek Flash 处理独立的中等难度工作。公开脱敏摘要使用公开模式。获用户授权并本机启用代码模式后，常规函数、脚本和业务逻辑可用脱敏片段优先调用一次。Sol 负责困难及高风险实现，包括状态、奖励、存档兼容和隔离回归。Astra 仅负责极难且无法通过既有机制解决的核心。

混合任务先找可独立验收的边界，仅在拆分有净收益时按档合并。例如，图标和资源校验及分页实现交 Luna，20 人存档迁移、奖励状态、新旧兼容和隔离回归交 Sol。若既有机制无法解释存档格式，Astra 仅负责逆向推导格式，并把格式约定交给 Sol 实施迁移。明确文件归属，避免并行修改同一文件。

单一任务最多一次额外调用，混合任务默认最多两次，均合计原生派单和外部调用。当前模型承担匹配部分。派生能力按会话工具实际开放的角色和模型参数判断。若专用角色未暴露但支持显式指定模型，可用通用 worker 指定目标模型。档位缺失只回退受影响的部分，并说明原因及实际执行者。仅在用户明确要求时安排只读复核。

这是会话指令，无法强制切换当前主模型或保证额度。对大量同类小任务，可在启动时直接选 Luna，避免先启动强模型。仅在宿主提供目标模型时使用该档。

Flash 通过固定的 `https://api.deepseek.com/chat/completions` 发送单次 HTTPS 请求，禁止重定向或重试。第三方只接收标准输入中提交的文本，无法直接读取或修改本地文件，也无终端权限。使用 `wsl.exe --exec python3 -I scripts/flash.py --public` 提交最多 4000 字符的公开 UTF-8 文本，回复上限 1024 tokens。

代码模式默认关闭。取得用户对外发脱敏代码片段的授权后，在执行 Python 的 WSL 用户家目录手动创建空文件 `~/.codex/flash-sanitized-code.enabled`，权限设为 `0600`，删除文件即可关闭。用 `wsl.exe --exec python3 -I scripts/flash.py --sanitized-code` 从标准输入提供任务和不超过 6000 字节的最小 UTF-8 片段。回复上限 2048 tokens。发送前人工去除个人信息、密钥密码、真实数据、存档、名单、原始文件、日志及会话。自动筛查只拦截部分明显敏感信息。当前会话审核建议，再写入本地并验证。模型返回的命令不得自动执行。

仅在允许联网的环境中通过安全凭据管理方式提供环境变量 `DEEPSEEK_API_KEY`。WSL 中未设置该变量时，可读取 Windows 当前用户的 DPAPI 加密文件 `%LOCALAPPDATA%\CodexRouting\flash.dpapi`（CurrentUser、ASCII、无附加熵）。标准输出只返回包含 `untrusted_text` 的 JSON。标准错误只报告请求模型、任务类别、状态、HTTP 状态、失败原因及 API 报告的 token 数，未返回的值显示为 `null`。未配置或失败时退出码为 2，由当前会话续做。DeepSeek 独立计费。

从 Windows PowerShell 管道提交中文或其他非 ASCII 文本时，先将 `$OutputEncoding` 设为 UTF-8，或直接在 WSL 内提交。

## 权限与规则边界

角色配置中的 `sandbox_mode`、`approval_policy` 等字段会影响工具权限和审批行为；调整它们可能扩大可写范围或减少确认步骤。安装默认值是 `workspace-write` 和 `on-request`。请理解改动后果再调整，并保持最小必要权限。

插件技能中的角色分工、先检查工具、验证后交付等内容属于模型遵循的工作规则，不是操作系统级硬限制，也不能替代 Codex 沙盒、审批设置或人工复核。规则与真实能力冲突时应说明限制，不可假报执行或验证结果。

## 回滚与恢复

移除插件可使用 Windows Codex CLI：

```bash
codex plugin remove multi-model-router
```

随后在 Windows 用户目录删除安装生成的 `.agents/plugins/marketplace.json` 中 `multi-model-router` 条目，以及 `.codex/local-plugins/multi-model-router` 和 `.codex/agents/{worker_luna,worker_sol,reviewer_luna,reviewer_sol}.toml`。若要恢复旧配置，从安装时生成的 `config.toml.bak.*` 备份还原；个人原有配置或 marketplace 内容应根据对应备份恢复，不要直接覆盖其他自定义设置。

更多插件格式与构建说明见 [OpenAI 官方插件文档](https://developers.openai.com/plugins/build/plugins)。本仓库说明不代表已在终端用户设备完成安装验证。
