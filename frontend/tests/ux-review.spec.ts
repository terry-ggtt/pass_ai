import {test,expect} from '@playwright/test';
/** Verify removed controls, descending coverage and evidence-order practice using owned demo data. */
test('覆盖排序与单元连续练习',async({page})=>{
  await page.goto('/');await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`ux-review-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Study-units-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  const panel=page.locator('.study-units');
  await expect(panel.locator('.coverage-value').first()).toBeVisible();
  await expect(panel.getByRole('button',{name:'调整归并',exact:true})).toHaveCount(0);
  const scores=(await panel.locator('.coverage-value').allTextContents()).map(s=>parseFloat(s));
  expect(scores).toEqual([...scores].sort((a,b)=>b-a));
  await panel.locator('.study-unit-row button').first().click();
  const entries=panel.locator('.study-unit-detail details');
  expect(await entries.count()).toBeGreaterThan(2);
  await entries.nth(1).locator('summary').click();
  await entries.nth(1).getByRole('button',{name:'练习完整原题（保留共同条件）'}).click();
  await expect(panel.getByLabel('单元练习分页')).toContainText('第 2 /');
  await panel.getByRole('button',{name:'下一题',exact:true}).click();
  await expect(panel.getByLabel('单元练习分页')).toContainText('第 3 /');
  await panel.getByRole('button',{name:'上一题',exact:true}).click();
  await expect(panel.getByLabel('单元练习分页')).toContainText('第 2 /');
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});
