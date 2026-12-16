import {execFileSync} from 'node:child_process';
import {test,expect} from '@playwright/test';

/** Drive durable task-shaped responses through submission, queue, failure/retry and successful inline publication; no external model is called. */
test('生成任务有阶段进度、防重复、失败重试和原题旁的新题',async({page})=>{
  let phase='idle',submissions=0,retries=0,confirmed=false,failResultOnce=true,failure='生成质量检查未通过：答案不够明确';
  const original={id:'original-source',origin:'historical',confirmed:true,content:{type:'fill',stem:'求 $u=xy^z$ 的全微分',score:3,knowledge:['全微分'],source:{page:1,quote:'$u=xy^z$'},reference_answer:'$du=dx+dy$',answer_bundle:{full:'由定义推导 $du=dx+dy$。',answer:'du=dx+dy',concise:'$du=dx+dy$',mnemonic:'先求偏导',structure:['用 $AA^*=|A|E$ 得 $|A^*|=|A|^{n-1}$','用 $|B^{-1}|=|B|^{-1}$'],rubric:[],parts:[{path:[0],full:'已有分段：先由 $AA^*=|A|E$ 确定关系，再代入。'}]},options:{},_verification:{mode:'automatic'}}};
  const variant={id:'generated-result',created_at:'2026-11-02T01:00:00Z',origin:'generated',confirmed:false,content:{type:'short',stem:'解释全微分与局部线性近似的关系',score:5,knowledge:['全微分'],source:{page:1,quote:'$u=xy^z$'},
    reference_answer:'全微分 $du=u_xdx+u_ydy+u_zdz$ 给出一阶线性近似。',options:{},rubric:[{point:'写出 $du$ 并解释线性近似',score:5}],provenance:{original_question_id:original.id}}};
  const exam={id:'formula-grade',title:'公式评分验收',state:'graded',responses:{},save_version:0,server_time:'2026-11-02T01:00:00Z',deadline:'2026-11-02T02:00:00Z',items:[{id:'frozen',content:original.content}],
    grading:{score:0,max_score:3,items:[{item_id:'frozen',score:0,max_score:3,kind:'deterministic',feedback:'与冻结参考答案比对',points:[{point:'解 $u_x=y^z$，故 $du=dx+dy$。',awarded:0,reason:'比较 $dx+dy$ 与作答。'}]}]}};
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`campus-browser-generation-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Generation-ui-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'创建第一门课程',exact:true}).click();
  await page.getByLabel('课程名称',{exact:true}).fill('生成反馈浏览器验收');
  await page.getByRole('button',{name:'保存课程',exact:true}).click();
  await page.getByLabel('允许外部 AI 处理我选择的课程资料片段',{exact:true}).check();
  await page.route('**/api/v1/courses/*/questions',route=>{if(phase==='succeeded'&&failResultOnce){failResultOnce=false;return route.fulfill({status:503,json:{detail:'测试：首次结果同步失败'}});}return route.fulfill({json:phase==='succeeded'?[original,{...variant,confirmed},{...variant,id:'duplicate-old-result',created_at:'2026-11-01T00:00:00Z'}]:[original]});});
  await page.route('**/api/v1/courses/*/exams',route=>route.fulfill({json:[exam]}));
  await page.route('**/api/v1/courses/*/jobs',route=>route.fulfill({json:phase==='idle'?[]:[{id:retries?'job-2':'job-1',kind:'generate',generation_kind:'variant',resource_id:original.id,
    target_type:'fill',target_difficulty:'medium',variation_mode:'integrated_structure',state:phase,stage:phase==='cancelled'?'source_corrected':phase==='running'?'generating_content':phase==='failed'?'checking_content':'queued',error:phase==='failed'?failure:'',result:phase==='succeeded'?{question_id:variant.id}:{}}]}));
  await page.route('**/api/v1/courses/*/generate',async route=>{const payload=route.request().postDataJSON();expect(payload.type).toBe(original.content.type);expect(payload.difficulty).toBe('medium');expect(payload.variation_mode).toBe('integrated_structure');submissions++;await new Promise(resolve=>setTimeout(resolve,700));phase='queued';await route.fulfill({status:202,json:{job_id:'job-1'}});});
  await page.route('**/api/v1/courses/*/jobs/job-1/retry',async route=>{retries++;phase='queued';await route.fulfill({status:202,json:{job_id:'job-2'}});});
  await page.route('**/api/v1/courses/*/questions/generated-result',async route=>{confirmed=true;await route.fulfill({json:{...variant,confirmed:true}});});
  await page.route('**/api/v1/courses/*/sprint',route=>route.fulfill({json:{id:'ui-sprint',payload:{config:{days:2,total_score:100,target_score:60,foundation:'weak',types:[],top_k:20},rows:[],examples:[{question_id:original.id}],tasks:[],sample_count:0,distinct_years:0,complete_sample_count:0,scored_sample_count:0,algorithm_version:'sprint-v2'}}}));
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('tab',{name:'专项练习',exact:true}).click();
  const card=page.locator('.question-card').first();
  await expect(card.locator('.question-generation select')).toHaveCount(0);
  await card.getByRole('button',{name:'生成同考点变式题',exact:true}).click();
  await expect(card.getByRole('progressbar',{name:'变式题生成进度'})).toBeVisible();
  await expect(card.getByRole('button',{name:'变式题处理中…',exact:true})).toBeDisabled();
  await expect(card.getByText('变式题：已提交，正在排队',{exact:true})).toBeVisible();
  expect(submissions).toBe(1);
  phase='running';
  await expect(card.getByText('变式题：正在生成内容',{exact:true})).toBeVisible({timeout:10000});
  await page.screenshot({path:'test-results/generation-running.png',fullPage:true});
  phase='failed';
  await expect(card.getByRole('button',{name:'重试生成变式题',exact:true})).toBeVisible({timeout:10000});
  await expect(card.getByText('这次结果未通过检查',{exact:true})).toBeVisible();
  await card.getByText('查看详细原因',{exact:true}).click();
  await expect(card.getByText('生成质量检查未通过：答案不够明确',{exact:true})).toBeVisible();
  await page.route('**/api/v1/courses/*/analysis',route=>route.fulfill({status:503,json:{detail:'测试：无关分析失败不阻止题目更新'}}));
  failure='模型服务请求失败 HTTP 503；请检查配置、额度或重试';
  await page.getByRole('button',{name:'刷新数据',exact:true}).click();
  await expect(card.getByText('生成服务暂时不可用',{exact:true})).toBeVisible();
  await expect(card).toContainText('不是应用内额度问题');
  await expect(card.getByRole('button',{name:'查看额度与恢复办法',exact:true})).toHaveCount(0);
  await page.screenshot({path:'test-results/provider-503-retry.png',fullPage:true});
  await card.getByRole('button',{name:'重试生成变式题',exact:true}).click();
  await expect(card.getByRole('progressbar',{name:'变式题生成进度'})).toBeVisible();
  expect(retries).toBe(1);
  phase='succeeded';
  await expect(card.getByRole('heading',{name:'同考点变式题 · 1 道',exact:true})).toBeVisible({timeout:10000});
  await expect(page.locator('.question-card')).toHaveCount(1);
  await expect(card.getByText(variant.content.stem,{exact:true})).toBeVisible();
  await expect(card).toContainText('已合并显示 1 条相同内容');
  await card.locator('.sprint-answer > summary').click();
  await expect(card.getByRole('region',{name:'已有解答分段'})).toContainText('已有分段');
  await expect(card.locator('.solution-structure .katex-html').first()).toBeVisible();
  await card.locator('.ai-solution>details').evaluate(node=>{(node as HTMLDetailsElement).open=true;});
  await expect(card.locator('.solution-structure .katex-html')).toHaveCount(3);
  await expect(card.locator('.solution-structure .katex-html').first()).toBeVisible();
  await card.getByRole('button',{name:'核对无误，加入题库',exact:true}).click();
  await expect(card.getByText('AI 变式题 1 · 已加入题库',{exact:true})).toBeVisible();
  await page.screenshot({path:'test-results/generation-inline-result.png',fullPage:true});
  phase='cancelled';
  await page.getByRole('button',{name:'刷新数据',exact:true}).click();
  await expect(card.locator('.generation-status')).toHaveCount(0);
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'课程设置',exact:true}).click();
  await page.getByRole('button',{name:'删除课程与资料',exact:true}).click();
});

/** Revoke consent and remove only this scenario's synthetic courses; retain unrelated user data on failure. */
test.afterEach(async({page})=>{
  const response=await page.request.get('/api/v1/auth/me');if(!response.ok())return;
  const user=await response.json();if(!user.email?.startsWith('campus-browser-generation-'))return;
  const csrf=(await page.context().cookies()).find(cookie=>cookie.name==='passai_csrf')?.value||'';
  await page.request.put('/api/v1/account/profile',{headers:{'X-CSRF-Token':csrf},data:{ai_consent:false,image_ai_consent:false}});
  for(const course of await (await page.request.get('/api/v1/courses')).json())await page.request.delete('/api/v1/courses/'+course.id,{headers:{'X-CSRF-Token':csrf}});
  execFileSync('docker',['exec','passai-production-api-1','python','/app/scripts/seed_campus_browser.py','--cleanup',user.id]);
});
