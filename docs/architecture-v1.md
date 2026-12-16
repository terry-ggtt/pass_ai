# PassAI V1.0 项目架构

这是一个模块化单体：API 与 Worker 使用同一份 Python 领域代码、同一套权限策略和数据库 Schema，以两个进程运行。文件/OCR/索引/AI 工作在 Worker 执行，Web 请求负责授权、事务与排队；没有新增微服务或消息中间件。

```mermaid
flowchart LR
    Student[大学生 / 手机与桌面浏览器] --> Edge[可选 Caddy / HTTPS]
    Edge --> API[FastAPI + React 静态站点]
    Student -->|本机受控 HTTP| API
    API --> Auth[Cookie / CSRF / 私人课程所有权 / 高校共享策略]
    Auth --> Services[课程 · 资料 · 分析 · 练习 · 考试 · 复习 · 个人中心]
    Services --> PG[(PostgreSQL 业务数据 / 任务 / 版本 / 审核)]
    Services --> Files[(私有原件卷)]
    Services --> Redis[(Redis 唤醒 / 登录限流 / Worker 心跳)]
    PG --> Worker[同代码 Worker / 租约 / 心跳 / 发布围栏]
    Redis --> Worker
    Worker --> Parse[PyMuPDF / Office / 本地 RapidOCR]
    Parse --> PG
    Worker --> Embedding[本地中文 BGE 或已授权的外部 Embedding]
    Embedding --> Vector[(Qdrant 私人与共享独立集合)]
    Services --> Retrieve[课程过滤检索 → PG 当前修订与授权复核]
    Retrieve --> Vector
    Retrieve --> PG
    Worker --> Graph[LangGraph 生成 / 引用检查 / 独立辅助核验]
    Graph -->|平台启用 + 用户授权| LLM[兼容接口的 LLM 提供商]
    Graph --> PG
```

## 为什么保持这些边界

上传直接等待 OCR/模型，会让用户把“网络传输慢”和“后台分析慢”混为一谈，也容易在断网后反复上传。V1.0 分别显示实际字节上传进度、服务器接收结果与持久任务阶段；解析按已处理页数报告，不能测量进度的模型阶段只显示处理中。

仅把任务 ID 放 Redis 会在重启后丢失工作，因此 PostgreSQL 是任务事实来源，Redis 只负责唤醒。任务持有可续租的令牌，发布前再锁课程并检查修订；恢复备份会重置中断状态并重建索引。外部模型请求在网络中断后无法保证提供商恰好只计费一次，预留缓存超过三分钟才允许重新请求，额度记录保留。

仅靠向量库 metadata 无法及时撤销共享，因此召回先过滤当前可读投影，再通过 PG 验证每条引用。取消共享不等待向量删除完成。私人学习画像、答卷和错题始终按 Course.owner_id 授权，共享资料不共享个人学习数据。

考点分数、去重、题库选题和客观题判分使用确定性代码。LangGraph 只组织需要语义生成与核验的流程；没有把普通 CRUD 包装成 Agent。新用户看到课程、资料和练习，不需要配置 Prompt 或模型参数。

## 文件与部署边界

- `backend/app/main.py` 及各 `*_api.py`：认证、参数、所有权、事务和响应。
- `content.py / analysis.py / study.py / learning.py / shared_*`：领域规则、来源快照、统计与课程共享知识。
- `parsing.py / providers.py / retrieval.py / workflows.py`：文档、真实向量和模型适配。
- `jobs.py / document_tasks.py`：持久任务、恢复、实际进度和围栏发布。
- `frontend/src`：统一的学生界面、首次引导、真实上传进度和移动端布局。
- `scripts/bootstrap.py / stack_backup.py / restore_state.py`：前向迁移、官方学校名称元数据、停写备份与空目标恢复。

容器使用非 root 账户；PG、Redis、Qdrant 不发布宿主机端口。文件、身份临时图片、开发邮件和模型缓存分别挂载。数据库及原件是恢复事实来源，向量可重建，Redis 唤醒无需恢复。备份不包含身份原图、邮件令牌、模型缓存或 `.env`。
