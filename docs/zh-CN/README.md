# Swarm Signal — Rust-first v1.1.1（简体中文）

**让 AI 探索不同路径，让有价值的失败促进成功。**

[English](../../README.md) · [日本語](../ja/README.md) · [한국어](../ko/README.md) · [简体中文](README.md) · [繁體中文（台灣）](../zh-TW/README.md)

![独立探索、选择性证据共享与独立验证](../../assets/swarm-overview-zh-CN.svg)

[详细工作流程图](../../assets/runtime-flow-zh-CN.svg) · [简体中文技术指南](TECHNICAL.md)

**v1.1.1**　AGY 增加了对恢复历史和申报预算的只读审查工具。Gemini Web 增加了拒绝歧义输入的交接检查工具。Youray 负责集成和验证。 Linux x86_64 上的 571 项 Python 测试全部通过。Apple Silicon 仅进行了跨目标检查。下文中的 Mac 真机结果来自 v1.1.0。 `LOCAL_DIAGNOSIS_ONLY`

## 立即试用

四个 AI 分别探索四条路径，即使三个失败，只要可复现的失败证据帮助第四个成功，这些探索就没有白费。Swarm Signal 是本地协调协议和 AI 工作技能：先记录独立假设，只向相关对象共享新证据，记录真实接收、采纳和独立验证。

解压 Linux x86_64 原生程序包后，在根目录执行：

```sh
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

确认 `backend=rust`。这是四条逻辑探索分支的离线模拟，不会启动四个真实 AI，也不需要模型 API 密钥。

从源码构建（Linux x86_64、Apple Silicon macOS）：

```sh
git clone https://github.com/furoku/swarm-signal-rust.git
cd swarm-signal-rust
./swarm-signal build
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

需要现有 Rust 编译器和系统库。Linux 使用 SQLite 与 OpenSSL libcrypto；macOS 使用系统密码学和 SQLite。Windows、Intel Mac 未验证。原生程序缺失或校验失败会停止，不会自动回退 Python。明确运行 `./swarm-signal legacy demo --lanes 4` 才使用旧演示。

## 让 AI 使用的提示词

让已获授权的 AI 宿主读取 [SKILL.md](../../skills/swarm-signal/SKILL.md)，支持技能机制时注册它。

```text
使用 Swarm Signal，读取 skills/swarm-signal/SKILL.md。
任务：[难题和可用的实际成果]

先固定独立验收标准、预算和期限。在可行时，用相同条件比较
单个强 AI、独立 Best-of-N 和 Swarm。宿主允许时从最多四条
独立探索路径开始，共享前记录不同假设。只向相关路径发送
新的、可复现的证据，记录真实接收、采纳和实际改进。
不要过早淘汰少数假设，由独立验证者测试实际成果。
目标型任务选择首个独立合格方案；优化任务将至少五次不同的
完整改进循环或一小时有效工作集中在最有价值的阶段。
授权预算和停止条件优先。只累计独立验证且采纳的改进，不设分数上限。
使用 Rust CLI 处理本地认证日志和完成验证。
交付成果、证据、实际测量的时间/成本/质量与未知项。
不得假装执行了真实 AI、获得认证或完成部署。
```

该技能不会增加账号、网络访问、费用或启动 AI 的权限。真实运行必须依靠现有授权宿主。

## Rust-first 的变化

- 原生 Rust：演示、接收/路由账本、HMAC、认证持久日志、范围化 page/feed。
- 原生 Rust：本地通信客户端与服务端、文件认证书签发和验证；最多八个同时接纳的工作线程。
- 保留：AI 宿主集成工作流程，以及规划、评估等尚未迁移的 Python 辅助工具。
- `./swarm-signal ledger DB`、`serve`、`client`、`issue`、`verify` 执行真实 Rust，而不是通过 Python 模拟。

例如修复慢速扩展时，让各路径分别调查渲染、内存、数据请求和其他实现。只把可复现的瓶颈证据交给相关路径。发送并不等于接收；接收不等于采纳；采纳不等于独立验证。安全和回归标准不能用得分补偿。

## 实测结果和边界

**真实 AI 智能体的验证范围**　我们仅在自己的 Codex 环境中使用单独的非公开开发版本，运行了 4 个真实 AI 智能体。我们尚未验证其他智能体运行环境，也未验证更大规模的真实 AI 协作。以下是公开版 v1.1.0 的 Rust 引擎运行测试和模拟 100 个参与者的合成负载测试结果。

Linux x86_64 的新入口已真实执行签名通信、范围化 feed、保存与重启恢复、审核、认证书及证据篡改拒绝；既有 Python 557 项测试和独立 Rust 对照测试通过。Apple Silicon macOS 的原生构建、公开 CLI 的8组集成检查及可移植元数据测试8/8同样独立通过。

可选 recent-idle 研究模式在100个合成行动者的**顺序本地负载**中，将认证快照重建中位数从8降到1；读取配对提速中位数1.89倍，总体1.55倍。宿主负载影响时间，未验证混合并发负荷或100/1000个真实 AI。默认仍是 FIFO，不能把合成测试当成模型推理、成本或生产性能保证。

[技术指南](TECHNICAL.md) · [AI 集成](../technical/AI-INTEGRATION.md) · [测试证据](../RELEASE-EVIDENCE.md) · [MIT 许可](../../LICENSE) · [第三方许可](../../THIRD-PARTY-NOTICES.md)
