# Rust-first 技术指南（简体中文） · v1.1.1

Linux x86_64 上的 571 项 Python 测试全部通过。Apple Silicon 仅进行了跨目标检查。下文中的 Mac 真机结果来自 v1.1.0。 `LOCAL_DIAGNOSIS_ONLY`

[README](README.md) · [原生 CLI 详细规范](../technical/RUST-FIRST.md) · [测试证据](../RELEASE-EVIDENCE.md)

![详细流程](../../assets/runtime-flow-zh-CN.svg)

## 当前 Rust 入口

演示、接收/路由账本、规范 JSON/HMAC、认证 SQLite WAL 持久日志、范围化 page/feed、完成审核、本地通信客户端/服务器、文件认证书签发与验证均由原生 Rust 执行。规划、评估和宿主集成的 Python 工具是明确的兼容功能；不会自动切换 Python。

```sh
./swarm-signal doctor
./swarm-signal demo --lanes 4
./swarm-signal build  # source-only checkout, existing Rust required
python3 -B tools/native-ledger-rust/tests/public_cli_smoke.py
```

- `ledger DB_PATH`：JSON-lines 输入输出，普通账本与认证日志使用不同文件。
- `serve DB MANIFEST_JSON BASE64_KEYS_JSON`：仅本地回环，输出 READY 端口，接纳上限8，绝对截止时间。
- `client MANIFEST_JSON ACTOR_KEY_JSON ACTOR PORT`：append/events/feed 请求与 manifest、actor 和每连接 challenge 绑定。单独分配行动者密钥。
- `issue` / `verify`：实际成果、证据字节、独立验证密钥与运行ID一致；不能覆盖已有输出。查看[详细参数](../technical/RUST-FIRST.md)。
- 无法验证响应时是 UNKNOWN，不能断言未写入；先核对日志，只对同一个签名封套作幂等重试。
- 缓存校验路径、schema 和数据版本。recent-idle 是可选研究模式，默认 FIFO。100个合成行动者顺序负载读取1.89倍、总体1.55倍，混合并发未测量。

Linux x86_64 和 Apple Silicon macOS 核心原生功能已分别验证。Intel Mac、Windows、真实100/1000个 AI、远程身份、TLS 或生产性能未验证。不得公开真实密钥与私有证据。

---

## 以下为旧 Python 产品的详细设计及兼容资料（历史参考）

保留原有设计、示例及合理边界。当前默认入口和本地认证应采用上方 Rust CLI；旧版本、历史打包与验证仅代表当时范围。

# Swarm Signal 技术架构与 AI 集成指南

文中 245 项 ZIP 的哈希值属于旧版基准测试源码；当前五语言产品归档使用自己的 SOURCE-MANIFEST.json（[产品基准](../RELEASE-EVIDENCE.md)）。

**产品 v1.0.0 · 私有源码基线 · 简体中文**

[简体中文概览](README.md) · [英文技术架构](../technical/architecture.md) · [英文 AI 集成指南](../technical/AI-INTEGRATION.md) · [技能规范 SKILL.md](../../skills/swarm-signal/SKILL.md)

Swarm Signal 是一套用于组织多条独立 AI 探索路线、在探索者之间保留并传递证据的工作方法。源码包括可移植的 Skill 指令、本地 Python 工具，以及可选的加速和诊断工具。它**不是大模型，不是智能体启动器，不是云服务或托管平台，也不是可以创建其他智能体的 MCP 服务器**。

本文区分已实现的接口、原型、本地实测和未来部署方案。产品版本为 1.0.0，沿用的插件清单版本为 10.0.0，两者是独立的版本体系。所有示例均以已经获得授权的私有源码为前提，不代表公开发布或生产环境认证。

# 第一部分：技术架构

## A1. 设计动机

把难题交给多个 AI 独立探索时，第一条失败路线产生的反例，可能让其他同样会踩坑的路线少走弯路。失败证据只有在输入、条件、版本和实际观察结果足够精确时才有用。无差别地向所有人广播所有信息，会导致独立探索过早趋同，增加重复阅读和 token 消耗；每个微小决策都层层请示，也会增加等待。

Swarm Signal 的设计目标：

- 保留探索广度：先记录每条路线的独立初始假设，再允许跨路线接触信息。
- 有选择地共享简短、可复现的证据。及时传达少数异议和必须送达的重大警告，但不能扩大已授权的接收范围。
- 将完全相同的重复失败与新假设区分开来。多数意见不是证明，未测试的路线也不能被判定为重复。
- 独立验证候选成果本身以及收到的证据是否实际产生帮助。有依据的拒绝和采用都可以是正确处理。
- 按固定验收条件选择一个获胜成果；优化型任务则在用户授权的资源范围内持续比较质量。
- 收敛后保留证据；只有在安全、授权且实际可确认时，才停止冗余的宿主执行。

最终要交付的是可用成果，不是更多事件、为了测试而测试，或探索者给自己的高分。

## A2. 系统分层

```text
                     已授权的宿主 / 项目所有者
             固定任务、输入、评价、时间、预算、权限
                                  |
                 宿主通过自己已经具备的能力启动 AI
                                  |
          +-----------------------+----------------------+
          |                       |                      |
       探索者 A                 探索者 B                探索者 C…
       独立工作区                独立工作区               独立工作区
       独立假设                  独立假设                 独立假设
          |                       |                      |
          +--------------- 相关证据的选择性共享 ---------+
                                  |
                   本地认证传输 / 可信日志运营者
                 签名有序事件、定向证据提议、实际回执
                                  |
                   证据存储                 独立验证者
                 精确 SHA-256               实际测试、判定
                          \                 /
                              完成验证门
                              证书适配器
                                  |
                   宿主原生停止机制 / 授权集成或部署
```

图中表示架构关系，不是实际部署拓扑。源码中的认证传输是本机回环 TCP。跨宿主启动 AI、远程网络、工作区之外的存储和停止机制，需由宿主另行提供。生成路由或统计摘要，并不等于真的向外部发送了消息。

