import {test,expect} from '@playwright/test';

/** Real demo with mocked generation submission: filters affect existing cards, settings affect only future requests, and sprint defaults are local to its source. */
test.skip('独立题库模块已移除：题库筛选立即生效，速通出题不继承题库残留设置',async({page})=>{
  let submitted:any=null;
  /** Enable consent only in the UI fixture; server preferences stay false and generation is intercepted, so no paid task is queued. */
  await page.route('**/api/v1/auth/login',async route=>{const response=await route.fetch(),body=await response.json();body.user.preferences={...body.user.preferences,ai_consent:true};await route.fulfill({response,json:body});});
  await page.route('**/api/v1/auth/me',async route=>{const response=await route.fetch(),body=await response.json();body.preferences={...body.preferences,ai_consent:true};await route.fulfill({response,json:body});});
  await page.route('**/api/v1/courses/*/generate',async route=>{submitted=route.request().postDataJSON();await route.fulfill({status:202,json:{job_id:'fixture-variant-job'}});});
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`variant-controls-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Variant-controls-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高等数学 · 示例课程',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'题库练习',exact:true}).click();
  await expect(page.locator('.question-card')).toHaveCount(6);
  await page.getByLabel('查看题型',{exact:true}).selectOption('short');
  await expect(page.locator('.question-card')).toHaveCount(3);
  await page.getByLabel('查看难度',{exact:true}).selectOption('hard');
  await expect(page.locator('.question-card')).toHaveCount(0);
  await expect(page.getByText('暂无符合筛选条件的题目',{exact:false})).toBeVisible();
  await page.getByRole('button',{name:'清除筛选',exact:true}).click();
  await expect(page.locator('.question-card')).toHaveCount(6);
  await page.locator('.question-card').first().getByLabel('本题变式题型',{exact:true}).selectOption('fill');
  await page.locator('.question-card').first().getByLabel('本题目标难度',{exact:true}).selectOption('hard');
  await expect(page.locator('.question-card')).toHaveCount(6);
  await page.screenshot({path:'test-results/variant-filter-settings.png',fullPage:true});
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('button',{name:'我只剩 1 天',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByLabel('排序方式',{exact:true}).selectOption('exam');
  await page.getByRole('button',{name:/^练习：/}).first().click();
  await expect(page.getByLabel('本题变式模式',{exact:true})).toHaveValue('consolidation');
  await expect(page.getByLabel('本题目标难度',{exact:true})).not.toHaveValue('hard');
  await expect(page.getByLabel('渐进练习数量',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:/渐进练习/})).toHaveCount(0);
  await page.getByRole('button',{name:'生成同考点变式题',exact:true}).click();
  await expect.poll(()=>submitted?.kind).toBe('variant');
  const courses=await (await page.request.get('/api/v1/courses')).json();
  const questions=await (await page.request.get('/api/v1/courses/'+courses[0].id+'/questions')).json();
  const source=questions.find((q:any)=>q.id===submitted.question_id);
  expect(submitted.type).toBe(source.content.type);
  expect(submitted.difficulty).toBe(source.content.difficulty||'medium');
  await page.setViewportSize({width:390,height:844});
  await expect(page.getByLabel('本题目标难度',{exact:true})).toBeVisible();
  await page.screenshot({path:'test-results/sprint-variant-target-mobile.png',fullPage:true});
});
