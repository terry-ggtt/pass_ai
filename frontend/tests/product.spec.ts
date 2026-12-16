import {execFileSync} from 'node:child_process';
import {test,expect} from '@playwright/test';
import path from 'node:path';

test('新生引导 → 自编示例 → 一键分析与练习 → 上传进度 → 个人中心与移动端',async({page})=>{
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`campus-browser-product-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Student-product-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await expect(page.getByRole('heading',{name:'第一次使用，先走这四步'})).toBeVisible();
  await page.screenshot({path:'test-results/v1-first-use.png',fullPage:true});
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高等数学 · 示例课程',exact:true})).toBeVisible();
  await expect(page.getByText(/这是项目自编示例课程/)).toBeVisible();
  await page.getByRole('button',{name:'进入考试速通',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByLabel('排序方式',{exact:true}).selectOption('exam');
  await page.getByRole('button',{name:/：查看依据$/}).first().click();
  await expect(page.getByRole('dialog',{name:'考点证据'})).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'备考概览',exact:true}).click();
  await page.getByRole('button',{name:'开始练习',exact:true}).click();
  await expect(page.getByRole('heading',{name:'典型原题与速记卡片',exact:true})).toBeVisible();
  await page.getByRole('button',{name:/^课程资料/}).click();
  await page.getByText('第一次上传？查看资料使用说明',{exact:true}).click();
  await expect(page.getByRole('link',{name:'下载一份自编示例试卷'})).toBeVisible();
  await page.locator('input[type=file]').setInputFiles(path.resolve('../samples/calculus/calculus-2024.pdf'));
  await expect(page.getByRole('region',{name:'文件上传进度'})).toContainText('已接收，等待后台处理');
  await expect(page.getByRole('progressbar',{name:'calculus-2024.pdf 上传进度'})).toHaveAttribute('value','100');
  await page.screenshot({path:'test-results/v1-upload-progress.png',fullPage:true});
  await page.getByRole('button',{name:'个人中心',exact:true}).click();
  await expect(page.getByLabel('允许外部 AI 处理我选择的课程资料片段',{exact:true})).not.toBeChecked();
  await page.getByLabel('如何称呼你',{exact:true}).fill('认真复习的同学');
  await page.getByRole('button',{name:'保存个人设置',exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:'个人设置已保存'})).toBeVisible();
  await page.getByRole('button',{name:'我的课程',exact:true}).click();
  await page.getByRole('button',{name:'我知道了',exact:true}).click();
  await expect(page.getByRole('heading',{name:'第一次使用，先走这四步'})).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading',{name:/认真复习的同学/})).toBeVisible();
  await expect(page.getByRole('heading',{name:'第一次使用，先走这四步'})).toHaveCount(0);
  await page.setViewportSize({width:390,height:844});
  await expect(page.getByRole('button',{name:'个人中心',exact:true})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/v1-mobile-courses.png',fullPage:true});
});

/** Clean only this scenario's synthetic account through the existing guarded cleanup command; preserve real users even if a test fails. */
test.afterEach(async({page})=>{
  const response=await page.request.get('/api/v1/auth/me');if(!response.ok())return;
  const user=await response.json();if(!user.email?.startsWith('campus-browser-product-'))return;
  const csrf=(await page.context().cookies()).find(cookie=>cookie.name==='passai_csrf')?.value||'';
  await page.request.put('/api/v1/account/profile',{headers:{'X-CSRF-Token':csrf},data:{ai_consent:false,image_ai_consent:false}});
  const owned=await (await page.request.get('/api/v1/courses')).json();
  for(const course of owned)expect((await page.request.delete('/api/v1/courses/'+course.id,{headers:{'X-CSRF-Token':csrf}})).ok()).toBe(true);
  execFileSync('docker',['exec','passai-production-api-1','python','/app/scripts/seed_campus_browser.py','--cleanup',user.id]);
});