| 层 | 已实现的入口 | 边界 |
|---|---|---|
| 方法与工作流程 | [SKILL.md](../../skills/swarm-signal/SKILL.md)、[运营流程](../../skills/swarm-signal/references/host-operator.md)、[选择性共享](../../skills/swarm-signal/references/selective-sharing.md) | 可移植指令；不能强制模型推理，也不授予工具权限 |
| 通用生命周期、证据、竞争 | [signal_demo.py](../../skills/swarm-signal/scripts/signal_demo.py)、[durable_signal.py](../../skills/swarm-signal/scripts/durable_signal.py)、[evidence_bus.py](../../skills/swarm-signal/scripts/evidence_bus.py)、[competition_run.py](../../skills/swarm-signal/scripts/competition_run.py) | 本地事件与竞争基础功能；自我报告不等于加密认证 |
| 认证完成 | [auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py)、[journal_gate.py](../../skills/swarm-signal/scripts/journal_gate.py)、[completion_gate.py](../../skills/swarm-signal/scripts/completion_gate.py)、[certificate_gate.py](../../skills/swarm-signal/scripts/certificate_gate.py) | 仅用于具体规定的认证完成协议 |
| 本地通信与视图投影 | [transport_gate.py](../../skills/swarm-signal/scripts/transport_gate.py)、[receipt_ledger.py](../../skills/swarm-signal/scripts/receipt_ledger.py)、[route_ledger.py](../../skills/swarm-signal/scripts/route_ledger.py)、[ready_probe.py](../../skills/swarm-signal/scripts/ready_probe.py) | 显式本地传输、回执跟踪、路由投影；不自带远程服务或全宿主 ACL |
| 证据出处及权限范围 | [failure_card_v2.py](../../skills/swarm-signal/scripts/failure_card_v2.py)、[failure_link_audit.py](../../skills/swarm-signal/scripts/failure_link_audit.py)、[evidence_scope_gate.py](../../skills/swarm-signal/scripts/evidence_scope_gate.py)、[recipient_eligibility.py](../../skills/swarm-signal/scripts/recipient_eligibility.py)、[recipient_batch.py](../../skills/swarm-signal/scripts/recipient_batch.py) | 可信宿主上的咨询性预检和审计组合；不证明实际访问或身份 |
| 失败交换辅助工具 | [failure exchange](../../tools/failure-exchange/README.md)、[priority_delivery.py](../../tools/failure-exchange/priority_delivery.py) | 可选协调建议和规划；不能由此推断已接收或已停止 |
| 可观测性与执行辅助 | [swarm_cli.py](../../skills/swarm-signal/scripts/swarm_cli.py)、[multiswarm_observe.py](../../skills/swarm-signal/scripts/multiswarm_observe.py)、[process_supervisor.py](../../skills/swarm-signal/scripts/process_supervisor.py) | 本地观察及直接拥有的子进程管理；不是 AI 托管服务 |
| 可选加速与诊断 | [native route](../../tools/native-route/README.md)、[preflight](../../tools/swarm-preflight/README.md)、[pods](../../tools/pod-coordinator/README.md) | 本地 Rust 路由投影、源码诊断（较早的固定清单与当前快照不一致，见 A8）、建议性分组；Python 日志仍为权威 |
| 实验设计与评价 | [real_trial_plan.py](../../skills/swarm-signal/scripts/real_trial_plan.py)、[evaluation_catalog.py](../../skills/swarm-signal/scripts/evaluation_catalog.py)、[coverage_audit.py](../../skills/swarm-signal/scripts/coverage_audit.py)、[usage_receipts.py](../../skills/swarm-signal/scripts/usage_receipts.py)、[evaluation_policy.py](../../skills/swarm-signal/scripts/evaluation_policy.py) | 验证计划、已记录输入和证据；不证明真实实验已经发生 |

这些层不是一个已安装的统一守护进程，也不代表每个辅助工具都已集成到所有运行环境中。按任务选择最小的适用组合。

## A3. 两类事件生命周期，不是一套通用 Schema

[事件层设计](../../skills/swarm-signal/references/event-layer.md) 描述了运行启动、进度、心跳、依赖、候选、验收、失败和停止等广义事件。本地原型（如 `signal_demo.py`）实现用于模拟与观察的有限子集。设计示例只用于说明设计，不一定是认证协议中的有效签名信封。

对于认证完成流程，`completion_gate.py` 中的实际 Schema 是权威依据。

### Manifest（运行清单）

```json
{
  "run_id": "example-run",
  "workers": ["explorer-a", "explorer-b"],
  "verifiers": ["independent-verifier"],
  "criteria": ["fixed-regression-suite", "acceptance-check"],
  "candidate_worker": "explorer-a"
}
```

清单只能包含以上键。至少两个互不相同的探索者和一个独立验证者，两个角色集合不能重叠。指定候选成果的探索者通过清单预先固定。单个候选证书不是通用的多候选竞争登记系统：应使用竞争生命周期评价多项候选，使用事先声明的清单完成认证；指定候选策略改变时，应开启另一个运行。不得在获胜后追溯修改清单以适配结果。

每个事件必须恰好包含通用字段 `id`、`run_id`、`actor`、`kind`，以及该事件类型的专属字段：

| 类型 | 附加字段 | 发出方与含义 |
|---|---|---|
| `hypothesis` | `text` | 每个探索者仅一次；所有探索者的假设必须在任何提议之前记录 |
| `offer` | `fact`、`evidence_sha256`、`recipients` | 探索者；唯一事实 ID、证据摘要、其他已注册探索者构成的显式非空接收者集合 |
| `receipt` | `offer` | 被明确指定的接收者实际取得提议后发出；每个提议/接收者仅一次 |
| `disposition` | `receipt`、`artifact_sha256`、`outcome`、`reason` | 接收者；结果为 `adopted` 或 `rejected`，理由与准确成果物绑定 |
| `verdict` | `disposition`、`artifact_sha256`、`passed`、`evidence_sha256` | 已登记的独立验证者，为有依据的处理给出实际通过结果和证据 |
| `candidate` | `artifact_sha256` | 清单指定的探索者；所有定向义务均已处理且独立验证，至少有一项入站提议 |
| `final_verify` | `candidate`、`artifact_sha256`、`checks`、`evidence_sha256` | 独立验证者；准确成果物及所有声明的验收项均明确通过 |

通过结构验证门、获得签名事件、持有有效证书是三个不同的事实。纯完成审计检查结构、角色和引用，认证检查签名历史；证书适配器还要求实际成果及证据对象和预期运行 ID。验证者仍要实际查看、测试内容；摘要证明字节一致，并不证明某项主张为真。

完成门限制：成果文件最多 1 MiB；事件最多 10,000 条；定向义务最多 `10000 // 3`，因为每个接收者都需要回执、处理记录、独立判定三类义务。它们是代码限制，不是智能体运行容量的证明。即使运行本身有效，规模扩大后的合法事件数超出限制也可能无法认证。不能为了符合上限而删除义务、伪造接收方。

### 示例：复现一项失败

两条路线研究同一调度器。A 先记录自己的初始启发式算法，B 记录另一方法。B 在**离线比较目标**下发现：在某些情况下，截止时间尚远的警告可以等待，让即将到期的一条普通记录先得到处理。它记录精确的两行测试数据、目标、失败输出及证据 SHA-256，只向相关且已授权的路线传递事实。

A 实际读到证据后记录回执，执行该测试并说明方法是否改变，或者自己是否原本已正确处理。验证者对 A 的实际成果运行该测试，检查处理是否成立。如果 A 在收到证据之前已独立发现同一事实，那是重复证据，不算作同伴带来的改善。这项离线规划发现不会改变任何运行中的强制警告政策。

## A4. 认证、持久历史与传输

