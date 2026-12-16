import {test,expect} from '@playwright/test';
import path from 'node:path';

test('真实上传与人工确认 → 考点证据 → 题库；精简入口（不冒充真实模型验收）', async ({page})=>{
  test.setTimeout(180000);
  const retiredRequests:string[]=[];
  /** Track requests to removed standalone features throughout this real upload/analysis flow. */
  page.on('request',request=>{if(/\/(study-plan|learning-profile|adaptive)(\/|\?|$)/.test(request.url()))retiredRequests.push(request.url());});
  const email=`browser-${Date.now()}@example.com`;
  await page.goto('/');
  await page.screenshot({path:'test-results/login.png',fullPage:true});
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(email);
  await page.getByLabel('密码',{exact:true}).fill('Browser-test-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'创建第一门课程'}).click();
  await page.getByLabel('课程名称',{exact:true}).fill('高等数学 · 浏览器验收');
  await page.getByRole('button',{name:'保存课程',exact:true}).click();
  for(const year of [2023,2024,2025]){
    await page.getByRole('spinbutton',{name:'考试年份',exact:true}).fill(String(year));
    await page.locator('input[type=file]').setInputFiles(path.resolve(`../samples/calculus/calculus-${year}.pdf`));
    await expect(page.getByText(`calculus-${year}.pdf`,{exact:true})).toBeVisible();
    const row=page.locator('.doc-row').filter({hasText:`calculus-${year}.pdf`});
    await expect(row.getByRole('button',{name:'预览 / 修正'})).toBeEnabled({timeout:60000});
    await row.getByRole('button',{name:'预览 / 修正'}).click();
    await page.getByLabel('卷面总分',{exact:true}).fill('5');
    await page.getByLabel('完整试卷',{exact:true}).check();
    await page.getByText('高级：完整提取结构修正（含来源与评分点）',{exact:true}).click();
    await page.locator('.code-text').fill(JSON.stringify({questions:[{year,type:'choice',stem:'函数 x² 的导数是？',score:5,knowledge:['导数的计算'],source:{page:1,quote:'导数'},options:{A:'x',B:'2x'},reference_answer:'B',answer_source:{page:1,quote:'参考答案：B'},children:[],rubric:[]}],signals:[],warnings:[]}));
    await page.getByRole('button',{name:'确认并建立索引'}).click();
    await expect(page.locator('.modal-backdrop')).toHaveCount(0);
  }
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByLabel('排序方式',{exact:true}).selectOption('exam');
  await page.getByRole('button',{name:/：查看依据$/}).first().click();
  await expect(page.getByRole('dialog',{name:'考点证据'})).toBeVisible();
  await page.screenshot({path:'test-results/evidence.png',fullPage:true});
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button',{name:'模拟考试',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'错题复习',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'复习计划',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'学习画像与自适应',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'备考概览',exact:true}).click();
  await page.getByRole('button',{name:'开始练习',exact:true}).click();
  await expect(page.getByRole('heading',{name:'考试速通',exact:true})).toBeVisible();
  expect(retiredRequests).toEqual([]);
  await page.screenshot({path:'test-results/streamlined-course-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await expect(page.getByRole('button',{name:'考试速通',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'复习计划',exact:true})).toHaveCount(0);
  await page.screenshot({path:'test-results/streamlined-course-mobile.png',fullPage:true});
});

test('移动端登录页面可使用',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto('/');
  await expect(page.getByRole('button',{name:'登录',exact:true})).toBeVisible();
  await expect(page.getByLabel('邮箱',{exact:true})).toBeVisible();
  await page.screenshot({path:'test-results/mobile-login.png',fullPage:true});
});
