import {test,expect} from '@playwright/test';

/** Real private demo: type grouping uses current sources, exposes answers without paid work, and the preview close action stays inside the scrolling modal. */
test('按题型查看课程例题与得分方法，预览滚动后仍可关闭',async({page})=>{
  const generated:string[]=[];
  /** Record only paid-generation submissions; deterministic report creation is permitted. */
  page.on('request',request=>{if(request.method()==='POST'&&/\/(generate|sprint\/train)(\?|$)/.test(request.url()))generated.push(request.url());});
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`type-examples-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Type-examples-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高等数学 · 示例课程',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('button',{name:'我只剩 1 天',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByLabel('排序方式',{exact:true}).selectOption('type');
  const examples=page.locator('.type-examples');
  await expect(examples.getByRole('button',{name:/选择题 ·/})).toHaveAttribute('aria-pressed','true');
  await expect(examples.getByRole('region',{name:'选择题得分方法'})).toContainText('排除干扰项');
  await expect(examples.locator('.sprint-answer')).toHaveAttribute('open','');
  await expect(examples).toContainText('资料原答案');
  await examples.getByRole('button',{name:/简答题 ·/}).click();
  await expect(examples.getByRole('region',{name:'简答题得分方法'})).toContainText('关键术语');
  await expect(examples.locator('.question-card').first()).toContainText('导数');
  await page.screenshot({path:'test-results/type-examples-desktop.png',fullPage:true});
  await page.getByRole('button',{name:'下一道例题',exact:true}).click();
  await expect(examples).toContainText('第 2 /');
  await page.setViewportSize({width:390,height:844});
  await expect(examples.getByRole('button',{name:/简答题 ·/})).toBeVisible();
  await page.screenshot({path:'test-results/type-examples-mobile.png',fullPage:true});
  await page.getByRole('button',{name:'课程资料',exact:false}).first().click();
  await page.getByRole('button',{name:'预览 / 修正',exact:true}).first().click();
  const modal=page.locator('.document-editor'),close=page.getByRole('button',{name:'关闭预览',exact:true});
  await modal.evaluate(node=>{node.scrollTop=node.scrollHeight;});
  await expect.poll(async()=>{const m=await modal.boundingBox(),c=await close.boundingBox();return !!m&&!!c&&c.y>=m.y&&c.y+c.height<=m.y+m.height;}).toBe(true);
  await page.screenshot({path:'test-results/sticky-preview-close.png'});
  await close.click();
  await expect(modal).toHaveCount(0);
  expect(generated).toEqual([]);
});