v1 签名信封字段为 `event`、`sequence`、`previous`、`mac`。HMAC-SHA256 输入是规范化的 UTF-8 JSON，含固定域字符串 `swarm-signal/envelope/v1`、清单的规范化 SHA-256、事件对象、整数序列号、前一个信封摘要。规范化编码按键排序、使用紧凑分隔符、禁止非有限数字，并验证 JSON 结构边界。实现见 [auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py)。

- 每个角色（包括验证者）采用独立随机密钥，至少 32 字节；重用或 HMAC 等效密钥会被拒绝。持有密钥并不证明真实人类身份。
- 首事件序列号为 1，前序摘要为 64 个零。后续事件以前一个完整规范化信封的 SHA-256 串联。如果序列号或事件 ID 被用于不同内容，不是无害去重。
- SQLite `Journal` 保存签名事件、角色本地序列、连续提交顺序、待补齐的缺口、清单及密钥绑定元数据。日志提交证明通过由可信角色密钥派生的、具有独立域的 HMAC 材料绑定有序历史；原始密钥字节不写入数据库。服务器/日志运营者持有验证所需材料，位于信任边界内部。
- 持久化缺口必须通过完全相同的原始缺失签名信封补齐。被拒绝的事件不算接收；完全相同的重放不是第二个事件。
- 历史验证和缓存优化在异常状态下拒绝通过（fail closed）。没有外部检查点或独立保留的历史，通常不能检测有效后缀被删除。持有密钥的高权限角色并未实现彼此隔离的对抗性安全。日志不是外部锚定的透明度服务。

`transport_gate.Server` 只监听本机回环地址；`Client` 使用不同域字符串和挑战值对请求签名、验证响应。协议带认证但**未加密**，不得将其未经审查地暴露或隧道转发至外部网络。它有解析边界、操作时限和角色检查。已经测试的是本地 TCP 与独立进程处理合成内容。

`client.events(cursor, limit)` 保持原有全量历史语义。可选的 `client.feed(cursor=None, limit=100)` 选择该角色自己的事件、发给自己的定向提议、相关的回执/处理/判定和运行级结果；验证者的视图仍为全量。不透明游标绑定清单、角色及有序历史前缀。安全保留返回的游标，并原样用于后续调用；遭到拒绝时应调查，不能跳过未知页面。这是现有观察者信任模型下的流量优化，**不是给系统增加访问控制**。原本获准使用全量读取器或直接数据库访问的探索者，仍可能看到其他记录。一个 feed 页面不是回执，也不是完整审计。

回环不可用时，可以由一个可信写入者维护相同的签名日志，通过获准共享工作区进行真实轮询；这不能称为远程传输。备份本地持久账本或竞争数据库应使用一致的 SQLite 备份流程，不能只临时复制一个仍在运行的主数据库文件、遗漏 WAL。

参考：[认证工作流程](../../skills/swarm-signal/references/certified-workflow.md)、[传输测试](../../skills/swarm-signal/scripts/test_transport_gate.py)。

## A5. 证据与权限范围

应分别回答四个问题：

1. **实际观察到了什么？** 记录精确方法、条件、成果物版本、可复现的观察、证据 SHA-256 和置信状态。尚不能复现的观察应作为假设。
2. **谁被允许接收？** 使用独立可信、由宿主预先固定的证据范围与显式授权接收者。不能依据内容重要性或探索者的自述推断权限。
3. **谁实际收到并处理了什么？** 每个定向接收者均保留签名回执、与成果物绑定的处理记录和独立判定。规划路由、发出通知都不算接收。
4. **证据是否真实或有用？** 独立复现实际成果或实验；区分独立发现的重复信息与采用他人证据，不能仅因收到一条事实就给予因果贡献加分。

可选[范围验证门](../../skills/swarm-signal/scripts/evidence_scope_gate.py) 支持：

- `PUBLIC`：本次运行已注册角色，**不是公开到互联网**。
- `RECIPIENT_LIMITED`：声明的接收者、证据所有者及验证者审计群体。
- `AUDIT_ONLY`：验证者。

它绑定清单、所有者、证据摘要和规范化范围摘要。宿主必须独立于请求者预先固定预期摘要，确认身份并提供实际证据字节。缺少固定摘要、证据不匹配、未注册请求者或范围冲突，均不能授予读取/传递资格。强制警告标记不会扩大范围；遇到冲突须向获授权的运营者升级处理。

[失败证据卡审计](../../skills/swarm-signal/scripts/failure_link_audit.py) 将证据绑定到签名提议和各接收义务。原有 `recipient_eligibility.review_recipient(...)` 选择匹配签名关联并进行本地范围预检。

`recipient_batch.review_batch(data, keys, queries)` 是可选优化，面向已掌握调用者提供的同一份**不可变**签名快照的可信宿主。传入内置列表，最多 1,000 条查询；每条是五字段元组或列表：

1. offer ID；
2. 独立完成身份认证的接收方；
3. 独立可信的范围；
4. 预先固定的范围 SHA-256；
5. 以十六进制编码的证据实际字节。

完整快照仅审计一次（即使零条查询也审计），按准确签名关联建立索引；每条查询仍独立检查所有者、范围、固定摘要和证据内容。结果保持原顺序，重复查询仍返回重复位置的结果。新快照或新密钥集必须重新审计，不得缓存旧结果当成新的授权。

通过预检的状态刻意命名为 `READ_PREFLIGHT_PASSED_UNVERIFIED`，否则为 `UNKNOWN`。它不证明身份、真实阅读或接收，不自动停止探索、不授予广播许可、不计入因果贡献。运营者只能给对应接收者返回适用结果，不能共享批量输入、其他人的结果、密钥或签名审计历史。见[批量审查接口说明](../../skills/swarm-signal/references/recipient-batch.md)。

### 失败交换和证据纠正

可选[失败交换原型](../../tools/failure-exchange/README.md) 是可信内存协调顾问，而不是权威日志。签名路由绑定准确运行 ID、清单摘要、接收者、范围摘要、已提交提议 ID 和负载摘要（合成模式有明确区别）。报告、见证、回执签名使用独立域和不同有效密钥。

纠正信息必须由独立方见证、原生产者签名、增加修订号、引用仍有效的旧标识并保持准确范围。旧接收者需要收到纠正；没有历史的新接收者可以显示警告，但须先取得此前证据，才可给出建议。中央协调角色不能将完整验证密钥集交给普通探索者。

完全相同的证据可以去重，互相冲突的观察即使不受多数赞同，也应保留可见。只有具备独立签名复现且方法、条件、版本均匹配，才能建议避免完全相同的失败重试。不能因为一个明确失败的案例就宣告整条路线、整类假设或其他任务无效。

## A6. 规划、优先级、停止与贡献评价

可选 `priority_delivery.plan` 接受已经认证的路由 wire，以及声明的本地 tick 中的到达时间、包含边界的截止时间、容量和可选规划期限。输入最多 10,000 行，wire 总计不超过 32 MiB；拒绝混合上下文及冲突的重复路由，仅去重完全相同的变体。返回安排好的元数据和明确待安排的元数据，接收状态为未知。此函数无 I/O、不记录实际传递、不授予停止权限。[独立约束验证器](../../tools/failure-exchange/deadline_plan_guard.py) 检查返回时隙；实验调度器只获取元数据，不获取 wire 或密钥。

