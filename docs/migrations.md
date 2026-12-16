# 数据库迁移记录

## 变式规格与验算状态 v5（2026-11-03）

无 DDL，head 仍为 c182ef09a621。沿用 Job.input.generation_spec/negative_example_ids 和 Job.result.variant_draft/quality_review，Question.content 增加 generation_spec、validation、lifecycle，生成出处保存 comparison_sources。draft 在任务中持久化，检查通过才形成 verified/review_required 题目；confirmed 继续表示人工采用，丢弃保留记录与冻结考试。旧记录不回填 verified，旧 API 兼容默认 consolidation。前端仅 sessionStorage 保存身份分区的导航 ID，不保存课程内容。见 [v5 说明](variant-generation-v5.md)。

## 速通生命周期增量（2026-11-03）

无新 DDL，head 仍为 c182ef09a621。SprintReport.payload.algorithm_version 升为 sprint-v2，sample_count/distinct_years 表示已验证且日期可辨的历史试卷（可包含部分卷）；新增 complete_sample_count/scored_sample_count/source_audit 明确完整与分值资格。例题引用不重复保存 content。旧报告保留并标记过期，显式更新后采用新计划顺序。Exam.selection_meta 增加 focus，安全 DTO 增加 sprint_report_id/sprint_focus；同类未结束速通自测在课程锁内复用。没有删除未交卷答卷或重算旧成绩。见 [速通修正](sprint-lifecycle-fix.md)。

## 生成可靠性与原件矩阵修正（2026-11-03）

无新增 DDL，Alembic head 仍为 `c182ef09a621`。AnswerBundle JSON 兼容新增默认空 solution_steps；策略版本更新为 answer-tutor-v2、variant-method-data-v4。原件核验使用既有 document_revisions，指定文档从修订 1 升为 2，修正 1 题，保留原件和旧快照。1 道派生变式标记 _source_stale 且取消确认；4 条修正前终态生成任务标记 cancelled/source_corrected，result 留存原状态，error 不擦除。新提交任务不受影响。已有考试快照不重算。具体操作与边界见 [生成可靠性](generation-robustness.md)。

## 方法多样性与入口合并（2026-11-03）

无新DDL。变式独立核验要求novelty_match；variant-method-v3进入模型上下文和依赖签名；同源历史变式在生成与发布时读取检查，不新增副本表。旧重复记录只在界面合并展示，源题库/考试快照不改写。旧批次接口保留，学生前台移除渐进批次按钮。

## 题库筛选与变式重试（2026-11-03）

无新DDL。生成任务input兼容增加retry_feedback，仅由已归属用户的质量失败记录生成；jobs安全DTO增加target_type/target_difficulty，不公开任务原始输入。variant-practice-v2进入模型语义输入及检查点依赖签名。旧失败记录不清除、不自动批量重试。

## 证明题答案边界（2026-11-03）

无新DDL，沿用head`c182ef09a621`。当前题目可增加reference_answer_issue说明，当前资料answer_cleanup记录规则版本；定向清理仅隔离无效答案，不改题目ID、源文件、历史考试快照或有效生成答案。语义策略与检查点依赖签名包含新版本，防止复用旧污染结果。

## 题型示例与固定预览标题（2026-11-03）

仅前端分类、既有答案/得分要点展示及弹窗滚动交互，无新DDL或API契约变化。所有示例来源于当前用户课程已验证原题；不新增题目副本或生成记录，既有数据和权限保持不变。

## 课程导航精简（2026-11-03）

移除两个独立前端页面与相关请求，无数据库迁移、DDL或用户记录删除，head仍为`c182ef09a621`。历史复习计划、答卷、错题与内部画像计算保留，考试速通模块沿用现有数据。

## 独立年份提取（2026-11-02）

无新DDL，head仍为 `c182ef09a621`。PDF页layout兼容增加date_regions及首页exam_date，记录本地年份证据；extraction.date_override仅保存明确的人工作业年份。原文件、页正文、题库和考试快照不改动。指定课程可运行 `scripts/refresh_exam_dates.py` 预览，`--apply`保存证据及缺失年份。详见 [年份提取](exam-year-extraction.md)。

## 成本与恢复修复（2026-11-02）

