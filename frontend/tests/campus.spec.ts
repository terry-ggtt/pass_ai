import {test,expect,type BrowserContext,type Page} from '@playwright/test';
import {execFileSync} from 'node:child_process';
import path from 'node:path';
const server=process.env.PASSAI_E2E_BASE_URL||'http://127.0.0.1:8000';

test('两名认证用户共享课程资料，审核通过可下载，撤销后旧链接失效且私人学习记录隔离',async({browser})=>{
  test.setTimeout(150000);
  const root=path.resolve('..');
  const seed=JSON.parse(execFileSync(path.join(root,'.venv/Scripts/python.exe'),['scripts/seed_campus_browser.py'],{cwd:root,env:{...process.env,PYTHONPATH:path.join(root,'backend')},encoding:'utf8'}).trim());
  const contexts:BrowserContext[]=[];
  /** Open an isolated real browser session for a synthetic fixture account; cookie login is verified by the running API. */
  async function login(role:string):Promise<{context:BrowserContext,page:Page}>{
    const context=await browser.newContext();contexts.push(context);context.setDefaultTimeout(15000);context.setDefaultNavigationTimeout(20000);
    const response=await context.request.post(server+'/api/v1/auth/login',{data:{email:seed[role].email,password:seed[role].password}});
    expect(response.status()).toBe(200);
    const page=await context.newPage();await page.goto(server+'/');return {context,page};
  }
  /** Submit a clearly synthetic credential via UI; no actual person or university affiliation is certified. */
  async function submitIdentity(page:Page){
    await page.getByRole('button',{name:'高校与共享资料库',exact:true}).click();
    await page.getByLabel('高校搜索',{exact:true}).fill(seed.university.code);
    await page.getByRole('button',{name:'搜索高校',exact:true}).click();
    await expect(page.getByLabel('绑定高校',{exact:true}).locator('option[value="'+seed.university.id+'"]')).toHaveCount(1);
    await page.getByLabel('绑定高校',{exact:true}).selectOption(seed.university.id);
    await page.getByRole('button',{name:'保存高校绑定',exact:true}).click();
    await expect(page.getByLabel('凭证图片',{exact:true})).toBeVisible();
    await page.getByLabel('凭证图片',{exact:true}).setInputFiles(path.join(root,'samples/calculus/ocr-notes.png'));
    await page.getByRole('button',{name:'提交身份审核',exact:true}).click();
    await expect(page.getByText('student_card · 待审核',{exact:false})).toBeVisible();
  }
  try{
    const a=await login('a'),b=await login('b'),operator=await login('operator'),unverified=await login('unverified');
    await a.page.getByRole('button',{name:'创建第一门课程'}).click();
    await a.page.getByLabel('课程名称',{exact:true}).fill('共享验收高等数学');
    await a.page.getByLabel('所属专业',{exact:true}).fill('计算机');
    await a.page.getByLabel('教师',{exact:true}).fill('示例教师');
    await a.page.getByLabel('学期',{exact:true}).selectOption('2026秋');
    await a.page.getByRole('button',{name:'保存课程',exact:true}).click();
    await expect(a.page.getByRole('heading',{name:'课程资料',exact:true})).toBeVisible();
    const privateCourses=await (await a.context.request.get(server+'/api/v1/courses')).json();
    const privateId=privateCourses[0].id;
    await submitIdentity(a.page);await submitIdentity(b.page);
    await operator.page.getByRole('button',{name:'高校与共享资料库',exact:true}).click();
    await operator.page.getByRole('button',{name:'审核工作台',exact:true}).click();
    for(const actor of [a,b]){
      const identity=await (await actor.context.request.get(server+'/api/v1/identity')).json();
      const reviewId=identity.history.find((r:any)=>r.state==='pending').id;
      const row=operator.page.locator('.campus-review').filter({hasText:reviewId});
      await expect(row).toBeVisible();
      await row.getByRole('button',{name:'查看待核验凭证',exact:true}).click();
      await expect(row.locator('.credential-preview')).toBeVisible();
      await row.getByRole('button',{name:'通过身份认证并删除原图',exact:true}).click();
      await expect(row).toHaveCount(0);
    }
    await a.page.getByRole('button',{name:'刷新',exact:true}).click();
    await a.page.getByRole('button',{name:'课程目录',exact:true}).click();
    await a.page.getByLabel('共享课程名称',{exact:true}).fill('共享验收高等数学');
    await a.page.getByLabel('课程编号（如有）',{exact:true}).fill('MATH-UI');
    await a.page.getByLabel('对应专业',{exact:true}).fill('计算机');
    await a.page.getByLabel('授课教师',{exact:true}).fill('示例教师');
    await a.page.getByLabel('对应学期',{exact:true}).fill('2026秋');
    await a.page.getByRole('button',{name:'创建并加入共享课程',exact:true}).click();
    await expect(a.page.getByRole('button',{name:'关联当前私人课程',exact:true})).toBeVisible();
    await a.page.getByRole('button',{name:'关联当前私人课程',exact:true}).click();
    await a.page.getByRole('button',{name:'我的共享',exact:true}).click();
    await a.page.getByRole('combobox',{name:'共享范围',exact:true}).selectOption('university_course');
    await a.page.getByLabel('资料描述',{exact:true}).fill('自编共享流程测试，不是真实历年试卷');
    await a.page.getByLabel('上传来源',{exact:true}).fill('项目自编样卷');
    await a.page.getByLabel('传播授权说明',{exact:true}).fill('作者允许测试课程成员学习使用');
    await a.page.getByLabel('我确认有权传播，资料不含不宜公开的个人信息',{exact:true}).check();
    await a.page.getByLabel('文件',{exact:true}).setInputFiles(path.join(root,'samples/calculus/calculus-2025.pdf'));
    await a.page.getByRole('button',{name:'上传新资料',exact:true}).click();
    await expect(a.page.locator('.task-row').filter({hasText:'calculus-2025.pdf'})).toBeVisible();
    await expect.poll(async()=>{const docs=await (await a.context.request.get(`${server}/api/v1/courses/${privateId}/documents`)).json();return docs[0]?.pages.length||0;},{timeout:30000}).toBeGreaterThan(0);
    await operator.page.getByRole('button',{name:'刷新',exact:true}).click();
    const request=operator.page.locator('.campus-review').filter({hasText:'calculus-2025.pdf'});
    await expect(request).toBeVisible();
    for(const box of await request.getByRole('checkbox').all())await box.check();
    // An author correction must reset the moderator's old checklist, not silently approve unseen text.
    const sourceDocs=await (await a.context.request.get(`${server}/api/v1/courses/${privateId}/documents`)).json();
    const source=sourceDocs[0];
    const csrf=(await a.context.cookies()).find(cookie=>cookie.name==='passai_csrf')!.value;
    const correction=await a.context.request.put(`${server}/api/v1/courses/${privateId}/documents/${source.id}`,{headers:{'X-CSRF-Token':csrf},data:{...source,expected_revision:source.revision,extraction:source.extraction||{},confirm:false,pages:source.pages.map((p:any,index:number)=>index===0?{...p,text:p.text+'\n人工修订文本验收标记'}:p)}});
    expect(correction.status()).toBe(200);
    await operator.page.getByRole('button',{name:'刷新',exact:true}).click();
    for(const box of await request.getByRole('checkbox').all())await expect(box).not.toBeChecked();
    await request.getByRole('button',{name:'查看解析及人工修订文本',exact:true}).click();
    await expect(request.getByText('人工修订文本验收标记',{exact:false})).toBeVisible();
    for(const box of await request.getByRole('checkbox').all())await box.check();
    await request.getByRole('button',{name:'批准共享',exact:true}).click();
    await expect(request).toHaveCount(0);
    await b.page.getByRole('button',{name:'刷新',exact:true}).click();
    await b.page.getByRole('button',{name:'课程目录',exact:true}).click();
    await b.page.getByRole('button',{name:'加入课程',exact:true}).click();
    await expect(b.page.getByRole('button',{name:'退出课程',exact:true})).toBeVisible();
    await b.page.getByRole('button',{name:'共享资料库',exact:true}).click();
    await expect(b.page.getByRole('heading',{name:'calculus-2025.pdf',exact:true})).toBeVisible();
    await b.page.getByRole('button',{name:'预览共享资料',exact:true}).click();
    await expect(b.page.locator('.modal .citation')).toBeVisible();
    await b.page.screenshot({path:'test-results/campus-preview.png',fullPage:true});
    await b.page.getByRole('button',{name:'关闭共享预览',exact:true}).click();
    const oldLink=await b.page.getByRole('link',{name:'下载并使用',exact:true}).getAttribute('href');
    const download=await b.context.request.get(server+oldLink);
    expect(download.status()).toBe(200);expect((await download.body()).subarray(0,5).toString()).toBe('%PDF-');
    await b.page.getByRole('button',{name:'课程共享知识库',exact:true}).click();
    const joined=await (await b.context.request.get(server+'/api/v1/shared-courses')).json();
    const sharedId=joined.find((c:any)=>c.joined).id;
    await b.page.getByLabel('知识库课程',{exact:true}).selectOption(sharedId);
    await expect.poll(async()=>{await b.page.getByRole('button',{name:'刷新知识库',exact:true}).click();return await b.page.getByText(/已批准 1 份 · 已索引 1 份/).count();},{timeout:30000}).toBe(1);
    await b.page.getByRole('button',{name:'计算课程考点',exact:true}).click();
    await expect(b.page.getByText(/有效历史试卷 0 份/)).toBeVisible();
    await b.page.getByLabel('共享知识库搜索',{exact:true}).fill('导数');
    await b.page.getByRole('button',{name:'语义检索',exact:true}).click();
    await expect(b.page.locator('.citation').first()).toContainText('导数');
    await b.page.screenshot({path:'test-results/shared-knowledge.png',fullPage:true});
    await b.page.getByRole('button',{name:'共享资料库',exact:true}).click();
    expect((await b.context.request.get(`${server}/api/v1/courses/${privateId}/wrong-questions`)).status()).toBe(404);
    expect((await unverified.context.request.get(server+'/api/v1/shared-materials')).status()).toBe(403);
    await a.page.getByLabel('选择我的上传资料',{exact:true}).selectOption({label:'calculus-2025.pdf'});
    await a.page.getByRole('button',{name:'取消共享',exact:true}).click();
    await expect(a.page.locator('.task-row').filter({hasText:'calculus-2025.pdf'})).toContainText('已撤回');
    expect((await b.context.request.get(server+oldLink)).status()).toBe(404);
    await b.page.getByRole('button',{name:'刷新',exact:true}).click();
    await expect(b.page.getByRole('heading',{name:'calculus-2025.pdf',exact:true})).toHaveCount(0);
    await b.page.screenshot({path:'test-results/campus-revoked.png',fullPage:true});
  }finally{execFileSync(path.join(root,'.venv/Scripts/python.exe'),['scripts/seed_campus_browser.py','--cleanup',[seed.operator.user_id,seed.a.user_id,seed.b.user_id,seed.unverified.user_id].join(',')],{cwd:root,env:{...process.env,PYTHONPATH:path.join(root,'backend')},encoding:'utf8'});await Promise.all(contexts.map(context=>context.close().catch(()=>{})));}
});
