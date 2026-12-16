import {fixturePractice} from './sprint-fixture';
import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

/** Exercise math presentation using an explicitly mocked question response; authentication/course lifecycle remain real, no model requests are made. */
test('数学题干与解答渲染，移动端长公式可滚动且原文HTML不执行',async({page})=>{
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`math-render-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Math-render-only-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'创建第一门课程',exact:true}).click();
  await page.getByLabel('课程名称',{exact:true}).fill('数学展示浏览器验收');
  await page.getByRole('button',{name:'保存课程',exact:true}).click();
  await page.route('**/api/v1/courses/*/questions',route=>route.fulfill({json:[{
    id:'render-only',origin:'historical',confirmed:true,content:{type:'fill',number:'一.1',paper_label:'A卷',score:3,knowledge:['全微分'],
      stem:'已知 $|A|=-\\frac{1}{3}$，$\\frac{1}{\\frac{2}{3}}$。设 $u(x,y,z)=xy^z$，求 $\\mathrm{d}u|_{(1,1,1)}$。',source:{page:1,quote:'$u=xy^z$'},
      reference_answer:'$du=dx+dy$',answer_source:{page:1,quote:'$du=dx+dy$'},
      answer_bundle:{full:'解：\\(u_x=y^z\\)，故 $du=dx+dy$。\n\n$$\\sum_{n=1}^{\\infty}\\frac{(x-1)^n}{n2^n}=\\sum_{n=1}^{\\infty}\\frac{(x-1)^n}{n2^n}=\\sum_{n=1}^{\\infty}\\frac{(x-1)^n}{n2^n}$$\n\n<img src="x" onerror="window.mathUnsafe=true">',
        concise:'$dx+dy$',mnemonic:'先求偏导再代入',structure:['求偏导','代入'],rubric:[]},
      _verification:{mode:'automatic'}}
  }]}));
  await fixturePractice(page,['render-only']);
  await page.locator('.sprint-answer > summary').click();
  await expect(page.locator('.question-card .katex-html').first()).toBeVisible();
  expect(await page.locator('.question-card .katex-html').count()).toBeGreaterThanOrEqual(6);
  await expect(page.locator('.question-card .katex-error')).toHaveCount(0);
  // A renderer/CSS version mismatch leaves script-sized fraction glyphs at body size.
  const fraction=page.locator('.question-stem .mfrac').first();
  const ratio=await fraction.locator('.sizing.reset-size6.size3').first().evaluate(element=>parseFloat(getComputedStyle(element).fontSize)/parseFloat(getComputedStyle(element.closest('.katex')!).fontSize));
  expect(ratio).toBeCloseTo(.7,2);
  await expect(fraction.locator('.frac-line')).toHaveCSS('border-bottom-style','solid');
  expect(await fraction.locator('.frac-line').evaluate(element=>element.getBoundingClientRect().width)).toBeGreaterThan(3);

  await expect(page.locator('.math-content img')).toHaveCount(0);
  expect(await page.evaluate(()=>Boolean((window as any).mathUnsafe))).toBe(false);
  await page.screenshot({path:'test-results/math-formulas-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await expect(page.locator('.katex-display').first()).toHaveCSS('overflow-x','auto');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
  await page.screenshot({path:'test-results/math-formulas-mobile.png',fullPage:true});
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'删除当前课程',exact:true}).click();
  await expect(page.getByRole('option',{name:/数学展示浏览器验收/})).toHaveCount(0);
});

/** Verify the supplied private local question snapshot, never mutate its original course; the optional path is explicitly set for real-source regression. */
test('真实高数接口题目公式与全部选择题选项可见，并提示页面版本更新',async({page})=>{
  test.skip(!process.env.PASSAI_REAL_MATH_FIXTURE,'Requires an explicitly supplied local real-source snapshot.');
  const questions=JSON.parse(readFileSync(process.env.PASSAI_REAL_MATH_FIXTURE!,'utf8'));
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`math-options-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Math-options-only-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'创建第一门课程',exact:true}).click();
  await page.getByLabel('课程名称',{exact:true}).fill('真实数学显示验收');
  await page.getByRole('button',{name:'保存课程',exact:true}).click();
  await page.route('**/api/v1/courses/*/questions',route=>route.fulfill({json:questions}));
  await fixturePractice(page,questions.map((q:any)=>q.id));
  await expect(page.locator('.question-card')).toHaveCount(1);
  for(let i=0;i<questions.length;i++){
    const card=page.locator('.question-card').first();
    await expect(card.locator('.question-stem .katex-html').first()).toBeVisible();
    await expect(card.locator('.question-option')).toHaveCount(Object.keys(questions[i].content.options||{}).length);
    if(i+1<questions.length)await page.getByRole('button',{name:'下一题',exact:true}).click();
  }
  await expect(page.locator('.question-card .katex-error')).toHaveCount(0);
  // A renderer/CSS version mismatch leaves script-sized fraction glyphs at body size.
  const fraction=page.locator('.question-stem .mfrac').first();
  const ratio=await fraction.locator('.sizing.reset-size6.size3').first().evaluate(element=>parseFloat(getComputedStyle(element).fontSize)/parseFloat(getComputedStyle(element.closest('.katex')!).fontSize));
  expect(ratio).toBeCloseTo(.7,2);
  await expect(fraction.locator('.frac-line')).toHaveCSS('border-bottom-style','solid');
  expect(await fraction.locator('.frac-line').evaluate(element=>element.getBoundingClientRect().width)).toBeGreaterThan(3);

  const vector=questions.findIndex((q:any)=>q.content.type==='choice'&&q.content.stem.includes('boldsymbol'));
  expect(vector).toBeGreaterThanOrEqual(0);
  for(let i=questions.length-1;i>vector;i--)await page.getByRole('button',{name:'上一题',exact:true}).click();
  await page.locator('.question-card').first().screenshot({path:'test-results/real-vector-question-options.png'});
  await page.route('**/api/v1/frontend-version',route=>route.fulfill({json:{build_id:'newer-test-build'}}));
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await expect(page.getByRole('button',{name:'刷新页面',exact:true})).toBeVisible();
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'删除当前课程',exact:true}).click();
});