- `legacy`（默认）：先处理强制警告，然后按最早截止时间、等待时间和稳定摘要排序。
- `warning_deadline_fast`（可选）：仍可准时处理的警告按截止时间优先；过期警告保留，所有强制警告仍排在普通记录之前。
- `deadline_experimental`（可选、**仅离线比较**）：采用字典序目标，依次最大化准时警告数、准时普通记录数，再最小化警告迟到和普通记录迟到。可能安排普通记录在已过期警告之前；**不被授权作为运行中的警告规则**。大规模分块启发式没有普遍最优性保证。

本地竞争模块可在固定验收条件达到时确定一个独立验证的获胜成果，并阻止新增逻辑任务。它并不证明真实智能体已停止。宿主必须观察原生取消/终止响应，保留迟到结果和资源用量；状态未知时避免重复执行。[ProcessSupervisor](../../skills/swarm-signal/scripts/process_supervisor.py) 只监控显式启动且由它拥有的本地直接子进程，不是 AI 启动器、后代进程控制器或沙箱。接受显式 argv 并且不使用 shell 解释，也不能使不可信的可执行文件变得安全。

证据驱动的累积加分不设虚构的 100 分上限。安全验收等硬性条件是独立的必过门槛，不能靠高分补偿。预先确定目标和对照方法；只有独立验证且实际采用的改进才加分，自报、空闲时间、重复事实和智能体数量本身均不加分。Skill 建议对较大的优化项目，把至少五轮完整独立改进循环或一小时实际工作投入最有价值的环节，同时遵守用户的期限、预算和停止条件。不是为了让一个简单任务延长。见[评价策略](../../skills/swarm-signal/references/evaluation-policy.md)。

## A7. 规模、开销和实测证据

多样化 AI 探索既可能有价值，也需要计算资源。更多探索者可能提高总算力和发现概率；在总预算固定时，数量过多也可能减少单条路线的深入程度。必要比较是：强单个 AI、无通信的独立 Best-of-N、同等数量和条件下的定向证据共享 Swarm。传输效率提高不能证明大模型结果变好。

| 结果 | 实际测量 | 尚未建立的结论 |
|---|---|---|
| 1,000 条逻辑探索分支 | 单进程合成事件演示，以及独立的本地投影/SQLite 测试 | 1,000 个真实 AI 同时执行 |
| 可选接收者批量审查 | 本地 Python 实际计算，100 名合成接收者、202 条查询；重复执行原有完整审计的中位数 5.885225546 秒，选定批量实现 0.052289204 秒；输出完全一致。另有 1,000 条查询压力测试：优化后的单次扫描约 0.727 秒，选定批量实现约 0.135 秒 | 推理速度/费用、端到端实际读取、提供商访问、100 个真实 AI、跨路线共享的因果收益 |
| 警告调度 | 冻结的 236 个合成案例：legacy 计划准时警告 11,766，warning-fast 变体 15,583；准时普通记录 8,528 未变。测试的是候选程序质量和耗时，不是实际传递通知 | 网络 SLA、所有迟到指标均优、提供商运行时间和费用 |
| 范围化 feed | 本地真实 TCP 应用层封装下的合成 20 角色比较：762,040 → 107,722 字节；另一个数据集 809,175 → 186,968 字节。保留全量接口 | 广域网节省、外部服务容量、机密性 |
| 可选观察 pods | 100 个模拟角色：根观察者输入 380,665 → 4,377 序列化字节；高效 star 全系统比较为 419,157 → 428,159 字节，墙钟时间增加 | 全系统必然提速或降费 |
| 合成难题搜索 | 固定评价/计算预算下比较，某些质量提高、重复失败减少，也有饱和或多样性下降 | 大模型普遍成功或任何统一倍数 |

实际维护实验还使用宿主原生的独立 AI 候选来改善真实代码。截止时间调度器比较冻结了单体、独立、共享三类实验组的 13 个候选实现，均通过 236 项硬检查与 172 个小型精确案例。多组达到相同的最佳冻结综合质量；最终重复计时中，选定实现本地压力耗时约 0.658 秒，某单体候选约 3.296 秒，达到最佳质量的独立候选计时对照约 1.036 秒。一项关于预留余量的共享发现改变了某候选的独立启发式测试案例，但其完整因果作用没有建立；另一项共享架构机制保持了质量，却使耗时变差。这些中性和负面结果同样重要，不能用来证明 Swarm 普遍占优。

最终的接收者批量实验比较了四个宿主原生独立实现和一个强本地对照，均通过相同的 275 项共同检查，输出一致。所选实现减少重复审计计算，证明了有价值的软件改善，但这个较简单任务不能据此证明智能体之间通信有额外收益。

未取得精确的提供商模型修订版本、推理 token、提供商费用以及等价的真实 20/50/100 智能体实验数据。应区分假设（早期学习失败、保持多样性、高效路由可能有潜在收益）与观察（实测耗时、已测试语义、有限的真实维护实验）。历史与可复现证据的范围见[难题对照证据](../hard-problem-scaling-evidence.md)、[release evidence](../RELEASE-EVIDENCE.md)、[变更记录](../../CHANGELOG.md)、[规模基准测试说明](../../tools/scale-bench/README.md)。上述基准均不证明生产就绪、用户实际采用或 1,000 个真实智能体运行能力。

## A8. 版本、兼容性与完整性

- 产品 v1.0.0 是私有源码上的文档/产品基线，不是已安装的公开发布版。继承的插件元数据仍为 10.0.0，原有 v1.5.9 行为是兼容路径的历史基线。旧证书或旧源码归档不能认证更改后的成果。
- 默认实现使用 Python 及标准库。本地测试实测环境为 Linux/POSIX Python 3.12，某些类型语法要求 3.10 或以上。独立测试过的本地 Rust 路由和 preflight 目标为 Linux x86_64；macOS、Windows 和其他实际宿主并未普遍验证。Python 默认路径不需要新 Rust 工具链。
- **当前快照的可选 Rust preflight 包装器不匹配。** 它仍嵌入较早的 63 文件源码固定清单；最终接收者批量包记录了 147 条脚本条目。最终脚本清单 SHA-256：`28cc9d5b7d5c13e01286dfaad774570d200634f2c505a93c47829a0bc7c7b850`；包装器内嵌：`e2a5767bf8f714412a0ab57587d69c3d6dae07450f3daf3cc53106d87873619f`。当前包装器必须拒绝不匹配状态，**不能视为完整新快照的已验证 preflight**。不得绕过不匹配或只更新一个摘要。需独立审查更新清单和常量，并对准确新源码独立测试后才能宣称可用。
- 可选原生投影在不支持条件或失败时回退到准确的 Python 投影。构建清单/摘要检查只是本地完整性检查，不是代码签名或证明。回执登记器接受 2～100 名探索者；独立认证/证书清单的角色集合允许最多 10,000 个名称，仍受有界历史限制。这些不是云并发推荐值。
- 保留旧 `events()` 与单查询接收者接口；范围化 feed 和批量查询是追加功能。不能为使用优化而改动路由规则、数据库 Schema、旧权限或强制警告。实际迁移前需要测试、备份，不同历史原型 Schema 并不保证都支持降级。
- 当前基线的已验证 source-only ZIP SHA-256 为 `2a7195195781d5d63eda80d56760a4dff36fdc95bd517c7c0c8aa43a5bc5c28c`；557 项主测试、47 项解包冒烟测试和 39 项失败交换测试通过，属于不同范围的测试集，不是真实独立 AI 实验的数量。归档摘要识别准确的旧归档，不代表此后添加文档的树；历史清单不证明新增文档。
- 确定性的[release evidence](../RELEASE-EVIDENCE.md)按审查过的允许清单验证源码路径、长度、摘要。如有授权，可以重新构建并独立验证新源码包；完整性检查通过不意味着授予许可证、允许发布或安装。

