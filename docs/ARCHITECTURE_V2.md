# v0.2 架构：通用协作引擎与场景包

## 决策与成熟方案参考

本轮不是把业务硬编码继续堆进 HTTP handler。采用模块化单体与端口/适配器边界，在单实例内先验证场景复用、后台执行与可观察性。

| 方案 | 借鉴或使用的部分 | 当前状态 |
|---|---|---|
| [FastAPI](https://fastapi.tiangolo.com/async/) / Uvicorn / Pydantic | ASGI 接入、同步 I/O 离开事件循环、命令校验与 OpenAPI | 实际依赖，requirements.lock 锁定 |
| [LangGraph Persistence](https://docs.langchain.com/oss/python/langgraph/persistence) / [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) | 持久状态、人工介入与恢复点的设计参考 | 未安装 LangGraph，不宣称拥有它的完整持久图执行能力 |
| [Temporal Activities](https://docs.temporal.io/activity-execution) | 外部调用应作为副作用管理，区分任务与执行结果，谨慎重试 | 当前采用受限持久任务适配器；分布式部署时评估 Temporal 或成熟任务队列 |
| [Mesa](https://mesa.readthedocs.io/stable/overview.html) | 模型、调度、分析与可视化分离，离散事件激活 | 设计参考，未依赖 Mesa |
| [OpenTelemetry traces](https://opentelemetry.io/docs/concepts/signals/traces/) | 使用关联 ID 追踪操作链 | 事件含 trace_id；不是已接入 Collector 的完整 OTel 仪表化 |

不把“参考某框架”写成“已经集成该框架”。当前任务执行器只承诺单进程、两条执行线程、持久队列和安全中断状态；不自行实现通用分布式工作流引擎。

## 模块分层

```text
web/                      通用观察、工单、文档、制度、监察 UI
asgi.py                   FastAPI 传输、安全边界、任务接口
server.App                应用用例；legacy HTTP adapter 仅兼容旧测试/客户端
core/jobs.py              有界后台执行（2 workers，64 个等待/运行任务上限）
core/scheduler.py         持久 ready 队列、定向唤醒、防止饥饿
core/collaboration.py     通用工单、文档、审阅、修订、共同确认和制度采纳
core/contracts.py         模型、存储与领域适配器协议
world.py                  共同状态、公开计划、制度与监察；保留旧导出兼容
scenarios.py + scenarios/  场景包加载、验证与存档嵌入的版本快照
domains/                  已注册领域适配器：datacenter / coordination
agents.py                 模型适配器；领域提示词与通用协作提示词
storage.py                SQLite、CAS 版本、索引事件、持久任务
```

领域适配器提供 tools、candidates、initialize、observe、execute、summary。新领域需要新的资源机制时实现适配器并在启动时注册；仅修改角色、制度、目标和共同确认范围时，可以新增 coordination 场景 JSON，无需改协作引擎。场景文件不包含可执行 Python，客户端不能提交任意模块路径或 SQL。

已实现第二个场景 product-studio：产品、设计、研发、测试、合规。它不借用网络/机柜的名字，只有通用协作工具，运维安装命令根本不在它的工具目录中。

## 协作成果的真实性

D1… 是独立对象，不是对聊天的幻觉总结。包含完整正文、类型、版本、引用证据、逐岗意见和修订历史。只能代表当前执行岗位审阅。修订会清空当前意见，历史意见仍可查看。所有指定岗位支持且无异议才能 publish。policy 成果还需玩家显式采纳，并记录文档版本和新制度版本。

T1… 是具有承办人、依赖、状态与历史的协作工单。只有承办人能更新执行状态，依赖未完成不能报告完成。工单“done”是岗位报告，不会替代领域适配器的实际验收。

## 调度与人工介入

人工模式仍按岗位顺序，便于同一人扮演多个岗位。AI 模式用 ready 队列：定向消息/任务唤醒相关角色；文档变更与世界变化通知参与者；查询返回后角色保留后续行动机会；等待且没有新事件的角色不持续消耗模型调用。

这不是各 Agent 同时无限运行的线程模型。单一世界内仍串行提交事实变更，不同世界可由两条后台执行线程处理。逻辑周期按累计岗位行动计数，和模型响应的真实秒数不同。尚未实现耗时施工、真实时间推进与并行方案提交。

## 持久任务与恢复语义

POST /api/runs/{id}/jobs 带 Idempotency-Key，快速返回任务 ID。GET /api/jobs/{id} 返回状态，GET /api/runs/{id}/jobs 可在刷新后发现仍在运行的任务。

- 同一请求键重发返回同一任务；键用于不同命令则拒绝。
- 同一世界最多一个 queued/running 后台任务，数据库唯一索引约束。
- 排队时保存 expected_revision；执行前世界若已变化则拒绝旧命令。
- 调用模型之前持久化请求次数。失败不会编造发言，不推进岗位。
- 进程重启后，running 标记为 interrupted，不自动重放可能已收费的模型调用。queued 可重新领取。
- 存在“世界已提交、任务状态未更新即崩溃”的窗口，界面需刷新核对世界；不宣称外部模型请求 exactly-once。
- 暂停在当前请求完成后生效，尚不支持服务商在途请求取消。

## 数据与性能边界

runs 保存带 revision 的快照；更新需比较旧 revision，防止旧快照覆盖。events 是独立索引表，支持按游标每次最多 100 条查询。列表只读摘要列，不解析每局完整 JSON。现阶段不是完全事件溯源：不能从任意历史事件自动重建全部状态。

Agent 上下文只选近期事件、有限工单、当前文档摘要与自己的计划。完整正文保留在世界中，通过 query 按需获取。长文本标明截取，模型不能把摘要当作完整审阅证据。provider 对总上下文设硬上限，监察每批最多推进 30 条新事件，保留少量前文。

目前每局最多 80 次请求、40 份文档、100 个工单，场景最多 12 岗、100 周期。SQLite 写入仍串行，快照体积随本局内容增长。仅可部署一个应用进程；不使用多个 Uvicorn worker 共享这个 SQLite 执行器。

## 扩容路径与触发条件

| 需求 | 改造 |
|---|---|
| 多应用实例或独立 worker | PostgreSQL、事务领取/租约、持久队列适配；移除进程内锁依赖 |
| 数百/数千 Agent 持续运行 | 共享限流、模型并发额度、队列公平性、分层摘要与检索 |
| 跨进程长工作流、复杂重试 | 评估 Temporal，或 LangGraph checkpoint + 成熟任务执行器；外部副作用须有幂等策略 |
| 多人游戏 | 账户、房间、岗位占用、广播和冲突恢复 |
| 精细物理模拟 | 新 DomainAdapter、状态模型与对应可视化；不是只换 prompt |
| 全链路监控 | 实际 OTel SDK spans / Collector / 指标与告警，敏感文本默认不采集 |

这些是接口与迁移规划，不是已经完成的分布式特性。
