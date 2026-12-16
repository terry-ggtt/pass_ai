# 数据库设计 V0.0

> 变式 v5 的 GenerationSpec、草稿、独立验算/人工状态、查重与审核依据沿用现有 Job/Question JSON，无表迁移；旧人工确认不等于独立验算，软丢弃不改冻结答卷。详见 [v5 设计](variant-generation-v5.md)。

> 速通生命周期增量沿用报告与考试 JSON，无新表：独立记录可用历史/完整/可计分整卷数量、逐资料资格；考试保留速通来源与 focus 以继续未完成场次。旧报告不自动覆盖，详见 [速通修正](sprint-lifecycle-fix.md)。

> 2026-11-03 生成可靠性增量无 DDL：答案 JSON 增加 solution_steps；source_correction 追踪原件核验修订，_source_stale 隔离错误来源派生题；旧任务保留错误与结果并标记来源已修正。见 [迁移记录](migrations.md) 和 [修正说明](generation-robustness.md)。

> 考试速通新增 `sprint_reports` 私有报告表（迁移 `c182ef09a621`），与旧 analyses 分离；字段、索引及事务见 [考试速通设计](exam-sprint.md)。

> 本页为最初逻辑设计。V0.1 按最新用户范围采用课程即空间、题目树及考试 JSONB 快照等简化；实际表与约束以 [迁移记录](migrations.md)、[首版迁移](../backend/migrations/versions/982bdbdc5a7d_private_preparation_loop.py) 和 ORM 为准。未声称本页全部表已创建。

> V0.2 的实际新增表、独立文件/上传/授权关系及事务见 [高校共享数据库增量](v0.2-database.md)，不替换已有私人课程表。

## 1. 约定与关系

以下为 PostgreSQL 逻辑 Schema，尚未执行 DDL。V0.1 只迁移标记为一期的表；后续表在相应版本迁移，不一次创建全部业务。

所有主键 `id uuid PK` 由应用生成；除关联明细表外包含 `created_at timestamptz NOT NULL DEFAULT now()`、`updated_at timestamptz NOT NULL DEFAULT now()`。下文字段默认 NOT NULL，`?` 表示可空。状态使用 text + CHECK 白名单，便于后续迁移；金额/分值用 numeric，禁止 float 作为记账或分数真值。JSONB 仅存版本化配置/快照，不替代核心关系。

```mermaid
erDiagram
  users ||--o{ courses : owns
  courses ||--o{ exam_projects : contains
  exam_projects ||--o{ documents : owns
  documents ||--o{ document_revisions : versions
  document_revisions ||--o{ source_blocks : locates
  document_revisions ||--o{ chunks : indexes
  exam_projects ||--o{ exam_papers : contains
  exam_papers ||--o{ questions : contains
  questions ||--o{ question_knowledge : maps
  knowledge_points ||--o{ question_knowledge : maps
  exam_projects ||--o{ exam_analyses : snapshots
  practice_sessions ||--o{ practice_items : freezes
  practice_items ||--o{ attempts : records
```

## 2. 一期核心表