## A9. 尚待解决的架构问题

长期设计可以包括持久远程事件中介、外部成果存储、背压、独立凭据保管、可验证跨宿主故障与停止、更广规模的真实模型/时间/费用比较。但它们是独立的工程和授权问题。本地 HMAC 日志、模拟逻辑角色、声明的宿主能力或 Rust 投影基准都不能证明上述功能已在生产实现。

从有多种真正不同解法的难题开始，用最小有用规模对比其他方法。只有当实测质量、可靠性或避免重复的收益足以支持资源投入时才扩大探索广度。目标是解决问题，而不是最大化 Swarm 数量。

# 第二部分：AI 集成与可复现操作

本部分面向 AI 助手、宿主运营者和开发者。开始时只需阅读指令；Python 工具、本地认证传输、认证完成流程和可选加速，是逐层深入的集成能力，并非所有任务都必须使用。

## B1. 30 秒接入

获得所有者授权的私有仓库副本或准确批准的源码归档。不能假定有公开访问权限、软件许可证，也不能据此在宿主安装任何东西。打开 `skills/swarm-signal/SKILL.md`，让助手遵循该规范。

**把以下提示词复制给能读取仓库的 AI 助手：**

> 请阅读 `skills/swarm-signal/SKILL.md`、`docs/zh-CN/TECHNICAL.md` 和相关参考资料。在我的已有权限、预算、期限内解决 **[具体难题]**。
>
> 首先固定交付物、验收测试和比较基线。确认当前宿主实际支持哪些独立探索者和通信工具。适合并行时，让各路线在任何跨路线共享之前记录不同的初始假设，并各自使用隔离工作区，保留不同方法。
>
> 只把简短、可复现的新失败和会影响判断的重要证据发送给相关、已获授权的接收者，带上事实 ID 和证据摘要。区分实际回执、重复事实、实际修改、独立验证与待处理项。
>
> 按相同的固定测试评价实际成果；目标达成型任务选择第一个通过独立验证的可用成果，优化型任务只有在证据与预算支持时才继续。
>
> 不要启动未授权的智能体，不要超出费用、公开内容或声称未经验证的认证成功。交付最好的可用成果、独立验收、实际测量和未知项。宿主不能运行认证日志/证书验证门时，标记 **UNVERIFIED**，不要模拟完成。

这是一种有效的提示词集成方式。如果助手不能启动其他探索者，仍可完成一个可独立测试的实际尝试，或设计 Swarm 方案。不得把同一个模型列出的多个想法描述成多个真实独立执行的 AI。

## B2. 选择满足任务的最小集成

| 宿主已经具备的能力 | 使用方法 | 可以声明什么 |
|---|---|---|
| 只能阅读文本和文件的助手 | Skill、固定验收条件、明确标注由人或宿主提供的证据 | 方法指导或实际单体工作；UNVERIFIED，不伪造探索者或回执 |
| 已有授权的独立探索者工具 | 宿主原生启动机制、隔离工作区、相关的直接消息和独立验证 | 如果实际观察到，可报告已启动探索者及结果；不能仅凭聊天认证 |
| 本地 Python 和可信共享工作区 | Python 本地工具、可信日志运营者、签名追加事件和实际轮询 | 本地记录的事件、实际读取/回执（如已捕获）；不是远程网络 |
| 同机回环 TCP 和可信运营者 | `transport_gate.Server`、`Client`、认证日志、独立验证者和宿主证书 CLI | 满足全部条件时，仅对准确验证的运行进行认证；远程实际停止/采用须单独确认 |
| Linux x86_64 上已有可信本地 Rust 编译器 | 独立检查后可选启用原生路由投影；保留 Python 回退 | 实测条件下的本地投影性能，不是模型推理速度 |

对于 Codex 等支持 Skill 的助手，使用宿主已有的、已说明的技能注册办法，或手动引用获授权的技能目录。没有注册功能的助手可直接阅读文件、使用提示词。Gemini/Antigravity、ChatGPT、Claude 等宿主的工具、配额、安全约束和通信能力可能不同。本仓库没有提供特定供应商的安装命令、启动 AI 的 MCP、凭据或通用宿主兼容性保证；不要虚构插件安装 API、云 URL 或自动注册功能。不要仅为了遵循本文安装工具链、开启持久服务或连接新账户。

## B3. 运行纯 Python 本地演示

以下命令假定所有者已提供获准源码树，当前位置为仓库根目录。使用已有 Python 3.10+ 解释器；主要历史环境为 Linux/POSIX Python 3.12，基础代码使用标准库。

```sh
python3 --version
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

该演示在同一进程模拟四条**逻辑**探索路线，展示事件和收敛行为。不调用任何 AI 模型，不证明真实 Swarm 容量。可选更大的逻辑模拟：

```sh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 1000
```

本地回归测试应在已审查源码的临时副本中执行，避免生产数据：

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest discover -q
)
```

部分测试有意创建临时 SQLite 数据库、子进程和真实回环套接字。如果宿主不允许这些操作，只运行授权范围内的子集；不能静默关闭检查，也不能声称全套测试通过。演示不得使用生产密钥或私密证据。

### 若收到的是已验证 source-only ZIP

使用独立可信的已审查构建器，以及所有者批准的归档。以下命令中的归档路径须替换为实际路径；此包不是公共下载。冻结基线归档 SHA-256 为：

`2a7195195781d5d63eda80d56760a4dff36fdc95bd517c7c0c8aa43a5bc5c28c`

若收到其他获授权的版本，必须独立取得该成果的预期摘要，不可假定所有产品副本具有以上值。从同时包含可信 `package_builder.py` 和该 ZIP 的目录运行：

