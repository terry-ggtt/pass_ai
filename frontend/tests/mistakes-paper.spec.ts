import {execFileSync} from 'node:child_process';
import {test,expect} from '@playwright/test';

/** Real private collection membership plus controlled paper-job DTOs verify new navigation, indexed math, progress and timer entry without paid AI. */
test('速通收藏可取消，移除旧入口，同结构新卷进度与考试上下标',async({page})=>{
  let generationPosts=0,phase='idle',templateId='';
  await page.goto('/');await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`campus-browser-paper-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Paper-ui-2026!');await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await expect(page.getByRole('button',{name:'考点分析',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'题库练习',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'考试速通',exact:true}).click();await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByLabel('排序方式',{exact:true}).selectOption('exam');await page.getByRole('button',{name:/^练习：/}).first().click();
  await page.getByRole('button',{name:'加入错题库',exact:true}).click();
  await expect(page.getByRole('button',{name:'取消加入错题库',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'错题库',exact:true}).click();await expect(page.locator('.question-card')).toHaveCount(1);
  await page.reload();await expect(page.locator('.question-card')).toHaveCount(1);
  await page.getByRole('button',{name:'取消加入错题库',exact:true}).click();await expect(page.locator('.question-card')).toHaveCount(0);
  const course=(await (await page.request.get('/api/v1/courses')).json())[0],base='/api/v1/courses/'+course.id;
  const templates=await (await page.request.get(base+'/paper-simulations/templates')).json();templateId=templates.find((t:any)=>t.ready).id;
  const content={stem:'已知 $f(x1,x2,x3)=x1^2+2x2^2+4x1x2$，求 $x1$ 对应项。',type:'calculation',score:10,options:{},children:[{stem:'计算 $x1^2$ 的系数',type:'fill',score:5,children:[],options:{}},{stem:'计算 $x2^2$ 的系数',type:'fill',score:5,children:[],options:{}}]};
  const template=templates.find((t:any)=>t.id===templateId);
  await page.route('**'+base+'/paper-simulations/templates',route=>route.fulfill({json:[{...template,key:templateId,filename:'自编复合题模板.pdf',total_score:10,structure:[{type:'calculation',score:10,options:0,children:[{type:'fill',score:5,options:0,children:[]},{type:'fill',score:5,options:0,children:[]}]}]}]}));
  const paper:any={id:'ui-new-paper',title:'同结构新模拟卷',mode:'generated_template',state:'prepared',deadline:new Date(Date.now()+3600000).toISOString(),server_time:new Date().toISOString(),items:[{id:'ui-item',question_id:'generated-only',content}],responses:{},save_version:0,grading:{}};
  await page.route('**'+base+'/jobs',route=>route.fulfill({json:phase==='idle'?[]:[{id:'ui-paper-job',kind:'paper_generate',resource_id:templateId,state:phase,result:{progress:{completed:phase==='succeeded'?1:0,total:1},...(phase==='succeeded'?{exam_id:paper.id}:{})}}]}));
  await page.route('**'+base+'/exams',route=>route.fulfill({json:phase==='succeeded'?[paper]:[]}));
  await page.route('**'+base+'/paper-simulations',route=>{generationPosts++;const input=route.request().postDataJSON();expect(input.document_id).toBe(templateId);expect(input.acknowledge_extracted_structure).toBe(true);phase='queued';return route.fulfill({status:202,json:{job_id:'ui-paper-job'}});});
  await page.route('**'+base+'/exams/ui-new-paper/responses',route=>{paper.responses={...paper.responses,...route.request().postDataJSON().responses};paper.save_version++;return route.fulfill({json:paper});});
  await page.route('**'+base+'/paper-simulations/ui-new-paper/start',route=>{paper.state='in_progress';return route.fulfill({json:paper});});
  await page.getByRole('button',{name:'个人中心',exact:true}).click();
  // Grant only the synthetic owner's text permission; all generation requests below are intercepted.
  await page.evaluate(async()=>{const csrf=document.cookie.split('; ').find(c=>c.startsWith('passai_csrf='))?.split('=')[1]||'';await fetch('/api/v1/account/profile',{method:'PUT',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify({ai_consent:true})});});
  await page.reload();await page.getByRole('button',{name:'考试模拟',exact:true}).click();
  await page.getByRole('combobox',{name:'选择模板试卷',exact:true}).selectOption(templateId);
  await expect(page.getByRole('button',{name:'生成同结构新试卷',exact:true})).toBeDisabled();
  await page.getByRole('checkbox',{name:/我已核对当前模板结构/}).check();
  await page.getByRole('button',{name:'生成同结构新试卷',exact:true}).click();
  await expect(page.getByRole('button',{name:'生成同结构新试卷',exact:true})).toBeDisabled();
  await expect(page.getByText('0/1 道大题',{exact:true})).toBeVisible();expect(generationPosts).toBe(1);
  phase='succeeded';await page.getByRole('button',{name:'刷新数据',exact:true}).click();
  await page.getByRole('button',{name:'开始考试',exact:true}).click();
  await expect(page.getByLabel('第 1 题作答（多个小问请分别注明编号）')).toBeVisible();
  const stem=page.locator('.exam-question .question-stem').first();await expect(stem.locator('.katex-html').first()).toBeVisible();
  await expect(stem.locator('annotation').first()).toContainText('x_{1}');await expect(stem.locator('.katex-error')).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'按原卷结构生成新模拟题',exact:true})).toHaveCount(0);
  await page.getByLabel('第 1 题作答（多个小问请分别注明编号）').fill('逐小问写出的作答');
  await page.getByRole('button',{name:'保存并返回模拟卷列表',exact:true}).click();
  await expect(page.getByRole('heading',{name:'按原卷结构生成新模拟题',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'继续考试',exact:true}).click();
  await expect(page.getByLabel('第 1 题作答（多个小问请分别注明编号）')).toHaveValue('逐小问写出的作答');
  await page.reload();await expect(page.getByLabel('第 1 题作答（多个小问请分别注明编号）')).toHaveValue('逐小问写出的作答');
  await page.screenshot({path:'test-results/new-paper-math-indices.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
});

/** Clean only this scenario's synthetic account through the existing guarded cleanup command; preserve real users even if a test fails. */
test.afterEach(async({page})=>{
  const response=await page.request.get('/api/v1/auth/me');if(!response.ok())return;
  const user=await response.json();if(!user.email?.startsWith('campus-browser-paper-'))return;
  const csrf=(await page.context().cookies()).find(cookie=>cookie.name==='passai_csrf')?.value||'';
  await page.request.put('/api/v1/account/profile',{headers:{'X-CSRF-Token':csrf},data:{ai_consent:false,image_ai_consent:false}});
  const owned=await (await page.request.get('/api/v1/courses')).json();
  for(const course of owned)expect((await page.request.delete('/api/v1/courses/'+course.id,{headers:{'X-CSRF-Token':csrf}})).ok()).toBe(true);
  execFileSync('docker',['exec','passai-production-api-1','python','/app/scripts/seed_campus_browser.py','--cleanup',user.id]);
});