| 表 | 业务字段与类型 | 约束/索引 |
|---|---|---|
| users | email text, password_hash text, email_verified_at timestamptz?, status text(active/disabled/deleting) | unique(lower(email))；不存明文密码 |
| auth_sessions | user_id uuid FK users, token_hash text, expires_at timestamptz, revoked_at timestamptz? | unique(token_hash)，(user_id,expires_at) |
| api_idempotency | user_id uuid FK users, route text, key text, request_hash text, response jsonb?, status int?, expires_at timestamptz | unique(user_id,route,key)，(expires_at)；同键异请求返回 409，响应不包含文件或会话令牌 |
| courses | owner_id uuid FK users, name varchar(120), school_name text?, course_code text?, deleted_at timestamptz? | unique(id,owner_id)，(owner_id,created_at DESC) |
| exam_projects | course_id uuid, owner_id uuid FK users, title text, semester text?, teacher_label text?, syllabus_version text?, exam_date date?, status text(active/archived/deleting), content_version bigint default 0 | FK(course_id,owner_id)→courses(id,owner_id)；unique(id,owner_id)，(owner_id,status) |
| documents | project_id uuid FK exam_projects, kind text(paper/slides/teacher_focus/question_types/reference_answer/textbook/other), original_name text, storage_key text, sha256 char(64), mime text, byte_size bigint, page_count int?, status text(uploaded/processing/review_required/indexing/ready/failed/deleting), active_revision_id uuid?, deleted_at timestamptz? | unique(id,project_id)，unique(storage_key)，(project_id,status)，同项目 sha256 普通索引，不跨用户去重 |
| document_revisions | document_id uuid, project_id uuid, revision_no int, origin text(parser/human), parser_version text, text_storage_key text?, status text(draft/confirmed/indexing/ready/failed/superseded), confirmed_at timestamptz?, confirmed_by uuid? FK users | FK(document_id,project_id)→documents；unique(document_id,revision_no)，unique(id,document_id)，unique(id,project_id) |
| source_blocks | revision_id uuid, project_id uuid, ordinal int, page_no int, locator jsonb, block_type text, text text, confidence numeric(4,3)?, extraction_method text | FK(revision_id,project_id)→document_revisions；unique(revision_id,ordinal)，unique(id,project_id)，(revision_id,page_no)；page_no>=1，confidence 在 [0,1] |
| chunks | revision_id uuid, project_id uuid, ordinal int, text text, source_spans jsonb, content_hash char(64), token_count int, embedding_version text, index_state text(pending/indexed/failed) | FK(revision_id,project_id)；unique(revision_id,ordinal,embedding_version)，unique(id,project_id)；(project_id,index_state) |
| jobs | project_id uuid FK exam_projects, kind text, resource_id uuid, revision_id uuid?, idempotency_key text, state text, stage text, attempt int default 0, max_attempts int default 3, available_at timestamptz, lease_until timestamptz?, lease_token uuid?, heartbeat_at timestamptz?, progress numeric(5,2), error_code text?, safe_error text?, result_ref jsonb?, pipeline_version text, parent_job_id uuid? FK jobs | unique(project_id,idempotency_key)，(state,available_at)，(state,lease_until)，(project_id,created_at DESC)；progress∈[0,100] |
| stage_artifacts | job_id uuid FK jobs, revision_id uuid FK document_revisions, stage text, pipeline_version text, storage_key text?, result jsonb?, checksum text | unique(revision_id,stage,pipeline_version)；只存脱敏结果或私有产物引用 |
| audit_events | actor_id uuid? FK users, project_id uuid? FK exam_projects, action text, target_type text, target_id uuid, request_id text, metadata jsonb | (project_id,created_at DESC)，记录上传/确认/删除/授权操作，不存文档全文 |

补充约束：documents 的 `(active_revision_id,id)` 外键指向 document_revisions `(id,document_id)`，可延迟检查，确保活动修订属于自身。source_spans 为 `{block_id,start,end}` 数组，应用验证字符范围和同项目、同修订归属。byte_size>0、page_count>0、revision_no>0、attempt>=0。所有 FK 的查询侧建索引；上表组合索引已覆盖前缀的无需重复创建。

jobs 状态：queued → running → succeeded / review_required / failed / cancelled / superseded；租约过期 running → queued。review_required 为一次任务的终止结果；人工确认后建立新的索引任务，不让 Worker 无限等待用户。

## 3. 后续学习与分析表

这些表都含 project_id，相关引用采用 `(id,project_id)` 唯一键及复合外键阻止跨项目关联；下表省略重复声明。parent_id 等自关联也必须带 project_id。