```sh
python3 -B package_builder.py verify package.zip
python3 -B package_builder.py smoke package.zip
mkdir swarm-signal-fresh
python3 -B package_builder.py extract package.zip swarm-signal-fresh
cd swarm-signal-fresh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

选择一个全新空目录作为解包目标。摘要或包完整性匹配不等于代码签名、部署授权或软件许可证。smoke 子命令运行冻结的本地冒烟测试子集，用 Python 审计钩子阻止套接字和子进程操作（不是操作系统网络命名空间）。见[release evidence](../RELEASE-EVIDENCE.md)。历史清单和测试报告只能证明准确的旧源码快照。

## B4. 为实际探索任务固定工作契约

启动前先制作简短的计划清单，而非为了管理再建一项复杂工程。例如：

```text
目标：缩短本地调度器执行时间，不改变资格判断或输出。
输入：获授权的源码 SHA 和冻结测试数据。
交付：一个临时工作树中经测试的补丁。
硬条件：输出完全一致，不修改输入，所有安全检查保留。
优化目标：相同质量下减少实际程序运行时间。
对比：强单体、独立 Best-of-N、等预算共享组。
预算：所有者批准的并发数、墙钟时间、模型/资源上限。
探索者：不同方法，隔离工作区；另设独立评价者。
停止：实际验收通过、达到期限/预算、禁止行为或已验证重复。
证据：源码 SHA、准确测试输入、命令、输出、测量范围、回执 ID。
```

以上是说明性工作表，**不是**解析器 JSON Schema。正式计划验证为可选能力；只有使用真实 Schema 及可信运营者提供的输入文件时，才运行以下 CLI：

```sh
python3 -B skills/swarm-signal/scripts/real_trial_plan.py plan.json --matrix
python3 -B skills/swarm-signal/scripts/evaluation_catalog.py catalog.json
python3 -B skills/swarm-signal/scripts/coverage_audit.py audit-input.json
python3 -B skills/swarm-signal/scripts/usage_receipts.py usage-input.json
```

准确字段与合成示例见各自源码和测试：[计划测试](../../skills/swarm-signal/scripts/test_real_trial_plan.py)、[目录测试](../../skills/swarm-signal/scripts/test_evaluation_catalog.py)、[覆盖审计测试](../../skills/swarm-signal/scripts/test_coverage_audit.py)、[使用量测试](../../skills/swarm-signal/scripts/test_usage_receipts.py)。计划通过不等于执行授权；声明记录齐全不等于真实试验经过独立测量。

### 给每个探索者的指令

把相同的冻结问题和硬条件交给每条路线；先要求各路线提交独立初始假设，再传递同伴发现。保留实际收到的原始响应。

> 独立研究已经固定的任务。在看到任何同伴方案之前，只发回你不同的初始假设、选定方法和计划采用的证伪测试。只使用分配给你的隔离工作区；不查看其他路线或隐藏验收数据。
>
> 发现可复现的新失败时，提供简短且准确的输入/配置、预期和实际输出、版本/摘要、影响条件及不确定性。不得广播源码或私有数据。实际收到已授权的同伴事实后，记录回执，运行测试，说明是重复、拒绝还是采用，将结果、命名测试和最终成果 SHA 绑定。
>
> 继续尝试真正不同且未测试的方法。只在真实授权的停止条件下停止，报告证据、限制和能取得的资源测量。

使用宿主原生的启动与通信工具，严格遵守用户已有授权。保存返回的真实任务 ID 和范围，不把逻辑路线名称当成运行中的宿主探索者。若启动结果未知，先查询宿主，再决定是否重新启动；不能因为重复点击或重试不确定请求而倍增任务。

### 人工/宿主中转使用的事实记录

以下是**供人阅读的工作表**，不是签名事件 Schema：

```text
运行 ID：<固定 run ID>
事实：<唯一且稳定的 fact ID> | 修订号：1
方法/条件/成果版本：<准确范围>
实际失败：<预期与实际结果、最小复现>
证据 SHA-256 / 已获准的引用：<实际字节>
置信状态：已观察或已独立复现
接收者：<已获授权的准确路线 ID>
警告：必须传达 / 普通，附理由
```

接收方记录实际收到的事实及回执、测试命令/结果、修改或重复、最终成果 SHA 和独立验证结果。简短状态通知不是回执。纠正时保留旧证据，明确被替代的修订版，不得静默重写历史。必须传达的警告若与接收方授权冲突，向有权限的运营者升级处理，不能自动广播。

## B5. 可选：本地认证传输

阅读[认证完成流程](../../skills/swarm-signal/references/certified-workflow.md)和第一部分 A3 的事件契约。可从 `skills/swarm-signal/scripts` 目录直接 import，也可为本地宿主进程设置明确的 `PYTHONPATH`。无需安装。

下面有意使用合成数据和临时环境，调用真实 Python 接口：**同一进程**中的两个客户端身份、随机一次性密钥、真实回环流量、实际读取合成证据文件。它**不启动模型，不证明密钥独立保管，不产生独立最终判定，也不签发证书**。

仅在获准使用本地套接字和临时文件时运行。

```sh
PYTHONPATH="$PWD/skills/swarm-signal/scripts" python3 -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from secrets import token_bytes

from auth_gate import sign_envelope, envelope_digest
from transport_gate import Server, Client

manifest = {
    "run_id": "local-demo-not-an-ai-trial",
    "workers": ["lane-a", "lane-b"],
    "verifiers": ["verifier"],
    "criteria": ["actual-test-required"],
    "candidate_worker": "lane-b",
}
keys = {a: token_bytes(32) for a in
        manifest["workers"] + manifest["verifiers"]}
chains = {a: (0, "0" * 64) for a in manifest["workers"]}

with TemporaryDirectory() as tmp:
    path = Path(tmp)
    evidence = path / "fixture.txt"
    evidence.write_bytes(b"synthetic scheduler counterexample")
    digest = sha256(evidence.read_bytes()).hexdigest()

    server = Server(path / "journal.sqlite", manifest, keys)
    address = server.start()
    try:
        clients = {a: Client(address, manifest, a, keys[a])
                   for a in manifest["workers"]}

        def emit(actor, kind, event_id, **fields):
            seq, previous = chains[actor]
            event = dict(id=event_id, run_id=manifest["run_id"],
                         actor=actor, kind=kind, **fields)
            envelope = sign_envelope(manifest, event, seq + 1,
                                     previous, keys[actor])
            answer = clients[actor].append(envelope)
            assert answer["status"] == "ACCEPTED", answer["status"]
            chains[actor] = (seq + 1, envelope_digest(envelope))

        emit("lane-a", "hypothesis", "ha", text="synthetic method A")
        emit("lane-b", "hypothesis", "hb", text="synthetic method B")
        emit("lane-a", "offer", "offer-1", fact="demo-fact",
             recipients=["lane-b"], evidence_sha256=digest)

        page = clients["lane-b"].feed(cursor=None, limit=100)
        assert page["status"] == "OK"
        offer = next(e["event"] for e in page["events"]
                     if e["event"]["id"] == "offer-1")
        assert "lane-b" in offer["recipients"]
        assert sha256(evidence.read_bytes()).hexdigest() == offer["evidence_sha256"]
        emit("lane-b", "receipt", "receipt-1", offer=offer["id"])

        next_page = clients["lane-b"].feed(cursor=page["cursor"], limit=100)
        assert next_page["status"] == "OK"
        print("Local synthetic offer/receipt round-trip; NOT CERTIFIED.")
    finally:
        server.stop()
