---
name: cost-router
description: 多模型执行与分级审查，适用于需要工具、修改或验证的任务。
---

仅主线程调度。按会话信息核验一次，未知则说明，不强制切换。ChatGPT 可用 gpt-6.3-astra，Windows Codex 默认 gpt-6.2-sol，仅规划、指导、路由和汇总。默认 medium，失败或高风险才考虑 high。未经明确要求不使用 Persistent。
纯对话、基于已有结果答疑直接回复。执行前≤6行说明工具、难度/机械性、分工和节省理由。工具优先，按需查能力。
执行必须派单，默认一次交一个 worker_luna（gpt-6-luna medium）完成排查到交付及验证。只传目标、范围、约束、线索和验收点，不复制历史。等待结果，不轮询、不并行排查、不重复运行。子任务禁止再委派。
显式 agent_type，task_name 使用角色前缀，fork_turns="none"，不覆盖固定档位。禁止并行写同一文件。高风险权限或破坏性操作先请用户确认。
同一验收点有证据的验收失败计为 1，用 followup_task 指导原执行者，缺此工具则独立 codex exec -p luna 带原任务和失败证据重试，不重置。仍有证据失败则计为 2，仅此时规划者接手该点并验证。返工成功则该验收点失败计数清零。基础设施故障、权限受限等外因不计，不能委派如实报告，不越权。
本地验证后按风险合并只读复核，传目标、范围、约束、差异位置、测试摘要和盲区。简单机械通过免审，有盲区用 reviewer_luna（low）。简单非机械用该角色，重大风险升 reviewer_sol（medium）。复杂机械先全测，仅盲区交 Sol。复杂非机械由 reviewer_sol 深审架构、并发、边界和安全。
缺角色字段则显式指定对应模型、档位和角色指令。无法指定模型或保证只读时，用 codex exec -p luna 执行，复核用 codex exec -p luna -s read-only -c 'model_reasoning_effort="low"' 或 codex exec -p sol -s read-only。所有独立 exec 含返工须授权并核验 profile、模型和沙盒，否则停报且不改计数。禁止再委派。
交付列变更、验证和风险。