无新DDL，head仍为 `c182ef09a621`。ModelCall.usage兼容增加token预留、服务范围散列、HTTP拒绝状态与熔断清理标记；不记录密钥到聚合用量。Extraction.repair_summary增加本地恢复、重复与丢弃计数，active unresolved在最终处理时清空，原文件保留。旧自动资料可通过指定课程的零模型清理脚本升级，不批量重写人工审批、已有解答或考试快照。见 [修复说明](cost-control-and-recovery.md)。

## 速通页面分视图（2026-11-02）

仅前端交互与说明更新，无新DDL或API结构变更，head仍为 `c182ef09a621`。旧报告及 `daily_minutes` 接口字段保留；不批量重写已有计划、学习数据或生成任务。刷新新前端即可使用。

## 考试速通（2026-11-02）

新 head `c182ef09a621`，前置 `ebaf9aa9bfa7`。新增 `sprint_reports`：id、created_at、course_id 外键、input_version、input_fingerprint、JSONB payload；课程索引及课程/创建时间联合索引。旧 analyses、题库和学习记录不改写。报告计算与任务勾选在本人课程锁内原子提交，删除课程的后台清理覆盖新表。向前升级即可；降级会删除报告，不自动执行。见 [考试速通设计](exam-sprint.md)。

## 生成反馈增量（2026-11-02）

无新增 DDL，沿用 Job.stage、input/result 和 Question.content.provenance；任务 DTO 仅补安全 generation_kind，隐藏内部草稿检查点。前端仅调整显示与轮询；成绩冻结记录不变。head 保持 `ebaf9aa9bfa7`。

## 数学资料增量（2026-11-02）

无新增 DDL。Page JSON 增加 layout，题目 JSON 增加逐页精确 answer_sources，Job.result 增加 generation_checkpoint/review_retryable，ModelCall.usage 增加 elapsed_ms。原件重识别复用既有 Revision 表与任务取消机制，人工确认保护不变，head 仍为 `ebaf9aa9bfa7`。见 [数学资料修复](math-material-fix.md)。

## 自动匹配与解题增量（2026-11-02）

无新增 DDL，head 保持 `ebaf9aa9bfa7`。users.preferences 新增独立 image_ai_consent（默认 false）；Document.pages/extraction 保存原 OCR、图像回读及自动核验来源；Question.content 保存逐小问答案关联、自动解答状态和结构化解答；Job 新增 study_sync/vision 类型但沿用现有表。人工修订不被隐式覆盖。更新前端并协调重启 API/Worker，容器需重新构建。见 [自动处理设计](automatic-preparation.md)。

## e57340dedcf2 — campus identity, moderated sharing and independent uploads

2026-11-01 已在现有项目库升级，亦在空白 passai_test 数据库从首版完整升级。创建 universities、university_domains、university_identities、identity_reviews、shared_courses、course_memberships、course_links、file_blobs、material_grants、governance_events。给 users 增加默认 false 的 is_admin，给 documents 增加 file_blob_id/description。

迁移：[V0.2 升级](../backend/migrations/versions/e57340dedcf2_campus_identity_moderated_sharing_and_.py)。按历史 Hash 回填文件实体，保留所有旧上传 ID 和私人学习表，不自动开启共享、认证或管理员角色。增加命名外键、有效授权部分唯一索引及授权状态/范围 CHECK。`alembic check` 无模型差异。详情见 [数据库增量](v0.2-database.md)。

迁移不删除旧原件，不强制去掉旧文件副本，避免在升级中丢失独立上传；垃圾回收单独处理无有效引用的实体。未执行降级，降级需要先导出共享/认证记录并恢复每个上传的旧路径，不能承诺现有 Canonical Blob 上传可无损直接回退 V0.1。

## 982bdbdc5a7d — private preparation loop

2026-11-01 已对项目本地 PostgreSQL 执行 `alembic upgrade head`；随后 `alembic check` 返回无模型差异。

迁移文件：[首版迁移](../backend/migrations/versions/982bdbdc5a7d_private_preparation_loop.py)。从空库创建：

- users、auth_sessions：私有账户、哈希会话和 CSRF。
- courses：一期课程即备考项目、所有数据的权限边界。
- documents、document_revisions：原件、解析预览及修订快照。
- knowledge_points、questions、question_knowledge：知识点、题目树和关系。
- analyses：带参数、分量、证据与输入版本的分析快照。
- jobs、model_calls：持久任务/租约、模型请求缓存及预算记录。
- exams、wrong_questions、study_plans：冻结考卷、评分、错题历史和复习计划。