PY
```

示例中的运营者按设计持有全部虚拟密钥。实际集成必须生成彼此不同的随机密钥，仅通过批准的机密渠道把指定的角色密钥提供给该角色。完整验证材料由可信日志运营者持有，证书签名密钥另行保管。切勿将真实密钥、审计历史、私密成果物字节、原始日志、公司信息或内部推理放入提示词、源码库或通用共享工作区。

### 实际事件传输和恢复

- 认证准确运行、角色、接收者与实际证据字节；用该角色自己的序列号和前序信封摘要签名真实事件。发送前保留完全相同的原始签名信封，便于重放。
- 追加状态 `ACCEPTED` 只表示日志接受，不表示同伴接收。`DUPLICATE` 表示相同事件已记录，不重复计数。`GAP` 表示缺失前序（也可能有待提交记录），应按顺序重放原始缺失签名事件。`REJECTED` 表示调用/记录失败或无法验证；应停止调查，不能替换身份或编造回执。
- 成功的 feed 页面只是观察到的响应；只有真正被指定的接收者能记录实际回执。保存并复用原样返回的不透明游标。游标不匹配或日志变化时保留观察、调查原因；未通过授权重放/恢复重新取得可验证前缀前，不能跳过历史。
- 本地进程无法共享回环时，授权的可信日志运营者可以使用 `Journal.append` 追加已保存的签名信封，通过工作区轮询。阅读 `journal_gate.py` 的直接接口，它与传输 Client 不同；不能称此为真实 TCP 或跨机器认证。
- 范围化 feed 是流量优化，不隔离已获授权使用全量事件日志或数据库的读取者。不得把秘密放进公共范围日志，再指望过滤器保护。参见第一部分 A5。

专门测试现有回环与认证功能：

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_transport_gate test_recipient_feed test_auth_gate test_journal_gate test_certificate_gate
)
```

这些测试用合成证据执行实际本地操作；通过说明代码行为符合测试，不代表新的真实 AI 运行。

## B6. 只有真实证据才可申请并验证认证

只有具备认证协议、实际接收提议、独立验证处理记录，并检查准确最终成果的宿主，才能报告认证完成。宿主在共享开始前固定本次运行清单，满足所有定向义务。没有适当交换证据的真实任务仍可能**作为交付物成功**，但指定证书门可能无法通过。绝不能为了符合结构编造回执或通过判定。

在单独限制访问的运营者工作区准备真实文件：

- `manifest.json`：准确运行及角色；参见 A3 Schema。
- `journal.sqlite`：真实现有的持久化认证日志。
- `keys.json`：所有注册角色 ID 与十六进制密钥完整映射；仅可信日志/证书运营者访问。
- `verifier.hex`：独立证书密钥，十六进制，至少 32 字节，与任何角色密钥均不 HMAC 等效。
- `candidate.bin`：实际完成的成果物，非空，最多 1 MiB。其摘要应与签名候选、相关处理记录和独立判定一致。
- `evidence/`：实际引用证据字节，文件名只能为小写 SHA-256（无扩展名、符号链接或额外项目）；每个非空且最多 1 MiB，总计最多 16 MiB。运营者必须核实内容和测试，不是只核对文件名。
- `completion.json`：新的独立证书输出路径，不可覆盖或别名指向输入、证据、SQLite 旁路文件或现有证书。

从源码根目录运行下述准确 CLI；文件路径应指向受限运营者工作区，并替换为真实批准的路径：

```sh
python3 -B skills/swarm-signal/scripts/certificate_gate.py issue \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json

python3 -B skills/swarm-signal/scripts/certificate_gate.py verify \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json --expected-run YOUR_FIXED_RUN_ID
```

只有验证者控制下的零退出码及预期运行、准确成果物、证据、日志对应的 `{"status":"PASS"}`，才构成工作流程标记 **CERTIFIED** 的依据。该门只证明信任边界内的指定结构和认证历史重放；不证明真实独立模型执行、理解内容、提供商计费、外部权限、后续发布或实际取消成功。不能导入早期运行的证书。

核心验证门只能知道已记录的提议，不知道所有本应出现却没记录的警告。对于独立声明了预期强制警告对的流程，使用由宿主固定的预期计划，以及可选[警告对账](../../skills/swarm-signal/scripts/warning_reconciliation.py)、[预期完成门](../../skills/swarm-signal/scripts/expected_completion_guard.py)。结构证书不能代替警告覆盖检查；待处理、未发送或未知义务必须保持可见。

真实输入不可获得时，仍交付有用工作，但认证状态标为 **UNVERIFIED**。若输入存在但验证失败，报告具体阻塞条件，不得重写历史、删除检查或降低验收门槛。

## B7. 可选组件：单独验证

### 失败交换与本地优先级规划

这是建议性协调原型。在仓库的临时副本中隔离验证：

```sh
(
  cd tools/failure-exchange
  export PYTHONPATH="$PWD/../../skills/swarm-signal/scripts"
  python3 -B tests.py
  python3 -B -m unittest -v test_priority_delivery test_deadline_plan_guard test_warning_deadline_strategy test_deadline_experimental
)
```

这里需要明确设置 `PYTHONPATH`。可选的 `benchmark.py` 使用合成内容，不能从它推断网络或模型性能。除非正在评估可选策略，否则保持默认 `legacy` 规划。`warning_deadline_fast` 维持强制警告的优先级，`deadline_experimental` 只用于离线比较，可能将普通记录排在已过期警告前。它们都不会修改实际接收者、读取私密证据、发送真实消息或赋予停止权限。见[失败交换](../../tools/failure-exchange/README.md)。

### 批量接收者资格审查

可信宿主代码可以调用：

```python
from recipient_batch import review_batch

# data, operator_keys and each query are prepared by an authorized,
# trusted host using actual signed data and independently authenticated inputs.
# Every query is (offer_id, recipient, scope, expected_scope_sha256, payload_hex).
results = review_batch(data, operator_keys, queries)
```

