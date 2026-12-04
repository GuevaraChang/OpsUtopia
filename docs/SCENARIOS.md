# 开源扩展：添加你自己的场景

## 只改变组织与目标

1. 复制 scenarios/product-studio.json 为一个新文件，如 community-event.json。
2. id 与文件名一致，使用小写字母、数字与连字符。
3. domain 保持 coordination；定义 2—12 个岗位，设置 name/person/initial/color/goal/private。
4. 编写 brief、policies、required_reviews 与 max_rounds。
5. 重启服务后，新建实验的场景列表会列出它。

旧对局嵌入创建时的场景配置，修改磁盘上的场景文件不会偷偷改变正在运行的组织。

示例岗位可以是社区活动中的策划、场地、财务、志愿者、法务。通用工具仍然适用：发消息、创建工单、起草方案、审阅、修订、共同确认、监察与申诉。精细资源事实不会仅靠文本描述就被真正模拟。

## 增加新的实际世界机制

实现 domains 适配器：

```python
class MyDomain:
    tools = {}  # type -> (label, allowed_role_ids, usage)
    def candidates(self, world, actor): ... # 给模型提示当前可执行的领域操作
    def initialize(self, world): ...
    def observe(self, world, actor): ...
    def execute(self, world, actor, action): ...
    def summary(self, world): ...
```

在可信启动代码调用 domains.register('my-domain', MyDomain())，然后让场景 manifest 的 domain 选择它。增加新动作时还应扩展其严格输入验证、可用参数提示、前端目标选择和失败/成功测试。不要允许用户上传任意 Python 并自动执行。

## 模型与存储

ModelProvider.complete(system,payload) -> (JSON, usage) 是模型端口。App.provider_factory 可注入新 provider，测试使用它返回可控结果。生产配置仍是 DeepSeek，前端不能输入任意 endpoint。

WorldRepository 的 get/put 以及领域适配器的字典状态保持传输无关。替换数据库时需要保留所有权、CAS、任务幂等、事件序号和事务原子性，不能只替换连接字符串。

## 兼容性约定

保留已有事件 ID、制度版本与文档版本，不原地重写历史。增加状态字段应在 scenarios.ensure 中迁移旧存档；改变字段含义应提升 schema 版本并写显式迁移。当前 schema_version=3 兼容首版及 v0.2 存档，后续破坏性改变不能用 setdefault 冒充迁移。
