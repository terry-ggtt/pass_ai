# 系统架构 V0.0

> 考试速通沿用模块化单体：新 `sprint.py` 确定性计算、`sprint_api.py` 权限/事务编排、`sprint_reports` 私有快照及 `ExamSprint.tsx` 课程页面。生成和考试复用原有后台链路；见 [设计与算法](exam-sprint.md)。

> 本文为设计基线；V0.1 的课程/项目合并、OCR 和任务调度等实施取舍见 [实施记录](v0.1-implementation.md)，不要把本页尚未实现的生产设计当成已完成能力。

## 1. 系统全景与演化理由

同步上传后直接调用模型的 Demo 容易超时，重启丢进度，也难追溯结果。MVP 采用模块化单体：一个代码库、API 与 Worker 两类进程，业务边界清楚但不引入跨服务事务。复杂 AI 图在确有多步恢复需要的 V0.2 再接入。

```mermaid
flowchart TD
  UI[React 页面] --> API[FastAPI: 身份/权限/参数]
  API --> S[业务服务: 项目/资料/分析/练习]
  S --> PG[(PostgreSQL 事实与任务)]
  S --> FS[私有文件存储]
  PG --> D[任务分发器: 扫描待执行记录]
  D --> R[(Redis/Celery)]
  R --> W[同代码库 Worker]
  W --> P[解析/OCR]
  W --> G[LangGraph AI 工作流: V0.2]
  G --> M[LLM/Embedding 适配器]
  W --> PG
  W --> Q[(Qdrant 可重建索引)]
  S --> RET[检索层: 授权范围过滤]
  RET --> Q
  RET --> PG
```

## 2. 分层与接口职责

| 层 | 输入 → 输出 | 依赖/失败行为 |
|---|---|---|
| API | HTTP、当前用户 → DTO/错误 | 依赖服务；不直接调用 OCR/LLM |
| 业务服务 | 用户与命令 → 业务实体 | 验权、事务、幂等；无权限资源统一 404 |
| AI 工作流 | 不可变输入版本 → 候选结构/验证报告 | 模型适配器、检索；不直接更改权限或发布数据 |
| 文档解析 | 私有文件引用 → 带位置的文本块 | 格式识别、OCR；超时/格式错误持久化 |
| 检索 | 服务端授权项目、查询 → 来源片段 | Qdrant 找候选，PG 校验当前修订和可见性 |
| 数据访问 | 项目限定查询 → 实体 | SQLAlchemy、事务；不得漏传 owner/project 范围 |
| 异步任务 | job ID → 状态与结果引用 | Celery + Redis；PG 管理租约和完成事实 |

建议目录（V0.1 实施时建立）：

```text
backend/app/
  api/              # HTTP、鉴权依赖、DTO
  services/         # 事务与用例
  domain/           # 状态/权重/评分等确定性规则
  workflows/        # LangGraph，多步 AI 任务
  parsing/          # PDF、PPTX、OCR 适配
  retrieval/        # 授权过滤、chunk、embedding、索引
  repositories/     # 项目范围的数据访问
  jobs/             # Celery 入口、租约、恢复扫描
  infra/            # 存储、数据库、模型客户端
  observability/    # 日志与指标
backend/migrations/
backend/tests/
frontend/src/{pages,features,components,api}/
```

## 3. 状态与可靠性

Redis 只传 job ID，不能作为任务唯一事实源。业务事务同时写入资料与 queued 任务；分发器扫描任务投递，允许重复投递。Worker 用 PG 条件更新取得租约，心跳延长租约；超时任务由恢复扫描器重新排队。`lease_token` 随领取更新，旧 Worker 完成时必须条件匹配，禁止旧实例覆盖新结果。

任务阶段产物以 `(document_revision, stage, pipeline_version)` 唯一键复用。异常按临时网络/限流最多重试 3 次、指数退避加抖动；密码 PDF、损坏文件、无效结构等转人工或失败，不无限重试。用户点击重试产生新任务并关联原任务；取消在阶段边界检查。