其中变量必须由运营者提供，不得填入猜测的身份或其他接收者的凭据。完整不可变审计快照仅检查一次，但每条查询仍独立检查范围和负载。只向对应调用者返回相应结果。`READ_PREFLIGHT_PASSED_UNVERIFIED` 不代表真实访问或传递。旧单次查询 API 保持不变。

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_recipient_eligibility test_recipient_batch
)
```

见[准确接口契约](../../skills/swarm-signal/references/recipient-batch.md)。

### 可选原生路由投影

默认 Python 不需要 Rust。仅在已有可信 Linux x86_64 Rust 编译器、可丢弃的已审查源码副本中，并具有构建原生代码权限时运行：

```sh
sh tools/native-route/build.sh
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/opt_in_test.py
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/cap100_contract.py
```

`SWARM_NATIVE_ROUTE=1` 只对本次调用启用原生选项；不设置时默认 Python。条件不支持或运行出错时回退到准确 Python 投影，不能只凭摘要推断二进制可信。参见[原生路由契约](../../tools/native-route/README.md)。

当前完整快照的可选 Rust **preflight 包装器与源码不匹配**：内嵌较早的 63 文件 Python 源码清单，最终接收者批量源码包则是重新生成的 147 条脚本清单。设计上它应该在不匹配时拒绝。[历史 preflight 指南](../../tools/swarm-preflight/README.md) 仅描述匹配固定清单时的离线构建及诊断，不得据此声称更大的新快照已验证。需要单独授权、审查重新生成的清单和内嵌 SHA/数量，并重新执行准确测试。默认 Python 仍可用；不能绕过不匹配。精确摘要见 A8。

### 可选观察 pods

将准确授权的接收者分组为 pods，可以减少根观察者负载，但已发布的合成比较中增加了整个系统的序列化流量。它不是替代路由 ACL，也不是实际传递证明。只有实测根观察者负载确实是瓶颈且证据检索完整时，才有理由采用。

```sh
(
  cd tools/pod-coordinator
  python3 -B -m unittest -v
  python3 -B benchmark_pods.py
)
```

见[pod 设计与限制](../../tools/pod-coordinator/README.md)。

## B8. 测量实际收益，而不是先假定有所提升

严肃的对照实验应冻结：

- 相同的成果物/源码与问题难度；
- 相同验收测试，并保持独立留出案例、评价者身份和评价预算；
- 在可行时使用相同模型及版本、资源/时间预算和工具权限；
- 准确的独立执行顺序或成对实验流程；
- 所有计划试验，包括失败、取消及超时，都纳入正确分母。

设三个组：强单体、独立 Best-of-N、证据共享组。独立探索者必须先固定初始假设，再共享。只传递相关新证据和警告，把独立发现的重复事实、拒绝、证实有用的修改与待处理项区分开。有条件时记录通信负载、实际传递和处理结果。

输出质量、验收率与运行耗时、达到独立通过的时间、模型/验证/协调总资源、估算费用/实际费用、人工介入分别报告。本地软件基准须注明工作负载、硬件、重复次数、准确对照及测量范围，再报告 CPU/墙钟时间、内存。不能将程序运行时间转换为大模型推理费用。未获胜路线可能提供有用证据，应分类记录实测贡献，而不是把非获胜者一律视为浪费。

仅面向本地合成工作负载，从仓库根目录运行的可复现命令：

```sh
python3 -B tools/scale-bench/transport/bench_transport.py --source-dir skills/swarm-signal/scripts --repeats 3 > transport.json
python3 -B tools/scale-bench/supervisor/bench_supervisor.py --source-dir skills/swarm-signal/scripts --repeats 3 > supervisor.json
python3 -B tools/scale-bench/evidence/benchmark.py --base skills/swarm-signal/scripts > evidence.json
```

在授权临时工作区一次运行一个基准；结果文件可能包含测量数据。阅读全部失败和缺失测量，不把不同分母作为相同分母比较。见[规模测试范围](../../tools/scale-bench/README.md)和第一部分 A7 的证据。

## B9. 故障排查与诚实的回退

| 现象 | 检查与下一步 |
|---|---|
| 没有探索者工具或并发名额不足 | 使用 Skill 完成一个有用尝试或书面方案；不造假、不新增账户、不超限 |
| tools/failure-exchange 下模块 import 失败 | 采用上文准确的仓库相对 `PYTHONPATH`，不需要安装包 |
| 本地套接字/子进程不获准 | 使用已授权的提示词/共享工作区方法或允许的测试；注明实时传输测试不可用，不得规避沙箱 |
| 角色或清单不匹配、密钥错误、信封字段异常 | 核对运行 ID、准确清单、角色密钥保管、规范化摘要和事件 Schema；保留原事件，不生成冲突身份 |
| 日志启动时有缺口或损坏 | 通过可信运营者恢复完全相同的原始签名事件前缀，调查存储一致性与源码身份；不能删除/重建活跃日志以取得通过 |
| feed 游标被拒绝 | 检查角色/运行、此前保存的不透明游标和历史；恢复已验证前缀，不能跳过未知页面 |
| 提议已计划/已发送但无回执 | 仍为待定/未知，只有按宿主幂等流程重试并观察真实接收方确认才可更新 |
| 找不到证据范围或负载 | 保持资格 UNKNOWN，取得合法的宿主固定范围及实际证据字节；警告不能推翻权限 |
| 证书 issue/verify 返回 BLOCKED | 检查待补缺口、实际成果摘要、全部声明的验收项、每名接收者的回执/处理/判定、准确证据集和密钥、独立证书密钥和预期运行 ID；真实验证成立前保持 UNVERIFIED |
| 原生源码/成果或 preflight 不匹配 | 使用默认 Python，不加载未验证二进制、绕过源码固定信息；当前 preflight 包装器需要单独审查重新生成 |
| 已选出获胜者但宿主状态未知 | 记录准确真实任务 ID，查询宿主并通过授权原生机制停止；不假定已停止、不启动重复任务、不报告已部署 |
| token/费用/提供商版本不可获得 | 记录 UNKNOWN 和原因，已测小计分开；零不是替代值 |
| 更多 AI 未使成果变好 | 重新检查独立性、问题难度、固定预算下的深度、通信开销和下一条高价值假设；使用实际效果最好的方法，不为了更大 Swarm 而扩大 |

如果正在操作一个兼容的本地现有**竞争数据库**（不是任意日志文件），只读 CLI 可显示其已观察到的投影视图：

```sh
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact report
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact pending
```

替换路径；CLI 不会创建不存在的数据库。其有限的脱敏功能只隐藏目标/证据/摘要字符串，输出仍可能含敏感信息，必须审查。这是本地完整性/观察，不是全局审计或外部宿主状态。见[事件层设计与 CLI](../../skills/swarm-signal/references/event-layer.md)。

## B10. 用有价值的成果结束运行

推荐简洁的完成报告：

```text
交付：实际成果物和准确 SHA-256。
状态：可用 / 受阻 / 待处理；另列 CERTIFIED 或 UNVERIFIED。
验收：实际验证者、固定测试、通过/失败证据。
贡献：有价值的独立发现、已应用的同伴事实、重复、拒绝/未知/待处理事实。
测量：指定基线、质量、已测耗时/资源、缺失值。
真实宿主状态：探索者任务 ID、实际观察的停止/剩余工作。
下一步：授权的集成操作，或具体剩余阻塞条件。
```

发布、外部消息、生产修改、许可证和费用，都应与技术成功分开，遵守所有者的授权。本仓库的工具不会自动赋予这些权限。

当成果已经有用、达到适当程度的真实验证并交付给用户时，方法就完成了使命。不要只是为了增加得分或合理化探索者的数量而继续工作。
