import {test,expect} from '@playwright/test';

/** UI-only sanitized legacy fixture over a real private demo: invalid source answers must not masquerade as current AI results or trigger paid work. */
test('证明题排除错误资料答案后显示原因与按需生成入口',async({page})=>{
  let paid=0;
  /** Track generation submissions, excluding local report calculation. */
  page.on('request',request=>{if(request.method()==='POST'&&/\/(generate|sprint\/train)(\?|$)/.test(request.url()))paid++;});
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`proof-boundary-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Proof-boundary-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.route('**/api/v1/courses/*/questions',async route=>{
    const response=await route.fetch(),rows=await response.json();
    if(rows.length){rows[0].content={...rows[0].content,type:'proof',stem:'设向量非零，证明该单向量组线性无关。',options:{},reference_answer:'',answer_source:null,answer_sources:[],rubric:[],children:[],answer_bundle:null,answer_matches:[],linked_reference:null,reference_answer_issue:'答案仅重复题目或待证结论，未包含解题过程'};}
    await route.fulfill({response,json:rows});
  });
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高等数学 · 示例课程',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('button',{name:'我只剩 1 天',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByLabel('排序方式',{exact:true}).selectOption('type');
  await page.getByRole('button',{name:/证明题 ·/}).click();
  const card=page.locator('.type-examples .question-card');
  await expect(card).toContainText('已排除错误的资料答案');
  await expect(card).not.toContainText('资料原答案');
  await expect(card.getByRole('button',{name:'生成解答与得分步骤',exact:true})).toBeVisible();
  await expect(card).not.toContainText('学号');
  await page.screenshot({path:'test-results/proof-answer-isolation.png',fullPage:true});
  expect(paid).toBe(0);
});