| 表（版本） | 字段与类型 | 核心约束/索引 |
|---|---|---|
| exam_papers (0.2) | project_id uuid, title text, year smallint?, sitting text?, teacher_label text?, syllabus_version text?, total_score numeric(8,2)?, completeness text(full/partial/unknown), canonical_key text, review_state text | unique(project_id,canonical_key)，(project_id,year)；canonical_key 人工核对后归并重复试卷 |
| paper_sources (0.2) | paper_id uuid, revision_id uuid, project_id uuid | unique(paper_id,revision_id)，两侧复合 FK |
| questions (0.2/0.3) | project_id uuid, paper_id uuid?, parent_id uuid?, ordinal text?, kind text, stem text, max_score numeric(8,2)?, origin text(extracted/generated), status text(candidate/confirmed/rejected/archived), version int, generation_run_id uuid? | (project_id,status,kind)，(paper_id,ordinal)；分值>=0；已使用题不可原地改写，另建版本 |
| knowledge_points (0.2) | project_id uuid, parent_id uuid?, canonical_name text, aliases jsonb, status text | unique(project_id,canonical_name)，(project_id,parent_id)；服务层检测树环 |
| question_knowledge (0.2) | question_id uuid, knowledge_point_id uuid, project_id uuid, allocation numeric(6,5), mapping_state text(candidate/confirmed), confidence numeric(4,3)? | unique(question_id,knowledge_point_id)，(knowledge_point_id,mapping_state)；allocation∈(0,1]，确认事务校验每叶子题分配和=1 |
| evidence_links (0.2) | project_id uuid, subject_type text(question/knowledge_point/answer/rubric), subject_id uuid, source_block_id uuid, span_start int, span_end int, role text, trust numeric(4,3), verified_by uuid? | (project_id,subject_type,subject_id)，source_block 复合 FK；subject_type 对应对象由服务校验，不能任意创建孤儿引用 |
| teacher_signals (0.2) | project_id uuid, knowledge_point_id uuid, source_block_id uuid, level text(explicit/key/mention/excluded), reliability numeric(4,3), review_state text | (project_id,knowledge_point_id)，对同一证据去重 |
| exam_analyses (0.2) | project_id uuid, input_version bigint, algorithm_version text, params jsonb, input_manifest jsonb, status text(building/ready/failed/stale), warnings jsonb | (project_id,created_at DESC)；manifest 保存修订/试卷/映射及其版本 |
| analysis_scores (0.2) | analysis_id uuid, knowledge_point_id uuid, project_id uuid, score numeric(6,3), components jsonb, coverage numeric(4,3), evidence_summary jsonb | unique(analysis_id,knowledge_point_id)，(analysis_id,score DESC) |
| generation_runs (0.3) | project_id uuid, kind text(answer/variant), input_manifest jsonb, model text, prompt_version text, state text, output jsonb?, validation jsonb?, token_usage jsonb, estimated_cost numeric(12,6)? | (project_id,created_at DESC) |
| answers (0.3) | project_id uuid, question_id uuid, content text, origin text(reference/generated/human), version int, status text(draft/verified/rejected), generation_run_id uuid? | unique(question_id,version)，(project_id,status) |
| rubric_items (0.3) | project_id uuid, answer_id uuid, point text, score numeric(8,2), evidence_state text(supported/derived/unverified) | (answer_id)，score>=0；总分事务校验 |
| practice_sessions (0.3) | project_id uuid, user_id uuid, mode text(practice/mock), status text(draft/in_progress/submitted/graded/abandoned), started_at timestamptz?, deadline_at timestamptz?, submitted_at timestamptz?, version int | (user_id,status)，复合 FK(project_id,user_id)→exam_projects(id,owner_id)；未来共享改为成员授权 |
| practice_items (0.3) | project_id uuid, session_id uuid, question_id uuid, ordinal int, question_snapshot jsonb, rubric_snapshot jsonb, max_score numeric(8,2) | unique(session_id,ordinal)，unique(id,project_id) |
| attempts (0.3) | project_id uuid, item_id uuid, response jsonb, save_version int, submitted_at timestamptz?, score numeric(8,2)?, grading_state text(pending/provisional/final/disputed), grading_detail jsonb | unique(item_id)，服务端 CAS 自动保存；历史反馈由审计/评分修订保留 |
| wrong_questions (0.3) | project_id uuid, user_id uuid, question_id uuid, latest_attempt_id uuid?, reason text?, status text(open/reviewing/mastered), next_review_at timestamptz? | unique(user_id,question_id)，(user_id,status,next_review_at) |
| study_plans (0.3) | project_id uuid, user_id uuid, starts_on date, ends_on date, minutes_per_day int, version int, status text(draft/active/archived), basis jsonb | (user_id,status)，时间与预算 CHECK |
| study_plan_items (0.3) | project_id uuid, plan_id uuid, knowledge_point_id uuid?, scheduled_on date, minutes int, task text, state text(todo/done/deferred) | (plan_id,scheduled_on)，minutes>0 |

