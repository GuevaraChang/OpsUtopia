# 运行、部署与密钥

## 本机

Python 3.12+，`python -m opsutopia.server`；默认绑定 127.0.0.1:3001。`HOST`、`PORT`、`OPSUTOPIA_DB` 可在环境配置。程序不自动加载 .env，避免误把示例密钥当作实际环境。

DeepSeek 的请求地址固定为官方 `https://api.deepseek.com/chat/completions`，前端不能任意改 endpoint。模型可配置。当前默认模型根据开发时官方文档选用 deepseek-flash；用户可按自己账号可用模型修改名称。

UI 密钥仅保存在当前进程的会话字典；环境变量密钥可供所有已获准访问的浏览器会话使用。API 从不回显密钥，不写 provider 原始错误，不写请求体日志。会话配置在重启时丢失是有意行为。

## 容器

复制 `.env.example` 为 `.env`，设置 DEEPSEEK_API_KEY、DEEPSEEK_MODEL、OPSUTOPIA_ACCESS_TOKEN，再运行 `docker compose up --build -d`。容器以非 root 用户运行，数据保存在 opsutopia-data 卷。默认只向主机回环地址映射端口。

不要把 `.env` COPY 进镜像。不要在 Dockerfile 中设置真实 key。已有数据库和签名密钥应备份；只复制 SQLite 而丢失签名文件，会导致原浏览器无法证明对局所有权。

## 外部访问

本版本面向个人实验，不是开放公共托管服务。外部访问需 HTTPS 反向代理、足够长的 OPSUTOPIA_ACCESS_TOKEN、合理请求体/连接限额，并禁用代理层请求体及 Authorization 日志。只有预览隧道/端口配置实际存在时才有远程可访问链接；云工作区的 localhost 不是用户电脑的 localhost。

反向代理应保留 Host，并正确设置 X-Forwarded-Proto=https。登录 cookie 与游戏会话 cookie 使用 HttpOnly、SameSite；游戏会话在 HTTPS 代理下附带 Secure。不要在不可信网络明文传输 API key。

访问口令是单实验室入口，不是生产多租户账号。它没有逐用户速率限制、密码重置或组织 RBAC。多个合法访问者仍可各自消耗环境密钥额度，务必设置模型服务商侧费用限额。

## 请求与数据

每局 80 次模型请求，每次最大输出 1600 tokens、65 秒超时。无效工具最多一次纠正；没有自动无限重试。新建/分支拥有新请求额度，因此此限制不能替代账户预算。

真实对局内容会发给 DeepSeek，包含岗位上下文、当前制度和操作证据。只输入可发送到模型服务商的数据。Tokens 显示来自 usage；错误响应若未提供 usage，不能推断实际收费为零。

## 备份

停止服务后备份整个 data/ 最简单。在线备份请用 SQLite backup API，避免遗漏 WAL 中的最新写入。data/ 包含完整对话和实验记录，按私有资料处理。

无跨设备恢复口令或存档导入接口；同一浏览器 cookie 与服务端签名密钥共同维持对局访问。JSON 导出用于分析，不包含 API key，也不是可直接导入的存档包。

## 故障处理

401：密钥或部署口令无效；402：余额不足；429：模型限流；502：模型超时、空 JSON、格式异常等。错误不会自动制造岗位发言。重新推进前先确认界面计量；请求可能已在服务商侧产生费用。

409 表示同一对局正在执行其他写操作。等待当前请求结束，刷新后重试。

密钥泄露时在服务商处撤销，替换环境或会话配置；不要把新密钥写进 issue、PR 或仓库。
