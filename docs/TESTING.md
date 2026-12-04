# 验证说明

## 快速检查

```bash
python -m unittest discover -s tests -v
python -m compileall -q opsutopia
node --check web/app.js
```

单元测试覆盖真实交付、功耗超载、迁移后重新验收、角色工具、私有信息、历史制度、证据校验、重复监察、申诉和撤销、请求上限、失败不推进、人工/AI 控制切换、会话隔离和分支。

测试中的 fake provider 仅用于验证契约和异常路径，不作为 AI 自主博弈质量的证据。真实 DeepSeek 检查单独执行，消耗费用，正常 CI 不需要密钥。

## 浏览器检查

需要 Node.js、Playwright 和 Chromium。可以在独立开发环境安装 `npm install --no-save playwright`，随后 `npx playwright install chromium`。启动应用后：

```bash
OPSUTOPIA_URL=http://127.0.0.1:3001 node tests/browser.cjs
```

检查人工创建、五岗行动、制度发布、分支、重载存档、文本转义和移动窗口。默认使用 Playwright Chromium；系统 Chromium 可通过 CHROMIUM_PATH 指定。浏览器测试不调用真实 API。

## 真实模型验收

观察角色是否真正调用专业操作，不能把“我立即执行”的聊天当作执行成功。关键验收包括：所有行动来源为真实 ai；设备状态实际变化；最终 verify 通过；监察给出的证据 ID 存在；出错不会伪造进展。

单次成功不保证后续采样必然成功。模型会争论、等待、过早操作或误解制度；这属于需要观察的组织行为，但非法操作不能穿透权威世界。对无效行动最多提供一次纠正反馈。

## 当前未验证或不保证

Docker 镜像已在开发环境完成构建与启动检查，部署平台仍需复核；没有宣称跨浏览器多人、生产大并发、严格制度因果推断或真实设备协议仿真。外部预览是否可达需独立检查配置与服务。

## v0.2

先安装 requirements.lock。新增测试覆盖 FastAPI 请求、后台任务、幂等键、重启中断、版本比较、事件分页、跨场景角色、文档审阅/异议/修订失效、显式制度采纳、工单归属与依赖。

性能样本为临时数据库中的合成负载，不消耗模型、不代表公网吞吐：60 局 × 101 条事件，100 次顺序列表读取及 100 次 50 条事件读取。记录 p50/p95，并明确开发机器和 SQLite 单实例限制。脚本见 tests/benchmark.py。

非运维共识成果浏览器回归：`CHROMIUM_PATH=/usr/bin/chromium node tests/consensus.cjs`（路径按本机配置，未指定则使用 Playwright 自带 Chromium）。

角色配置浏览器回归：`CHROMIUM_PATH=/usr/bin/chromium node tests/governance.cjs`。覆盖预设、文本/权限/数值修改、跨岗位编辑、保存刷新、草稿恢复、文本转义和手机宽度。

## v0.4 自动运行与地图

`python -m unittest discover -s tests -q` 包含CR范围、修订失效、有效期、监察制绕过留痕、预算分柜、自动多行动、在途暂停与会话隔离。`node tests/api-response.cjs` 检查网关HTML和认证错误。

地图自动运行的浏览器回归使用隔离假模型，不消耗真实API：终端一运行 `python tests/village_server.py`，终端二运行 `OPSUTOPIA_URL=http://127.0.0.1:3003 node tests/village.cjs`（需要Playwright和Chromium；可设置CHROMIUM_PATH）。检查五岗地图、公开计划、真实事件文字、后端自动运行、刷新恢复、暂停、流程配置和手机宽度。假模型仅是测试fixture，不作为游戏的离线回退角色。

`OPSUTOPIA_URL=http://127.0.0.1:3001 node tests/workflow.cjs` 可在普通服务上验证正式流程表单，不调用模型，会创建一局人工测试实验。
