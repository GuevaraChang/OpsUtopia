# OpsUtopia · 运维乌托邦

**Better rules. Better ops.** 一个可观察、可介入、可扩展场景的多 Agent 协作沙盘。

角色可以由真实 AI 或人接管。他们查询虚拟业务系统、创建工单、协商、采取行动，并形成独立的方案、决议、制度草案与流程。你可以看到公开计划、对话、工具结果、异议、修订、共同确认和监察证据，不展示模型内部思维链。

![协作地图](docs/screenshots/village.png)

截图来自真实 DeepSeek 分柜变更对局；地图是事件表现层，不是物理施工仿真。

## 快速运行

需要 Python 3.12+，v0.2 起实际使用 FastAPI / Uvicorn / Pydantic。依赖锁定在 requirements.lock。

```bash
git clone https://github.com/GuevaraChang/OpsUtopia.git
cd OpsUtopia
python -m venv .venv
# Linux / macOS
. .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m opsutopia.server
```

本机打开 `http://127.0.0.1:3001`。在「模型设置」输入自己的 DeepSeek key，或启动前配置环境变量 DEEPSEEK_API_KEY / DEEPSEEK_MODEL。默认模型 deepseek-flash。UI 输入的 key 只保留在服务端当前会话内存，不写浏览器存储、Git 或导出。程序不自动加载 .env；Docker compose 使用 env_file。

可使用「自动运行至结束」在后端连续推进，刷新可恢复观察；「协作地图」展示小人随真实消息和操作移动。新玩法与边界见 [v0.4 玩法说明](docs/PLAY_V04.md)。

## 你可以看见与参与什么

- **协作现场**：公开对话、专业判断、查询结果、真实操作、失败反馈及观察者指令。
- **共识与工单**：独立文档的完整正文、证据、逐岗意见、修订历史；工单责任、依赖、状态与履历。
- **角色与机制**：逐岗编辑目标、专业底线、可谈判条件、自主范围、工具授权、资源范围与工作点；配置承诺、定向信任、维护债务和监察扣分上限，支持预设、JSON 导入导出与版本历史。
- **制度实验**：自然语言制度，版本明确；AI 共同确认的制度仍由玩家显式采纳后生效。
- **监察裁决**：模型引用证据提出疑点；人工确认、申诉和撤销，不能用新制度追溯处罚。
- **复盘对照**：自动存档、实验分支与 JSON 导出；文档还可导出 Markdown。

AI 的消息不等于操作完成。方案不会由界面自动伪造为共识；所有指定岗位必须支持同一版本，没有未解决异议，才能共同确认。修订后支持意见失效，旧版意见仍保留。

## 内置场景

| 场景 | 岗位与实际机制 |
|---|---|
| 数据中心 · 变更议事厅（推荐） | 预算1100、分柜权衡、执行工单、条件审批、协商修订与有限工作点 |
| 数据中心 · 周五扩容 | 网络、安全、系统、动力、总管；容量、预算、设备安装与验收，加通用工单/文档 |
| 产品工作室 · 一起发布 | 产品、设计、研发、测试、合规；通用工单、发布方案、流程与制度审阅，无机柜/网络工具 |

新建实验可选择场景。公开目标与岗位情报不同，Agent 通过查询和交流协作；真人可以接管任一岗位。AI 使用持久 ready 队列，消息/状态变化唤醒相关角色；人工模式保留轮流扮演。模型请求通过持久后台任务执行，刷新不会重发请求。

## 开源扩展与架构

```text
web/                     观察与介入界面
opsutopia/asgi.py         FastAPI 传输、安全边界、命令与后台任务接口
opsutopia/server.py       应用用例；旧 HTTP 适配器保留兼容测试
opsutopia/core/           通用协作、调度、任务执行、协议和关联追踪
opsutopia/domains/        运维 / 通用协作领域适配器及注册表
opsutopia/scenarios.py    场景加载、验证、存档兼容
scenarios/*.json          角色、目标、制度、共同确认范围、周期上限
opsutopia/agents.py       模型适配与岗位/监察提示词
opsutopia/storage.py      SQLite、版本比较、事件索引、任务幂等与恢复状态
```

只改组织、目标与制度，可以新增 coordination 场景 JSON。新增物流库存、电力或其他实际机制，需要实现并注册领域适配器，不能只改 prompt 冒充真实仿真。场景配置随存档保存，修改场景文件不会改写已有对局。

网络场景已内置「协作自治」「审慎治理」「紧缺交付」三套可修改预设。先进入「角色与机制」载入草稿，检查后发布才生效。

详细阅读：[角色与长期机制配置](docs/CONFIGURATION.md) · [v0.2 架构与成熟方案参考](docs/ARCHITECTURE_V2.md) · [场景扩展指南](docs/SCENARIOS.md) · [设计理念](docs/DESIGN.md) · [部署](docs/OPERATIONS.md) · [验证](docs/VALIDATION.md)。

当前实际采用 FastAPI/Uvicorn/Pydantic；研究了 LangGraph、Temporal、Mesa 与 OpenTelemetry 的相关模式，但**没有把它们列为已集成的工作流/仿真平台**。具体取舍、已实现能力和迁移触发条件在架构文档中列明。

## 运行边界与成本

这是可恢复的**单实例个人实验室**，不是已完成的分布式多人服务器。一个进程、两条后台执行线程、最多 64 个排队/执行任务；同一世界串行提交。SQLite 状态比较和任务索引保护写入，不应启动多个 Uvicorn worker 共享此执行器。

每局最多 80 次模型请求（失败也计数），最多一次纠正，不静默切换到预写角色。上下文按预算选取摘要，正文可按对象查询；监察分批处理。Token 计量来自 provider usage，不是费用账单。

运行中的模型调用遇到服务重启会标记 interrupted，不自动重放可能已经收费的请求。刷新核对世界状态后再决定是否重新推进；不承诺外部 API exactly-once。

没有跨浏览器多人房间、真实网络设备连接、完整 ACL/到期执行、施工时长物理仿真、统计制度因果推断或完整事件溯源。跨场景扩展不代表任意现实世界模型已经存在。

## 检查与 Docker

```bash
python -m unittest discover -s tests -v
node --check web/app.js
# 可选浏览器检查（需要 Node、Playwright、Chromium）
OPSUTOPIA_URL=http://127.0.0.1:3001 node tests/browser.cjs
```

```bash
cp .env.example .env
# 填入 key 和私有访问口令，切勿提交
docker compose up --build -d
```

compose 默认仅映射本机 127.0.0.1:3001。外部访问须配置 HTTPS 和 OPSUTOPIA_ACCESS_TOKEN；不要将个人实验服务裸露为公共 API。data/ 中的数据库及签名密钥应一起备份。发给 DeepSeek 的内容包括虚构对局、制度与证据，请勿输入不适合交给模型服务商的数据。

MIT License。
