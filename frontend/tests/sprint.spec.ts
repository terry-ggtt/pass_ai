import {test,expect,type Page} from '@playwright/test';

/** Register a private synthetic browser owner and open their self-authored demo course; no AI consent is granted. */
async function openDemo(page:Page){
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`sprint-browser-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Sprint-browser-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
}

/** Real API flow: compact mutually exclusive views, direct knowledge practice, evidence dialog, persisted plan, replay and private scored exam. */
test('速通分视图，考点直接练习，移除每日时间并保留计划与原题练习',async({page})=>{
  await openDemo(page);
  await expect(page.getByLabel('每天复习分钟',{exact:true})).toHaveCount(0);
  await page.getByLabel('目标分数',{exact:true}).fill('60');
  await page.getByRole('button',{name:'我只剩 1 天',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高价值考点榜单',exact:true})).toBeVisible();
  await expect(page.getByRole('tab',{name:'考点榜单',exact:true})).toHaveAttribute('aria-selected','true');
  await expect(page.locator('.question-card')).toHaveCount(0);
  await expect(page.getByLabel('训练截止年份',{exact:true})).toHaveCount(0);
  await expect(page.getByLabel('目标分数',{exact:true})).toHaveCount(0);
  await expect(page.locator('.exam-sprint')).toContainText('3 套完整试卷');
  await page.getByLabel('排序方式',{exact:true}).selectOption('exam');
  await page.getByRole('button',{name:/：查看依据$/}).first().click();
  await expect(page.getByRole('dialog',{name:'考点证据'})).toContainText('2023');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog',{name:'考点证据'})).toHaveCount(0);
  await page.locator('.sprint-rank').first().click();
  await expect(page.getByRole('tab',{name:'专项练习',exact:true})).toHaveAttribute('aria-selected','true');
  await expect(page.getByRole('heading',{name:/· 专项练习$/})).toBeFocused();
  await expect(page.locator('.question-card')).toHaveCount(1);
  await expect(page.locator('.sprint-answer')).not.toHaveAttribute('open');
  await page.getByRole('button',{name:'下一题',exact:true}).click();
  await expect(page.getByLabel('练习题分页')).toContainText('第 2 /');
  await page.getByRole('button',{name:'返回考点榜单',exact:true}).click();
  await expect(page.locator('.question-card')).toHaveCount(0);
  await page.getByLabel('排序方式',{exact:true}).selectOption('speed');
  await page.getByRole('tab',{name:'冲刺计划',exact:true}).click();
  await page.locator('.sprint-plan-unit details').first().locator('summary').click();
  await page.locator('.sprint-task input').first().check();
  await expect(page.getByRole('heading',{name:/冲刺计划 · 已完成 1/})).toBeVisible();
  await page.getByRole('button',{name:'调整备考目标',exact:true}).click();
  await expect(page.getByLabel('每天复习分钟',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await expect(page.getByRole('tab',{name:'考点榜单',exact:true})).toHaveAttribute('aria-selected','true');
  await page.getByRole('tab',{name:'冲刺计划',exact:true}).click();
  await expect(page.getByRole('heading',{name:/冲刺计划 · 已完成 1/})).toBeVisible();
  await page.reload();
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('tab',{name:'冲刺计划',exact:true}).click();
  await expect(page.getByRole('heading',{name:/冲刺计划 · 已完成 1/})).toBeVisible();
  await page.getByRole('tab',{name:'历史回测',exact:true}).click();
  await expect(page.locator('.sprint-task')).toHaveCount(0);
  await page.locator('.history-eligibility summary').click();
  await expect(page.locator('.history-eligibility')).toContainText('正文依据：考试年份:2023');
  await page.getByLabel('训练截止年份',{exact:true}).fill('2024');
  await page.getByLabel('验证年份',{exact:true}).fill('2025');
  await page.getByRole('button',{name:'运行历史回测',exact:true}).click();
  await expect(page.locator('.exam-sprint')).toContainText('训练 2 套 · 验证 1 套');
  await expect(page.locator('.exam-sprint')).not.toContainText('资料或学习情况已更新，请重新生成');
  await page.getByRole('tab',{name:'专项练习',exact:true}).click();
  await expect(page.getByRole('button',{name:/渐进练习/})).toHaveCount(0);
  await page.getByRole('tab',{name:'考点榜单',exact:true}).click();
  await page.screenshot({path:'test-results/sprint-compact-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.getByLabel('排序方式',{exact:true}).selectOption('exam');
  await page.screenshot({path:'test-results/sprint-compact-mobile.png',fullPage:true});
  await page.locator('.sprint-rank').first().click();
  await expect(page.locator('.question-card')).toHaveCount(1);
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/sprint-point-practice-mobile.png',fullPage:true});
  await page.setViewportSize({width:1367,height:871});
  await page.getByRole('tab',{name:'冲刺计划',exact:true}).click();
  await expect(page.getByRole('button',{name:'核心考点限时自测',exact:true})).toHaveCount(0);
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'删除当前课程',exact:true}).click();
});

/** Extend only the report UI fixture to cover rank pagination, empty points and real matching questions omitted from the typical top-K list. */
test('分页考点仍可定位对应题目，不把无题考点替换成其他题',async({page})=>{
  await openDemo(page);
  await page.route('**/api/v1/courses/*/sprint',async route=>{
    const response=await route.fetch(),report=await response.json();
    if(!report?.payload?.rows?.length){await route.fulfill({response,json:report});return;}
    const actual=report.payload.rows;
    const extras=Array.from({length:6},(_,i)=>({...actual[0],knowledge_id:'empty-'+i,name:'无题测试考点'+i,examples:[],evidence:[],exam_rank:i+1,study_rank:i+1}));
    await route.fulfill({response,json:{...report,payload:{...report.payload,examples:[],rows:[...extras,...actual.map((row:any,i:number)=>({...row,exam_rank:i+7,study_rank:i+7}))]}}});
  });
  await page.getByRole('button',{name:'我只剩 1 天',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByLabel('排序方式',{exact:true}).selectOption('exam');
  await expect(page.locator('.sprint-rank')).toHaveCount(6);
  await page.getByRole('button',{name:'练习：无题测试考点0',exact:true}).click();
  await expect(page.locator('.question-card')).toHaveCount(0);
  await expect(page.getByRole('tabpanel')).toContainText('暂无已提取可用的原题');
  await page.getByRole('button',{name:'返回考点榜单',exact:true}).click();
  await page.getByLabel('考点榜单分页').getByRole('button',{name:'下一页',exact:true}).click();
  await expect(page.locator('.sprint-rank')).toHaveCount(2);
  await page.locator('.sprint-rank').first().click();
  await expect(page.locator('.question-card')).toHaveCount(1);
  await expect(page.getByRole('heading',{name:/· 专项练习$/})).toBeVisible();
  await page.getByRole('button',{name:'返回考点榜单',exact:true}).click();
  await expect(page.getByLabel('考点榜单分页')).toContainText('2 / 2');
  await page.locator('.sprint-rank').first().click();
  let generationCalls=0;
  await page.route('**/api/v1/courses/*/generate',route=>{generationCalls++;return route.fulfill({status:202,json:{job_id:'ui-only-answer'}});});
  await page.getByRole('button',{name:'生成解答与得分步骤',exact:true}).click();
  await expect(page.locator('.sprint-answer')).toHaveAttribute('open');
  await expect(page.getByText('请先开启 AI 资料处理授权。',{exact:true})).toBeVisible();
  expect(generationCalls).toBe(0);
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'删除当前课程',exact:true}).click();
});