PG 和 Qdrant 无分布式事务。索引流程为“写新 point → 验证数量 → PG 切换 active_revision → 异步删旧 point”。检索始终校验 active_revision；未发布的新 point 及未清理的旧 point 都不能返回。删除项目先标记 deleting 并阻断查询，再异步清理；重复删除安全。

编辑资料与索引构建并发时，以预期修订号 CAS 发布，落后任务不得激活旧版本。任务结果过期时标记 superseded，分析结果标记 stale。

## 4. 安全与成本

- 认证：Argon2id 密码哈希；服务端随机会话令牌，仅保存哈希；HttpOnly/Secure/SameSite Cookie、状态变更 CSRF 校验，注销撤销。限流、会话过期和密码重置在公开上线前验收。
- 每个资源操作从当前用户查询所属项目；禁止接收前端 owner_id 作为授权依据。下载经 API 检查后流式输出或短期签名链接，禁止暴露存储目录。Qdrant 不对浏览器开放。
- 文件按 UUID 存储，原文件名只用于展示；检查扩展名、MIME 与签名一致性，限制解压大小/页数/执行时间，禁止宏和执行附件；转换/OCR 进程无网络、最低文件权限。
- 资料文字视作不可信数据；LLM 无任意工具、SQL 或文件权限，文档中的指令不能覆盖系统任务。输出经结构与来源校验。
- 模型调用设每项目 token/费用预算、超时、并发上限和阶段缓存；记录模型版本与成本估算。外部模型需用户知情并按需最小化发送。
- PG 内容和文件是恢复重点；PG 定期备份并演练恢复，文件备份加密；Qdrant 可按 chunk 重建。Redis 丢失后从 PG 恢复任务。

## 5. 检索与规模取舍

Demo 常用纯向量 Top-K，适合快速验证语义搜索；课程编号、公式符号和专有名词容易漏召回。V0.1 先交付向量检索与明确的查询范围，V0.2 依据人工标注评测再引入 PostgreSQL 全文检索/中文分词与向量的混合召回，必要时增加 Reranker。不能宣称 PostgreSQL 默认英文分词能解决中文检索。

共享 collection、项目 payload 过滤比每项目一个 collection 更易运维，但漏过滤会导致泄漏，因此检索封装强制范围并增加 PG 复核。采用过滤索引的依据见 [Qdrant 官方多租户示例](https://qdrant.tech/documentation/examples/multitenancy/)。

初期单机 Docker Compose 部署 PostgreSQL、Redis、Qdrant、API、Worker、静态前端；文件私有挂载卷。高负载先独立扩 Worker、隔离 OCR 与模型队列、限制每用户并发，再评估存储对象化和数据库容量，暂不拆微服务。

## 6. 观测与验证

关联 request_id/job_id/project_id；统计排队时间、阶段耗时、失败率、OCR 页数、索引滞后、检索空结果率、模型 token 和预算。日志只存错误码及必要元数据。初始体验目标：上传校验后的任务确认 P95 < 2 秒、检索 P95 < 3 秒（不含 OCR/生成）；在 5 并发、每项目 1000 chunks 的固定环境测量，未测试前只作为目标。

V0.1 验证真实 PG/Redis/Qdrant 链路、跨用户访问拒绝、重启恢复、修订索引切换和删除；不以纯 Mock 测试替代。架构的代价是运维三个数据组件，收益是持久业务、队列削峰与向量搜索职责分离。


## V0.3 增量运行链路

审核事务 → shared_index 持久任务 → 文档共享投影 → 独立 Qdrant Collection → PG 实时授权过滤 → 课程去重统计。个人已评分答卷 → 私人画像 → 确定性自适应选题 → 原有考试与评分。普通 CRUD、统计和选题不进入 LangGraph；AI 生成沿用原工作流，新增共享引用实时复核。详见 [V0.3](v0.3-shared-knowledge.md)。
