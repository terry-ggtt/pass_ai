# API V1.0（实际实现）

交互文档 `/api/docs`；机器契约见 [openapi.json](openapi.json)。兼容前缀 `/api/v1`；由 `scripts/export_api.py` 从运行代码导出。

除注册/登录/health/ready 外均需会话 Cookie；状态变更带 `X-CSRF-Token`。跨用户资源统一返回 404。参数字段、响应码及 Pydantic Schema 见 OpenAPI。

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/v1/shared-courses/{course_id}/posts` | Posts |
| POST | `/api/v1/shared-courses/{course_id}/posts` | Create Post |
| GET | `/api/v1/community/posts/{post_id}` | Detail |
| PUT | `/api/v1/community/posts/{post_id}` | Edit Post |
| DELETE | `/api/v1/community/posts/{post_id}` | Delete Post |
| POST | `/api/v1/community/posts/{post_id}/replies` | Reply Create |
| PUT | `/api/v1/community/replies/{reply_id}` | Reply Edit |
| DELETE | `/api/v1/community/replies/{reply_id}` | Reply Delete |
| PUT | `/api/v1/community/posts/{post_id}/like` | Like |
| DELETE | `/api/v1/community/posts/{post_id}/like` | Unlike |
| PUT | `/api/v1/shared-materials/{grant_id}/rating` | Rate |
| POST | `/api/v1/community/reports` | Report |
| GET | `/api/v1/moderation/community-reports` | Reports |
| POST | `/api/v1/moderation/community-reports/{report_id}` | Decide |
| GET | `/api/v1/courses/{course_id}/material-references` | References |
| POST | `/api/v1/courses/{course_id}/recover-owned-originals` | Recover Originals |
| POST | `/api/v1/shared-materials/{grant_id}/reference` | Add Reference |
| GET | `/api/v1/universities` | Universities |
| POST | `/api/v1/universities` | University Create |
| GET | `/api/v1/universities/{university_id}` | University Read |
| PUT | `/api/v1/universities/{university_id}` | University Update |
| POST | `/api/v1/universities/{university_id}/domains` | Domain Update |
| GET | `/api/v1/identity` | Identity Read |
| PUT | `/api/v1/identity/binding` | Identity Bind |
| POST | `/api/v1/identity/email` | Email Request |
| POST | `/api/v1/identity/email/{review_id}/confirm` | Email Confirm |
| POST | `/api/v1/identity/credential` | Credential Upload |
| GET | `/api/v1/moderation/identities` | Identity Queue |
| GET | `/api/v1/moderation/identities/{review_id}/image` | Credential Read |
| POST | `/api/v1/moderation/identities/{review_id}` | Credential Decide |
| GET | `/api/v1/shared-courses` | Catalogue |
| POST | `/api/v1/shared-courses` | Catalogue Create |
| POST | `/api/v1/shared-courses/{shared_course_id}/join` | Membership Join |
| DELETE | `/api/v1/shared-courses/{shared_course_id}/membership` | Membership Leave |
| PUT | `/api/v1/courses/{course_id}/shared-link` | Course Link |
| GET | `/api/v1/courses/{course_id}/sharing` | Owner Sharing |
| PUT | `/api/v1/courses/{course_id}/documents/{document_id}/sharing` | Sharing Update |
| DELETE | `/api/v1/courses/{course_id}/documents/{document_id}` | Document Delete |
| PUT | `/api/v1/courses/{course_id}/documents/{document_id}` | Document Edit |
| GET | `/api/v1/shared-materials` | Library |
| GET | `/api/v1/shared-materials/{grant_id}/preview` | Shared Preview |
| GET | `/api/v1/shared-materials/{grant_id}/download` | Shared Download |
| GET | `/api/v1/moderation/materials` | Moderation Queue |
| GET | `/api/v1/moderation/materials/{grant_id}/source` | Moderation Source |
| POST | `/api/v1/moderation/materials/{grant_id}` | Moderation Decide |
| GET | `/api/v1/moderation/materials/{grant_id}/preview` | Moderation Preview |
| GET | `/api/v1/courses/{course_id}/documents/{document_id}/duplicates` | Duplicate Candidates |
| GET | `/api/v1/shared-courses/{course_id}/knowledge-base` | Knowledge Base |
| POST | `/api/v1/shared-courses/{course_id}/knowledge-base/refresh` | Refresh |
| POST | `/api/v1/shared-courses/{course_id}/search` | Search |
| POST | `/api/v1/shared-courses/{course_id}/analysis` | Analysis |
| POST | `/api/v1/shared-courses/{course_id}/corrections` | Propose |
| GET | `/api/v1/moderation/knowledge-corrections` | Correction Queue |
| POST | `/api/v1/moderation/knowledge-corrections/{correction_id}` | Review |
| GET | `/api/v1/contributions/me` | Contributions |
| GET | `/api/v1/courses/{course_id}/learning-profile` | Learning Profile |
| POST | `/api/v1/courses/{course_id}/adaptive/preview` | Preview |
| POST | `/api/v1/courses/{course_id}/adaptive/start` | Start |
| GET | `/api/v1/courses/{course_id}/sprint` | Read |
| POST | `/api/v1/courses/{course_id}/sprint` | Create |
| PUT | `/api/v1/courses/{course_id}/sprint/{report_id}/tasks` | Complete |
| POST | `/api/v1/courses/{course_id}/sprint/backtest` | Replay |
| GET | `/api/v1/courses/{course_id}/sprint/backtest-options` | Replay Options |
| POST | `/api/v1/courses/{course_id}/sprint/exam` | Exam |
| POST | `/api/v1/courses/{course_id}/sprint/train` | Train |
| POST | `/api/v1/courses/{course_id}/questions/{question_id}/discard` | Discard |
| GET | `/api/v1/courses/{course_id}/generation-metrics` | Metrics |
| GET | `/api/v1/courses/{course_id}/mistakes` | Read |
| PUT | `/api/v1/courses/{course_id}/mistakes/{question_id}` | Toggle |
| GET | `/api/v1/courses/{course_id}/paper-simulations/templates` | Templates |
| POST | `/api/v1/courses/{course_id}/paper-simulations` | Create |
| POST | `/api/v1/courses/{course_id}/paper-simulations/{exam_id}/start` | Start |
| GET | `/api/v1/courses/{course_id}/study-units` | Read |
| PUT | `/api/v1/courses/{course_id}/study-units` | Save |
| GET | `/api/v1/courses/{course_id}/speed-courses` | Read |
| POST | `/api/v1/courses/{course_id}/speed-courses` | Create |
| GET | `/api/v1/courses/{course_id}/ai-usage` | Usage |
| POST | `/api/v1/ops/model-circuit/reset` | Reset |
| GET | `/api/v1/course-options/names` | Names |
| GET | `/api/v1/course-options/schools` | Schools |
| PUT | `/api/v1/account/profile` | Profile |
| GET | `/api/v1/account/summary` | Summary |
| POST | `/api/v1/account/password` | Password |
| GET | `/api/v1/ready` | Ready |
| GET | `/api/v1/ops/status` | Status |
| GET | `/api/v1/demo/files/{filename}` | Download |
| POST | `/api/v1/courses/demo` | Create |
| GET | `/api/v1/figures/source/{document_id}/{revision}/{page}` | Source Image |
| GET | `/api/v1/health` | Health |
| POST | `/api/v1/auth/register` | Register |
| POST | `/api/v1/auth/login` | Login |
| GET | `/api/v1/auth/me` | Me |
| POST | `/api/v1/auth/logout` | Logout |
| GET | `/api/v1/courses` | Courses |
| POST | `/api/v1/courses` | Course Create |
| GET | `/api/v1/courses/{course_id}` | Course Read |
| PUT | `/api/v1/courses/{course_id}` | Course Update |
| DELETE | `/api/v1/courses/{course_id}` | Course Delete |
| GET | `/api/v1/courses/{course_id}/documents` | Documents |
| POST | `/api/v1/courses/{course_id}/documents` | Upload |
| GET | `/api/v1/courses/{course_id}/documents/{document_id}/download` | Download |
| GET | `/api/v1/courses/{course_id}/jobs` | Jobs List |
| POST | `/api/v1/courses/{course_id}/documents/extract-all` | Extract All |
| POST | `/api/v1/courses/{course_id}/jobs/{job_id}/retry` | Job Retry |
| POST | `/api/v1/courses/{course_id}/documents/{document_id}/extract` | Document Extract |
| POST | `/api/v1/courses/{course_id}/documents/{document_id}/reprocess` | Document Reprocess |
| POST | `/api/v1/courses/{course_id}/search` | Search Api |
| GET | `/api/v1/courses/{course_id}/questions` | Questions Api |
| POST | `/api/v1/courses/{course_id}/prepare` | Prepare Course |
| GET | `/api/v1/courses/{course_id}/preparation` | Preparation Read |
| PUT | `/api/v1/courses/{course_id}/questions/{question_id}` | Question Edit |
| GET | `/api/v1/courses/{course_id}/knowledge` | Knowledge List |
| POST | `/api/v1/courses/{course_id}/knowledge` | Knowledge Create |
| POST | `/api/v1/courses/{course_id}/questions/{question_id}/reference` | Link Reference |
| POST | `/api/v1/courses/{course_id}/knowledge/{target_id}/merge` | Knowledge Merge |
| POST | `/api/v1/courses/{course_id}/knowledge/suggestions` | Knowledge Suggestions |
| POST | `/api/v1/courses/{course_id}/analysis` | Analysis Create |
| GET | `/api/v1/courses/{course_id}/analysis` | Analysis Read |
| GET | `/api/v1/courses/{course_id}/answer-style` | Answer Style Read |
| POST | `/api/v1/courses/{course_id}/documents/{document_id}/repair` | Repair Document |
| POST | `/api/v1/courses/{course_id}/generate` | Generate Api |
| GET | `/api/v1/courses/{course_id}/exams` | Exams List |
| POST | `/api/v1/courses/{course_id}/exams` | Exam Create Api |
| PUT | `/api/v1/courses/{course_id}/exams/{exam_id}/responses` | Exam Save |
| POST | `/api/v1/courses/{course_id}/exams/{exam_id}/submit` | Exam Submit |
| GET | `/api/v1/courses/{course_id}/wrong-questions` | Wrong List |
| PUT | `/api/v1/courses/{course_id}/wrong-questions/{wrong_id}` | Wrong Update |
| POST | `/api/v1/courses/{course_id}/study-plan` | Plan Create |
| GET | `/api/v1/courses/{course_id}/study-plan` | Plan Read |
| PUT | `/api/v1/courses/{course_id}/study-plan/{plan_id}` | Plan Update |
| GET | `/api/v1/frontend-version` | Frontend Build |

## 事务和调用约定

- 注册仅返回公开身份；登录设置 HttpOnly 会话 Cookie，返回 csrf，注销撤销会话。
- 上传 multipart file/kind/year，返回 document_id/job_id。相同 Hash 只复用文件实体，每次上传仍有独立 document_id；可附 visibility/shared_course_id/description/upload_source/license_note/authorized。
- 文档修正带 expected_revision，confirm=true 发布结构化事实并异步索引。历史题通过资料修订修改；生成题可以直接更正/确认。
- jobs 返回 state/stage/error/result；失败重试新建任务，同一失败任务不能并发重复重试。当前未实现旧草案的通用 Idempotency-Key 记录。
- 关联独立参考答案需要 document_id/source/answer/rubric；验证同课程、确认状态、精确原文及分值，冻结来源修订。
- 知识点合并需 target_id/source_id；语义相似建议不自动合并；创建同名点可更新 related_ids。
- 分析返回 input_version、参数、components/contributions/coverage/evidence/trajectory；读取返回 stale 标记。
- generate 需已确认试题；返回 job_id。生成题先待确认，含来源与校验报告；参考答案、生成答案和推导内容明确区分。
- 考试仅选已确认且具备分值/答案的题目；主观题还需评分点。创建返回 deadline/server_time 和冻结题目，交卷前隐藏答案。
- 作答保存使用 expected_version，超过截止时间或交卷后拒绝修改。submit 不接受新作答，重复提交返回原评分任务。
- 客观题确定性评分；主观题逐点评分，限制上限且标记 AI provisional。
- 计划依赖考试日期与当前分析；更新 item_id/state；重建保留已完成项，超出容量项目标待安排。

错误：401 身份失败、403 CSRF、404 不存在/无权、409 版本/状态冲突、413 上传过大、415 文件类型无效、422 字段/来源/分值校验失败、429 限流、503 依赖不可用。错误格式 `{"detail":"可读原因"}`；其他异常返回通用 500。

不接受前端 owner_id、任意 Qdrant filter 或存储路径。当前列表适合个人小规模课程，尚未提供游标分页。

## V0.2 高校与共享约定

- 只有本机运维 CLI 能初始化管理员，没有注册自助提权或默认管理员。高校、可信邮箱域名和审核接口均校验角色。
- 绑定高校不等于认证。校园邮箱必须精确匹配已审核域名；请求只返回 review_id/期限，不能从 API 获取验证码。token 单次使用、10 分钟有效、最多 5 次尝试。
- 凭证图片使用 /identity/credential，独立私有目录，8MB 以内，不进入 Document/OCR/LLM/向量。审核后删除原图，历史 DTO 无文件路径/学号/邮箱用户名。
- 换校撤销旧认证/成员/共享；停用域名也使相关邮箱认证失效。
- shared-courses 是校园目录，私人 courses 继续严格 owner-only。加入目录后再显式 PUT shared-link；同名不自动关联。
- 所有共享都先 pending，用户声明来源与传播授权，管理员核对课程、错误、重复、隐私、授权和解析修订文本。审核须 expected_revision，拒绝须原因，自审/旧修订审批拒绝。
- shared-materials 的 approved 结果需同校认证 + active 成员 + active 授权 + approved + 当前源修订及源关联/作者身份仍有效；pending/rejected 普通用户只能查询本人记录。
- 预览/下载每次查库并 no-store；取消后旧 grant_id 永久失效，重新提交新建授权 ID；已下载到本地的文件不能追溯删除。
- 修改描述/来源/授权重新进入审核，源资料修订同事务撤销旧批准；删除自己的上传不会误删他人的独立记录/原件引用。
- duplicates 只比较本人及已授权可读资料，Hash 或 Jaccard 提示不自动删除。public 范围尚未实现，返回 422。
- 详细配置与边界见 [V0.2 高校共享说明](v0.2-campus-sharing.md)，表与事务见 [数据库增量](v0.2-database.md)。

## V0.3 共享知识库与学习画像约定

- 共享上传/修改范围新增 provenance_kind：teacher/student_notes/ai_inference/unknown，修改来源须重新审核。
- shared-courses/{id}/knowledge-base 返回当前授权且完成索引的来源清单、统一题库、映射冲突和公共别名；refresh 幂等补建，失败版本可重新排入。
- search 仅检索共享 Collection，按当前可读 projection IDs 过滤，命中后再次验证授权和修订；撤销链接与旧向量均不可复用。
- analysis 的 compare_ids 要求加入每个课程，且高校/课程编号/专业一致；返回去重整体统计和教师/学期分组，不合并同名异课。
- corrections 提交知识点别名或两份版本绑定的重复试卷；moderation/knowledge-corrections 需独立管理员审核，拒绝自审、循环和过期来源。
- contributions/me 仅返回本人聚合贡献；非作者每天每份上传最多计一次使用，不返回使用者列表。
- courses/{id}/learning-profile、adaptive/preview、adaptive/start 均为私人 owner-only。预览隐藏答案，开始返回原有安全考试 DTO，沿用答题/交卷/评分/错题接口。
- 开始共享练习会显式保存个人练习快照；撤销后禁止新的检索、组卷和引用生成，已保存个人答卷与学习记录仍归本人。
- 配置、公式、数据与评测限制见 [V0.3 使用说明](v0.3-shared-knowledge.md)、[数据库](v0.3-database.md)、[评测](v0.3-evaluation.md)。

## 资料提取与课程表单交互更新

- documents/extract-all 原子排入当前课程未确认资料，复用当前修订的活动解析/提取任务；已确认内容跳过，返回逐文件状态及计数。
- documents.processing 为当前修订最新解析/提取/索引任务状态及安全错误原因，过期任务不影响资料行；jobs.resource_name 显示对应文件或学习资源名称。
- course-options/schools 为登录后的只读高校名称补全，名称前缀优先；与高校身份、域名和共享权限无关。
- study-plan 接受可选 JSON exam_date/minutes；日期变更与有效考点分析刷新、计划创建同一事务，取消/失败不保存。保留旧空 body 和 query minutes 用法。
- UI 移除课程表单中的考试日期/类型/教学版本输入，历史字段保留；完整行为见 [交互调整说明](document-experience-update.md)。

## V1.0 学生产品与运维

- GET account/summary 仅统计本人资源；PUT account/profile 仅允许 display_name/onboarding_done/ai_consent/image_ai_consent，拒绝角色/邮箱等额外字段。默认未授权外发。
- POST account/password 验证当前密码、替换散列并撤销其他会话；登录和修改密码按用户串行以避免旧密码并发穿透。
- POST courses/demo 幂等创建本人的五份自编文件/预置校对/分析及真实异步索引；GET demo/files/{filename} 只允许白名单示例，不接受任意路径。
- 外发模型请求同时校验平台与当前课程所有者授权；共享来源用于新生成还校验源作者授权。旧学习记录不会因撤回而泄漏或删除。
- 文档 processing.progress 报告实际解析 completed/total/stage，OCR/未知模型阶段不伪造进度百分比。
- ready 是有超时的 PG/Redis/Qdrant 就绪探针；ops/status 仅管理员可见聚合积压和 Worker 心跳，不导出学生内容。
- 请求体准入覆盖声明长度与分块上传；凭证、文件与 JSON 仍有各自业务上限。产品流程及部署边界见 [核心流程](core-flows-v1.md) 和 [部署文档](deployment-v1.md)。

## 自动分类与课程建议

- 上传 kind 可省略或为 auto，解析后本地分类；显式六种类型兼容且不被覆盖，修正仍校验修订号。
- course-options/names?q=简称 返回常见完整名称、本人的有效高校目录候选及当前学期；不自动加入、绑定或授权。
- 新课程空学期使用中国时区当前学期建议；shared-courses 查询支持已知简称扩展，认证和成员权限保持不变。
- 规则、持久化兼容及限制见 [自动整理说明](automatic-intake.md)。

## 分段提取与批量恢复

- 文档解析后按题号/跨页建立片段检查点；一次领取处理一个片段并重新入队，processing.progress 的 extract 阶段单位为片段。
- extract/extract-all 和 jobs/{id}/retry 复用同修订的有效片段检查点；旧修订和已确认资料不能被旧任务覆盖。
- Extraction.unresolved 保存未通过业务/引用校验的候选；文档确认时非空返回 422，需人工补全或明确忽略。未恢复候选不进入题库、练习和统计，其余通过校验的题可自动使用。
- 通用 jobs 列表隐藏 result.extraction 内部片段文本；上传和排入新提取任务超过账号待处理上限返回 429，保留已接收资料。
- 完整配置、缓存与额度语义见 [大文件与批量恢复](extraction-recovery.md)。

## 课程资料体验

- answer-style 为本人当前课程答案样例与本地风格依据；生成图使用该上下文，保留来源，不宣称学校统一标准。
- documents/{id}/repair 排入有界相邻原文补全；缺失内容不可猜造，通过原文与结构校验的题可自动使用，未恢复项单独保留。Extraction 新增 answer_fragments/repairs/repair_summary。
- extract-all/single extract 跳过同修订已完成任务，返回 skipped_completed；force=true 为明确重新提取，活动任务仍复用。documents.extracted 用于前端控制。
- analysis.rows.estimate 单独表示当前资料试算，不替换正式历史 score；原文提及、待确认与不完整资料明确区分，来源变更时 GET 提供当前只读重算。
- DELETE documents/{id} 撤销共享和下载、取消源任务并清空检查点，来源题目退出当前题库；已保存私人学习快照保留。
- 公式、权限和验证见 [课程资料体验](course-material-experience.md)。

## 自动匹配与解题（2026-11-02）

- POST courses/{id}/prepare?retry_failed=false 排入私有课程有界协调；GET preparation 返回 questions/answered/matched_answers/ai_answers/pending/unrecovered/failed_answers/image_supported。本人 AI 授权及平台配置同时有效才会外发。
- 通过来源与结构校验的题自动可用，verification.mode=automatic/human_confirmed=false；不冒充人工确认。答案按来源、题号和试卷身份关联，多小问按 path 保存；缺答使用独立核验的 AI 解答。
- 未知分值允许生成解答但不分配官方得分；是否可组卷仍取决于原有分值/答案/评分点要求。
- image_ai_consent 默认 false，图像请求执行前再次校验，默认最多前 6 页；不处理学籍凭证。文档 processing 支持 vision，课程 jobs 支持 study_sync。
- DELETE courses/{id} 先取消活动任务，再进入原有清理；文件删除撤销当前答案匹配来源。重复 bulk 不重提已完成资料。
- 配置、事务、授权及限制见 [自动处理设计](automatic-preparation.md)。

## 数学资料修复

- POST courses/{id}/documents/{document_id}/reprocess 显式从原件建立新修订，取消旧源任务和对应题目的活动生成任务，撤销旧共享审核；人工确认资料需先保存为草稿，外部用户返回 404。
- Page.layout 保存卷别/页角色/栏框；question.answer_sources 保存跨页精确片段。extract-v6 只向模型发送当前有效正文，旧 original_text 仅供本地溯源。
- 原题解答忽略前端变式题型/难度参数，数学核验继续执行；变式题仍校验目标难度。审核传输失败可保留 generation_checkpoint，重试前校验当前依赖；质量拒绝不复用。
- 真实资料数量/关联与缓存验收边界见 [数学资料修复](math-material-fix.md)。

## 前端版本与缓存

- GET frontend-version 为公开只读构建标识，不返回路径或配置，响应 no-store；HTML 入口同样 no-store，带指纹的静态资源可 immutable 缓存。新客户端发现版本变化时提示显式刷新，不自动丢弃输入。

## 生成任务反馈

- jobs 新增 generation_kind=answer/variant，生成阶段保存在 stage；输入、租约及内部 generation_checkpoint 不向任务列表返回。
- 同题同类活动生成复用；失败重试若已有同类活动任务返回该任务 ID。原题解答重试同时更新 auto_solution.job_id。
- 生成引用只在实际引用的 evidence_ids 内验证，并恢复原文空白/Unicode 展示差异；无依据仍拒绝发布。
- 页面进度、就地结果与验证见 [生成反馈](generation-feedback.md)。

## 考试速通

- courses/{id}/sprint：GET 本人最新报告与来源/画像/日期过期标识，POST 确定性计算及事务保存，不调用模型。
- sprint/{report_id}/tasks：PUT 仅修改本课程已有任务；sprint/train：POST 最多5个独立阶段变式任务，批次键+槽位幂等，沿用队列准入与执行授权。
- sprint/exam：POST 当前核心或 S 级考点限时自测，返回答案隐藏的考试 DTO 和实际题型结构；不足不伪造。
- sprint/backtest：POST 先按年份切断训练资料，输出留出年 Recall/NDCG/分值覆盖等；缺数据返回 null。
- 公式、来源与评估限制见 [考试速通](exam-sprint.md)，数据库 head c182ef09a621。

- 速通页面采用榜单/专项练习/计划/回测分视图；移除每日时间输入，旧 daily_minutes 参数与报告继续兼容。考点直达、单题分页与证据弹窗均复用原接口，无新增授权范围。

## 成本与自动恢复

- GET courses/{id}/ai-usage：本人课程/账号用量及北京时间零点恢复指引；POST ops/model-circuit/reset 仅管理员可在充值后清除402暂停，不清预算。
- 默认不再全课程自动生成答案；渐进练习默认1道，显式支持3/5道。请求前预留token，成功缓存不外发，任务ID不进入语义缓存输入。
- GET courses/{id}/sprint/backtest-options：逐文件可用年份和排除原因。回测仅使用已校验题目，完整分值覆盖保持严格，学年按结束年保守分组。
- 自动候选先本地校验，少量有界恢复后无法恢复的片段退出活动题库；旧补全接口对已完成策略返回幂等状态，不重复计费。资料修正也不发布不可信候选。
- 详细公式、实际数据和服务余额边界见 [成本修复](cost-control-and-recovery.md)。

## 独立年份识别

- sprint/backtest-options 的来源包含 date_evidence（候选、来源、可信度和冲突）；date_basis 保持兼容。文件名、全文及页边文字独立判定，必要时局部本地 OCR，不重新请求模型。
- 年份补处理、人工覆盖及学年/年级区别见 [年份提取](exam-year-extraction.md)。

## 临时额度开关

- ai-usage 返回 budget_enabled；false 时不执行课程/账号每日次数与token预算，数值字段仍保留配置和用量用于审计。HTTP402余额暂停仍生效。PASSAI_AI_BUDGET_ENABLED 默认true，本机部署当前按用户要求设false。

## 学生入口精简（2026-11-03）

- 独立study-plan、learning-profile和adaptive页面已从学生前台移除，课程刷新不再读取study-plan，首页开始练习直接进入题库。既有接口保留所有权校验和数据兼容，内部画像仍服务考试速通；没有删除用户学习记录或变更API契约。

## 证明题答案边界

- 资料原答案若仅为待证结论或卷面元信息会被隔离，当前题目可携带reference_answer_issue；生成上下文与检查点策略升级以避免复用污染答案。失败任务不代表答案已更新。规则与定向数据修复见 [答案边界](proof-answer-boundaries.md)。

## 变式练习与重试

- jobs返回target_type/target_difficulty以显示真实出题目标；原始input/内部检查点继续隐藏。
- quality失败的显式retry保留目标、带retry_feedback重新出题；网络review超时复用已验证草稿。没有增加自动无限重试。
- 判重、筛选与速通独立设置见 [修正说明](variant-practice-fix.md)。

## 方法多样性

- 学生前台不再提供渐进批次生成入口；旧sprint/train API保留兼容。单题与批次发布均检查同源历史重复，变式独立核验必须显式给出novelty_match。
- 每个新显式变式任务拥有独立生成轮次和少量历史短题干；不自动付费重试。见 [方法多样性](variant-method-diversity.md)。

## 生成可靠性与来源修正

- AnswerBundle兼容新增默认空solution_steps；单题推导写入steps或full，不用parts承载。steps在本地拼接完整正文；选择题仅接受已有标签或唯一匹配的选项值。
- 上游HTTP5xx不是应用额度不足，保留手动重试；不自动无限付费重试。
- 原件核验修正保存source_correction与修订，派生旧题_source_stale不可重新确认；旧终态任务可标记cancelled/source_corrected并保留原结果。详见 [生成可靠性](generation-robustness.md)。

## 速通生命周期 v2

- sprint GET读取已保存报告与轻量过期判断，不付费生成。旧算法报告stale=true；POST仍需显式确认目标。
- sample_count/distinct_years按符合来源和日期校验的独立历史卷统计，允许部分卷；complete_sample_count/scored_sample_count分别统计完整与可计分整卷，source_audit解释逐文件资格。
- sprint/exam在课程锁内继续同focus未到期考试，返回resumed=true及原场次；首次创建直接返回安全答卷。考试列表DTO兼容增加sprint_report_id/sprint_focus，不泄露答案。
- 方案缓存、独立任务同步、预设确认、计划与CSP边界见 [速通生命周期](sprint-lifecycle-fix.md)。

## 变式规格与质量 v5

- generate兼容新增variation_mode=consolidation/structure/integrated，默认基础巩固；GenerationSpec由服务端验证真实知识点/可读资料ID构建并保存，客户端不能伪造验证状态。
- Question.content.validation/lifecycle区分独立验算、待核对与人工采用；失败草稿仅在Job.result.variant_draft中保留，不能直接确认发布。
- PUT questions/{id}编辑/确认重新验算并核对来源；POST questions/{id}/discard软丢弃；GET generation-metrics返回本人课程按题型/模式的分子分母和质量比率，无样本null。
- 来源失败旧任务重试不创建无效新任务（409）；若已有新活动任务仍复用其ID。状态、数学支持边界与测试样本见 [v5 说明](variant-generation-v5.md)。

## 跨课程备考组织

- GET/PUT study-units读取或版本化替换本人课程的单元、题族与小问角色；expected_revision冲突409，外课程ID/无效小问422。来源修订变化后旧映射暂停，不修改原题与原始分值。
- GenerationSpec兼容增加source_revision与problem_families；没有关联时为空，不增加模型调用。
- 覆盖分值为单元内去重后的已知小问分值，共同覆盖不可跨单元求和，未知小问不均摊总分。详见 [备考组织](study-unit-organization.md)。

## 错题收藏与同结构新卷

- GET/PUT mistakes提供本人课程收藏及幂等成员设置，保留历史，隐藏失效/考试未结束来源。
- paper-simulations/templates返回逐文件/卷别实际结构，POST排入断点任务；/{exam_id}/start才建立考试截止时间，准备与考试中递归隐藏答案。
- 普通jobs返回进度但隐藏paper_roots/paper_draft，模拟专用题不进入普通questions列表。source_signature和revision防止旧模板发布。
- 结构校验、题型验证及资料不足限制见 [错题库与同结构新卷](paper-simulation-and-mistakes.md)。
