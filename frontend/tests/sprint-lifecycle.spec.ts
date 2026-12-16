import {test,expect,type Page} from '@playwright/test';

/** Group saved task stages without losing IDs, persistence, day boundaries, knowledge identity or practice navigation. */
test('同一考点合并展示，阶段独立保存并按考点分页',async({page})=>{
  await demo(page);
  const response=page.waitForResponse(r=>r.url().endsWith('/sprint')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  const report=await (await response).json();
  const point=report.payload.rows[0];
  const stages=['典型原题与核心知识','原题解答与得分步骤','同题型到跨题型练习','限时检查与失分补救'];
  report.payload.tasks=Array.from({length:10},(_,index)=>stages.map((label,stage)=>({id:`unit-${index}-${stage}`,knowledge_id:index===0?point.knowledge_id:`synthetic-${index}`,name:index<2?point.name:`测试考点${index}`,stage:String(stage),label,minutes:10,day:1,state:'todo'}))).flat();
  report.payload.tasks.push({...report.payload.tasks[0],id:'next-day',day:2,label:'典型原题与核心知识（续）'});
  const writes:string[]=[];
  await page.route('**/api/v1/courses/*/sprint',route=>route.fulfill({json:report}));
  await page.route('**/api/v1/courses/*/sprint/*/tasks',async route=>{
    const body=route.request().postDataJSON();writes.push(body.task_id);
    const task=report.payload.tasks.find((t:{id:string})=>t.id===body.task_id);
    task.state=body.done?'done':'todo';await route.fulfill({json:report});
  });
  await page.reload();await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('tab',{name:'冲刺计划',exact:true}).click();
  await expect(page.locator('.sprint-plan-unit')).toHaveCount(8);
  await expect(page.locator('.sprint-plan-unit h3').filter({hasText:point.name})).toHaveCount(2);
  const first=page.locator('.sprint-plan-unit').first();
  await expect(first.getByRole('button',{name:'去练习',exact:true})).toHaveCount(1);
  await expect(first).toContainText('已完成 0 / 4 个阶段 · 参考 40 分钟');
  await first.locator('summary').click();await first.locator('input').first().check();
  await expect(first).toContainText('已完成 1 / 4 个阶段');expect(writes).toEqual(['unit-0-0']);
  await page.getByLabel('计划任务分页').getByRole('button',{name:'下一页'}).click();
  await expect(page.locator('.sprint-plan-unit')).toHaveCount(2);
  await page.getByLabel('计划日期').selectOption('2');
  await expect(page.locator('.sprint-plan-unit')).toHaveCount(1);
  await page.locator('.sprint-plan-unit summary').click();
  await expect(page.locator('.sprint-plan-unit')).toContainText('典型原题与核心知识（续）');
  await page.getByLabel('计划日期').selectOption('1');
  await page.locator('.sprint-plan-unit').first().getByRole('button',{name:'去练习'}).click();
  await expect(page.getByRole('tab',{name:'专项练习',exact:true})).toHaveAttribute('aria-selected','true');
  await page.getByRole('tab',{name:'冲刺计划',exact:true}).click();
  await expect(page.locator('.sprint-plan-unit').first()).toContainText('已完成 1 / 4 个阶段');
  await page.setViewportSize({width:390,height:844});
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/sprint-plan-grouped-mobile.png',fullPage:true});
  await page.reload();await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('tab',{name:'冲刺计划',exact:true}).click();
  await expect(page.locator('.sprint-plan-unit').first()).toContainText('已完成 1 / 4 个阶段');
});

/** Create a private self-authored demo via UI; all course evidence is local and no paid AI permission is enabled. */
async function demo(page:Page){
  await page.goto('/');await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`sprint-lifecycle-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Sprint-lifecycle-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
}

/** Presets require submit; late saved-report reads cannot overwrite a newly confirmed report and tab return uses an immediate private cache. */
test('预设不提交，返回速通无需刷新，慢旧响应不覆盖新目标',async({page})=>{
  await demo(page);
  let posts=0;
  page.on('request',request=>{if(request.method()==='POST'&&request.url().endsWith('/sprint'))posts++;});
  await page.getByRole('button',{name:'我只剩 1 天',exact:true}).click();
  await expect(page.getByLabel('剩余天数',{exact:true})).toHaveValue('1');
  expect(posts).toBe(0);
  await expect(page.getByText('目标已调整，尚未应用',{exact:false})).toBeVisible();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高价值考点榜单',exact:true})).toBeVisible();
  expect(posts).toBe(1);
  await expect(page.locator('.exam-sprint')).toContainText('3 套可用历史卷 · 3 个年份 · 3 套完整试卷');
  let release!:()=>void;
  const delayed=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/api/v1/courses/*/sprint',async route=>{
    if(route.request().method()!=='GET'){await route.continue();return;}
    const response=await route.fetch();await delayed;await route.fulfill({response});
  });
  await page.getByRole('button',{name:'错题库',exact:true}).click();
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高价值考点榜单',exact:true})).toBeVisible({timeout:1500});
  await page.getByRole('button',{name:'调整备考目标',exact:true}).click();
  await page.getByLabel('剩余天数',{exact:true}).fill('3');
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await expect(page.locator('.sprint-intro')).toContainText('剩余 3 天');
  release();
  await expect(page.locator('.sprint-intro')).toContainText('剩余 3 天');
  await expect(page.locator('.sprint-intro progress')).toHaveCount(0);
  await expect(page.locator('.success.toast')).toHaveCount(0,{timeout:6500});
  await page.screenshot({path:'test-results/sprint-return-cache.png',fullPage:true});
});

/** Removed student modules have no indirect sprint entries or background reads; saved old modules fall back to available navigation. */
test('移除独立考点题库入口，收藏模拟新入口可用',async({page})=>{
  const retired:string[]=[];
  page.on('request',request=>{if(/\/(analysis|wrong-questions)(?:[/?]|$)|\/sprint\/exam$/.test(request.url()))retired.push(request.url());});
  await demo(page);
  await expect(page.getByRole('button',{name:'模拟考试',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'错题复习',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByRole('tab',{name:'冲刺计划',exact:true}).click();
  await expect(page.getByRole('button',{name:/核心考点限时自测|检查 S 级|更多模拟考试|继续未完成的自测/})).toHaveCount(0);
  const owner=await (await page.request.get('/api/v1/auth/me')).json();
  const courses=await (await page.request.get('/api/v1/courses')).json();
  for(const tab of ['analysis','questions']){
    await page.evaluate(({owner,courseId,tab})=>sessionStorage.setItem('passai:position:'+owner,JSON.stringify({courseId,tab,screen:'course'})),{owner:owner.id,courseId:courses[0].id,tab});
    await page.reload();await expect(page.getByRole('button',{name:'考试速通',exact:true})).toBeVisible();
    await page.getByRole('button',{name:'错题库',exact:true}).click();
    await expect(page.getByRole('heading',{name:'错题库',exact:true})).toBeVisible();
  }
  expect(retired).toEqual([]);
});

/** Failed initial reads expose recovery instead of a permanently disabled empty form; retry is read-only until the user explicitly builds. */
test('首次方案读取失败可直接恢复，不出现卡住的禁用空表单',async({page})=>{
  let first=true;
  await page.route('**/api/v1/courses/*/sprint',async route=>{
    if(first&&route.request().method()==='GET'){first=false;await route.abort('failed');return;}
    await route.continue();
  });
  await demo(page);
  await expect(page.getByRole('alert')).toContainText('速通方案读取失败');
  await expect(page.getByRole('button',{name:'生成 / 调整速通方案',exact:true})).toBeEnabled();
  await page.getByRole('button',{name:'重新读取方案',exact:true}).click();
  await expect(page.getByRole('button',{name:'重新读取方案',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高价值考点榜单',exact:true})).toBeVisible();
});