包含主外键、邮箱/课程内知识点/文档修订/题目序号/错题去重等唯一约束及课程/状态/租约/关系查询索引。ID 采用 UUID 字符串；PostgreSQL 内容快照使用 JSONB，数值元数据使用 Numeric。关键状态和业务分值约束由 Pydantic、课程锁和服务事务校验；当前迁移未添加数据库状态 CHECK 或 RLS，不把它们称为已完成保护。

```powershell
& .\.venv\Scripts\alembic.exe current
& .\.venv\Scripts\alembic.exe upgrade head
& .\.venv\Scripts\alembic.exe check
```

首版无旧业务数据转换。降级会删除业务表并丢失内容，不作为日常恢复手段；本次未执行降级。存在用户数据后先备份，优先新增前向迁移。Qdrant collection 按模型/维度摘要命名，首次索引创建并建立 owner/course/document/revision 索引，不由 Alembic 管理。


## V0.3 — f070020eca50

资料提取/课程表单交互调整未增加数据库字段：复用现有考试日期、任务和资料修订，不清空旧考试类型或教学版本，不需要新迁移。

前置 e57340dedcf2；新增 shared_projections/shared_corrections/shared_aliases/material_uses，material_grants.provenance_kind，exams.submitted_at/selection_meta。全部为增量，不回填虚构交卷时间。开发库和隔离测试库已升级；详见 [字段/事务/Qdrant](v0.3-database.md)。


## V1.0 — ebaf9aa9bfa7

前置 f070020eca50，仅向 users 增加 display_name/preferences；preferences 默认 {}，不隐式替学生授权外发。开发库、测试库及全新容器库均前向升级。bootstrap 在迁移后幂等补齐官方学校名称，不覆盖管理员记录，不创建管理员或域名。未执行降级，已有数据升级前先停写备份并协调重启 API/Worker。详见 [部署和恢复](deployment-v1.md)。
## 自动整理交互增量（2026-11-01）

本次无数据库 DDL 变更，迁移 head 保持 `ebaf9aa9bfa7`。自动分类模式与结果沿用 Job.input/result JSON，分类依据沿用 Document.warnings。既有上传和人工分类保持原值；仅默认新上传自动识别，新建课程空学期自动补齐。升级需更新前端产物并重启 API 与 Worker。

## 分段提取恢复增量（2026-11-01）

无新增 DDL，head 不变。Job.input/result JSON 增加轮转时间及版本 3 分段检查点，ModelCall.usage 增加安全失败类型和字段校验摘要。Extraction JSON 新增默认空列表 unresolved，保存未进入可信题库的候选；确认接口拒绝未解决候选。升级需协调重启 API/Worker，旧失败任务可直接重试，无需重新上传。详见 [恢复与队列设计](extraction-recovery.md)。

## 课程资料体验增量（2026-11-01）

无新增 DDL。Extraction JSON 兼容增加答案片段、补全来源及结果汇总；Analysis.payload.rows 增加独立 estimate，不替换正式历史分数；生成出处记录课程级答案样例。Job 仍采用原有修订与租约保护，删除时取消活动源任务并清空检查点。更新 API/Worker 与前端即可，既有资料不会自动重新提取或删除。详见 [课程资料设计](course-material-experience.md)。


## d73a091b6240 — 跨课程备考组织

前序 c182ef09a621。新增 study_organizations 表及 course_id 唯一约束，不改写历史记录。执行 `python -m alembic upgrade head`；Docker可执行 `docker compose --env-file .env.production -f compose.production.yaml run --rm --no-deps migrate python -m alembic upgrade head` 后更新API/Worker。元数据按课程锁与expected_revision提交，课程删除任务清理；来源变化暂停旧小问映射。降级仅删除组织元数据，必须按运维流程明确操作。

2026-11-04 同结构新卷/收藏：沿用现有JSON，无新迁移，head=d73a091b6240。新增Job.kind=paper_generate、Exam.state=prepared、Question.content._exam_id及收藏事件；回退旧代码前应先处理或停用未完成的新类型任务，不能让不认识该任务类型的旧Worker接管。

## 2026-11-04 课程社区增量迁移

`96d0697ec7b2` 接续 `d73a091b6240`，新增社区帖子/回复/点赞/举报、版本评价和资料引用六表；不修改原始上传和身份表。已执行开发库及本地部署库 upgrade head。详见 [课程社区](course-community.md)。