未知分值用 NULL，不用 0；LLM 置信度不是事实准确率。后续共享新增 memberships、publications、licenses 和 identity_verifications；本期不设开放读取入口。

## 4. 事务边界与并发

1. 创建课程项目：用户鉴权与 course 所属校验，同事务创建项目；复合外键兜底。
2. 上传：先写临时文件并校验，再事务创建 document/revision/job；提交后才可分发。事务失败补偿删文件，孤儿清扫只删超期且未被 DB 引用的对象。
3. 人工确认：锁 document，对 expected_revision 做 CAS；写新修订和 chunks、索引 job、递增 project.content_version，同事务提交。不在事务中调用模型。
4. 试题映射：锁题目版本，校验叶子题分值与映射和，写映射/证据并递增内容版本。删除知识点前处理引用，不级联删除历史评分快照。
5. 发布分析：以输入清单计算；发布时比较 content_version，变化则 stale，不将旧分析标为最新。
6. 交卷：锁 session，校验截止时间，唯一请求键/CAS 将 in_progress → submitted，冻结作答并创建评分 job；重复提交返回相同结果。自动保存需状态仍为 in_progress。
7. 删除：事务标记 deleting、撤销会话/资源可见性、创建清理任务；后台清理成功再按保留策略物理删除。默认外键 RESTRICT，清理服务显式按依赖顺序执行，不盲目大范围 CASCADE。

V0.1 采用 READ COMMITTED + 条件更新/必要行锁；不默认全局 SERIALIZABLE。认证及用户范围过滤在服务/仓储强制执行，RLS 可后续作为纵深保护，不把尚未配置的 RLS 当已有保障。

## 5. Qdrant

Collection：`course_chunks_v1`，按 embedding 模型版本隔离，不按用户/项目创建 collection。使用 cosine，向量维度由选定模型配置在建库时校验，文档不猜测固定维度。更换模型或维度建 v2、回填、切换读取、延迟清理。

Point ID 为 UUIDv5(chunk_id + embedding_version)。Payload：

```json
{
  "owner_id": "uuid", "project_id": "uuid", "document_id": "uuid",
  "revision_id": "uuid", "chunk_id": "uuid", "kind": "slides",
  "page_start": 3, "page_end": 4, "content_hash": "sha256",
  "embedding_version": "configured-model-v1"
}
```

payload 不复制完整敏感原文；原文回 PG 取。为 owner_id/project_id/document_id/revision_id/kind/embedding_version 建 keyword 索引，仅对实际页码过滤需求建 integer 索引。每次查询强制 owner_id+project_id+embedding_version；候选回 PG 验证文档未删除、项目可访问且 revision 为 active，再取文本。Qdrant 过滤提升召回效率，PG 仍是最终权限与版本事实源。

候选验证后不足 Top-K 时有限增大候选窗口，最多两次，不能去掉权限过滤补齐。索引失败时资料仍可查看文本，搜索显示索引未完成。模型不可用不能把随机向量冒充检索结果。

## 6. 迁移记录

V0.0：无迁移执行。V0.1 计划 `0001_identity_projects_documents_jobs`，创建一期表、约束和索引；Qdrant 建库脚本与模型配置另行版本管理。之后每次迁移记升级/回滚条件、数据备份和兼容窗口；真实数据存在时优先前向修复，禁止未经确认直接降级删表。


## V0.3 实际增量

共享投影、纠错、公共别名、使用计数及私人答卷时间/选题快照，见 [V0.3 数据库设计](v0.3-database.md)。迁移 f070020eca50，现有私人表和高校权限保持兼容。


## V1.0 实际增量

迁移 ebaf9aa9bfa7 在 users 添加 display_name varchar(80) 非空默认空串、preferences jsonb 非空默认 {}。仅保存本人引导完成、外发授权和示例空间指针；Profile 接口字段白名单，不能改角色或任意写指针。默认授权关闭。既有业务数据不删除，索引和统计公式保持兼容。备份/恢复事实来源、临时凭证排除与会话废止见 [部署文档](deployment-v1.md)，整体边界见 [架构](architecture-v1.md)。
# 自动整理补充（2026-11-01，无新增表）

