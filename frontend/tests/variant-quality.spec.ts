import {test,expect} from '@playwright/test';

/** Real private demo: source targets are independent, and page reload restores module, selected knowledge and exact source ID without generating on view changes. */
test('固定出题规则，刷新恢复课程模块和当前题目',async({page})=>{
  let paid=0;page.on('request',request=>{if(request.method()==='POST'&&request.url().endsWith('/generate'))paid++;});
  await page.goto('/');await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`variant-position-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Variant-position-2026!');await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByLabel('排序方式',{exact:true}).selectOption('exam');
  await page.getByRole('button',{name:/^练习：/}).first().click();
  await expect(page.getByLabel('本题出题规则')).toContainText('综合进阶＋结构变式');
  await expect(page.getByLabel('本题目标难度',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'下一题',exact:true}).click();
  const id=await page.locator('.sprint-practice-card').getAttribute('data-question-id');
  await expect(page.getByLabel('本题出题规则')).toContainText('难度：标准');
  await expect(page.getByLabel('本题变式模式',{exact:true})).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading',{name:'考试速通',exact:true})).toBeVisible();
  await expect(page.getByRole('tab',{name:'专项练习',exact:true})).toHaveAttribute('aria-selected','true');
  await expect(page.locator('.sprint-practice-card')).toHaveAttribute('data-question-id',id!);
  expect(paid).toBe(0);
});

/** Route-shaped generation fixture tests badges, local preview/edit/confirm/discard and blocked source retry; these responses never queue paid work. */
test('待核对结果可编辑丢弃，来源失败提示修复资料而非反复请求',async({page})=>{
  await page.route('**/api/v1/frontend-version',route=>route.fulfill({json:{build_id:'simulated-newer-build'}}));
  await page.goto('/');await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`variant-edit-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Variant-edit-2026!');await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高等数学 · 示例课程',exact:true})).toBeVisible();
  await expect(page.getByText('页面已有更新，请保存当前输入后刷新。',{exact:true})).toBeVisible();
  await expect(page.locator('.frontend-update')).toHaveCSS('position','static');
  const course=(await (await page.request.get('/api/v1/courses')).json())[0];
  const originals=await (await page.request.get(`/api/v1/courses/${course.id}/questions`)).json();
  const source=originals[0];let discarded=false,edited=false;
  const variant={...source,id:'ui-review-variant',origin:'generated',confirmed:false,content:{...source.content,stem:'解释导数在经济情境中的含义',reference_answer:'待核对的参考解释',validation:{status:'review_required',method:'unsupported',reason:'暂无独立语义验算'},lifecycle:{state:'review_required'},provenance:{original_question_id:source.id}}};
  await page.route('**/api/v1/courses/*/questions',route=>route.fulfill({json:[...originals,...(discarded?[]:[variant])]}));
  await page.route('**/api/v1/courses/*/questions/ui-review-variant',async route=>{const command=route.request().postDataJSON();variant.content={...variant.content,...command.content};edited=true;await route.fulfill({json:variant});});
  await page.route('**/api/v1/courses/*/questions/ui-review-variant/discard',route=>{discarded=true;return route.fulfill({json:{discarded:true}});});
  await page.route('**/api/v1/courses/*/jobs',route=>route.fulfill({json:[{id:'source-failure',kind:'generate',resource_id:source.id,generation_kind:'variant',state:'failed',error:'变式题依据不能定位到资料',stage:'checking_content',result:{}}]}));
  await page.getByRole('button',{name:'考试速通',exact:true}).click();await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();await page.getByLabel('排序方式',{exact:true}).selectOption('exam');await page.getByRole('button',{name:'练习：'+source.content.knowledge[0],exact:true}).click();
  const result=page.locator('.variant-result');await expect(result).toContainText('待核对：模型审核或人工确认不等于独立验算');
  await expect(result).not.toContainText('答案已独立验算');
  await result.getByRole('button',{name:'编辑',exact:true}).click();await page.getByRole('form',{name:'编辑待核对变式'}).getByRole('textbox',{name:'参考答案',exact:true}).fill('已人工修正的解释');
  await result.screenshot({path:'test-results/variant-draft-editor.png'});
  await page.getByRole('button',{name:'保存为待核对草稿',exact:true}).click();await expect.poll(()=>edited).toBe(true);
  await expect(result).toContainText('已人工修正的解释');await result.getByRole('button',{name:'丢弃',exact:true}).click();await expect(result).toHaveCount(0);
  const card=page.locator('.question-card').first();await expect(card.getByRole('button',{name:'重试生成变式题',exact:true})).toHaveCount(0);
  await card.getByRole('button',{name:'检查课程资料',exact:true}).click();await expect(page.getByRole('heading',{name:'课程资料',exact:true})).toBeVisible();
});
