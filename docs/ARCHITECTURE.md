# 代码与数据流

## 选型

第一版使用 Python 标准库 HTTP 服务与 SQLite，前端为无构建步骤的原生 JavaScript。目的是让首个用户可以直接运行、读懂与修改。运行时零第三方依赖；开发浏览器检查才需要 Playwright。没有把进程拆成微服务，模块边界为以后替换 HTTP 层和引入异步 worker 保留空间。

## 一次行动的完整路径

1. `web/app.js` 根据当前岗位，调用 `/api/runs/{id}/step` 或 `/action`。
2. `server.Handler` 验证会话、请求体、来源与接口，`App.api` 验证对局所有权。
3. `Store.mutation` 对同一对局加非阻塞互斥锁，重复写入返回 409。读取仍能看到上一次已提交状态。
4. 人工操作直接进入 `world.execute`。AI 操作先消耗一次请求额度，再调用 `agents.actor_decision`。
5. `world.actor_view` 构造当前岗位上下文，隐藏未公开的实际容量。`ready_actions` 对世界副本预检查可用工具，辅助模型理解操作条件，不替模型选择方案。
6. `DeepSeek.complete` 请求官方 Chat Completions 与 JSON 输出模式。API key 仅进入 Authorization 请求头。
7. AI 返回 `action`。先在副本预检查；无效时加入明确反馈，最多再请求一次。不存在任意 shell、eval 或远程代码执行工具。
8. `world.execute` 验证工具/字段/岗位能力/预算与实际状态，在世界中执行并追加事件。
9. 推进岗位游标；五岗完成后增加一轮。SQLite 保存整个世界快照，前端重绘。
10. 请求失败不推进岗位，不编造消息；失败尝试及已返回的 token 使用量保留。

## 核心数据

`World` 保存 id、round、cursor、status、budget/spent、roles、racks、assets、events、policies、policy_history、findings、calls/tokens、humans 和 parent。

- `assets`：两台业务节点及其位置、预约、网络、基线、访问策略、验收状态。
- `events`：有序 ID（E1…）、轮次、执行角色、行动、结果、来源和制度版本。
- `policy_history`：每版条款副本及生效的事件边界；旧版不会被覆盖。
- `findings`：监察证据、条款、版本、建议扣分、裁决状态、申诉、裁决历史。

SQLite `runs` 表的 `owner` 是签名会话对应的随机 ID。任意会话不能仅凭知道对局 ID 获取其他会话的保存数据。cookie 签名密钥随数据持久化。

## 监察路径

`/audit` 将制度历史、世界和事件交给独立监察提示词。`world.register_findings` 验证事件确实存在、被监察角色确实参与、条款存在、所有引用证据适用该版本，且不重复现有相同证据组合。`/decision` 采用差额方式撤回旧处罚、应用新处罚，从而保持重新裁决幂等。

程序可以验证“证据是否存在及是否适用”，无法完全证明 AI 的自然语言推断正确。人工裁决与申诉是设计中的必要环节。

## 界面

`index.html` 定义四个页面及可访问的原生 dialog；`style.css` 提供响应式侧栏、岗位卡、事件流和机柜状态；`app.js` 处理请求、视图渲染、接管、制度发布、证据跳转和复盘。

所有来自模型、玩家、制度和持久化数据的文本在插入 HTML 前转义。DOM 使用 `textContent` 或 `esc`。CSP 不允许外部脚本或内联脚本。没有外部字体、图片、CDN 或追踪代码。

## 接口速查

| 方法与路径 | 功能 |
|---|---|
| GET /health | 最小健康检查 |
| GET /api/bootstrap | 岗位、工具、对局列表和无密钥配置状态 |
| POST /api/config | 当前浏览器后端会话的模型/密钥配置 |
| POST /api/login | 配置部署口令时登录 |
| POST /api/runs | 创建实验 |
| GET /api/runs/{id} | 当前世界与指标 |
| POST …/step | 当前 AI 岗位行动 |
| POST …/action | 当前人工岗位行动 |
| POST …/control | 调整人工接管岗位 |
| POST …/policies | 发布新制度版本 |
| POST …/audit | 独立监察 |
| POST …/decision | 确认/驳回/重新裁决 |
| POST …/fork | 从当前状态创建分支 |
| POST …/finish | 结束岗位执行，保留复盘能力 |

## 如何修改

新增岗位：修改 `ROLES/ORDER` 与工具岗位能力，并检查轮次和界面容量。

新增行动：修改 `ACTION_INFO`、`execute`、`actor_view` 的目标生成与状态前置检查、前端 `actionTargets`，补上失败和成功测试。

新增制度：UI 发布即可；若要把制度变成确定性的实时技术控制，需明确区分其与自然语言监察的关系，再扩展权威世界。

替换模型：优先保持 provider.complete(system,payload) -> (JSON, usage) 契约；不要让模型直接持有数据库句柄。提示词保存在 agents.py，可独立调整并通过真实模型评估。

扩展多人：需要真正账户/房间/岗位所有权、事件广播、并发冲突解决；当前随机浏览器会话不是多人房间协议。

## 并发与部署限制

当前单进程、线程式 HTTP、同步模型调用。锁仅在当前进程有效，不应直接运行多个副本共享同一个 DB。模型超时 65 秒；暂停不取消已发送请求。后续长会话应采用持久化任务队列、取消令牌和流式进度，而不是无限增加 HTTP 超时。

> v0.2 已引入成熟 ASGI 框架、通用协作模块、场景适配器与后台任务。本文保留 v0.1 设计背景，当前结构以 [ARCHITECTURE_V2.md](ARCHITECTURE_V2.md) 为准。