自动分类只使用原有 JSON 字段：解析任务 `Job.input.auto_classify` 标明模式，`Job.result.classification` 保存类别和依据，`Document.warnings` 保存可见解释。Document.kind 不引入 auto 值；实际类别沿用原枚举。分类提交沿用课程锁、任务租约与源修订检查；人工修改分类清除旧分类提醒，新修订阻止旧任务发布。新课程空学期在创建时补齐，既有课程不回填。简称只用于候选召回，不写 CourseLink，不改变课程成员或资料授权。详见 [自动整理说明](automatic-intake.md)。

## 分段提取与候选隔离补充（2026-11-01）

不新增业务表或迁移。Job.result.extraction 为版本 3 检查点，保存原页片段、已完成输出、有限失败计数；Job.input.last_turn 记录账号公平领取顺序。ModelCall 保留失败尝试及已知 usage，错误格式不作为可复用成功输出。Document.extraction.unresolved 隔离候选，只有严格通过 ExamQuestion、来源及人工确认的题目进入正式关联表；未解决候选阻止文档确认，包含此类候选的资料不标为完整试卷。通用任务 DTO 不暴露内部检查点。详见 [分段恢复设计](extraction-recovery.md)。

## 课程资料体验补充（2026-11-01，无 DDL）

Extraction JSON 兼容新增 answer_fragments（独立答案的来源及知识点）、repairs（同文档相邻原文补全来源）、repair_summary（有界尝试与剩余候选）。严格 ExamQuestion 保护保持不变，自动补全不自动确认。Analysis.payload.rows.estimate 与历史 score 分离，按现有去重资料计算；生成题目/答案出处保存当前课程的样例，不跨用户或学校推断。Job 用原租约/修订及 JSON 检查点执行补全阶段，同修订成功提取幂等跳过；删除取消源任务和私有检查点，保留已保存学习快照。详见 [课程资料设计](course-material-experience.md)。

## 自动整理兼容增量（2026-11-02）

数学资料修复进一步沿用 JSON 增加 Page.layout（栏框、卷别、页角色）、Question.answer_sources（跨页精确片段）及 Job.result.generation_checkpoint/review_retryable（审核失败恢复），不新增表或 DDL；原件重新识别建立新 Revision 并取消旧源任务和对应题目的活动生成任务。详见 [数学资料设计](math-material-fix.md)。

无新表或迁移；沿用现有 JSON。users.preferences.image_ai_consent 独立默认关闭；Document.extraction.verification 保存 automatic/manual、revision、human_confirmed 和检查项；pages 保存 original_text/vision；Question.content.answer_matches 按 leaf_key/path 关联当前课程答案文档及修订，answer_bundle.parts 保存小问答案，auto_solution 保存异步状态。自动可用题仍明确标记非人工确认，未恢复项留在 extraction.unresolved。具体事务、权限与限额见 [自动处理设计](automatic-preparation.md)。


## 跨课程备考组织（2026-11-03）

新增 study_organizations：id varchar(36) 主键、created_at timestamptz、course_id varchar(36) 唯一外键 courses.id、revision integer、payload JSONB。每课程一份归并配置；单元、成员及常考任务、小问角色在JSON中保存，经Pydantic、课程锁和来源修订校验。不会迁移或删除现有考点、原题与考试。详见 [备考组织](study-unit-organization.md)。

## 同结构模拟卷与错题收藏（2026-11-04）

无DDL。Job.kind增加paper_generate，内部result保存paper_roots/paper_draft和progress，通用任务DTO隐藏草稿；输入保存卷别、来源修订与签名。Exam.state增加prepared，仅开始时建立deadline；selection_meta保存模板结构/签名/卷别与考试时长。Question.content._exam_id隔离模拟专用题目。WrongQuestion.history增加collection事件，取消收藏保留历史。详见 [设计与权限](paper-simulation-and-mistakes.md)。

## 课程社区、评价与引用

新增六表及唯一约束、权限关联见 [课程社区](course-community.md)。评价唯一键 `(document_id, revision, user_id)`，点赞唯一键 `(post_id, user_id)`；资料引用唯一键 `(course_id, grant_id)`，文件复用原 FileBlob。
