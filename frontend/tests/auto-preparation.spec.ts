import {test,expect} from '@playwright/test';
import {execFileSync} from 'node:child_process';
import path from 'node:path';

/** Verify fixture uploads, source-bound answers and owner deletion through the browser; page is an isolated authenticated test session. */
test('上传后无需确认：独立答案匹配、缺答自动解题、课程侧栏删除',async({page})=>{
  test.skip(process.env.PASSAI_AUTO_E2E!=='1','Requires isolated synthetic model protocol and explicit test configuration.');
  execFileSync(path.resolve('../.venv/Scripts/python.exe'),['-c',`from pathlib import Path
import pymupdf
root=Path('../data/auto-e2e');root.mkdir(parents=True,exist_ok=True)
for filename,text in [('2026高数试卷.pdf','自编自动流程验收，非真实历年试卷。\\n1. 选择题（2分）：1+1=?\\nA. 1  B. 2\\n2. 简答题：说明加法 1+2 的计算过程。\\n本题未标注分值。'),('2026高数答案.pdf','自编答案资料，非学校标准。\\n1. B\\n解：先写条件，再列式计算，最后写结论。')]:
 pdf=pymupdf.open();p=pdf.new_page();p.insert_text((48,60),text,fontname='china-s',fontsize=12);pdf.save(root/filename)
`]);
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`auto-browser-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Automatic-browser-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'创建第一门课程',exact:true}).click();
  await page.getByLabel('课程名称',{exact:true}).fill('自动准备浏览器验收');
  await page.getByRole('button',{name:'保存课程',exact:true}).click();
  await page.getByLabel('允许外部 AI 处理我选择的课程资料片段',{exact:true}).check();
  await page.locator('input[type=file]').setInputFiles([path.resolve('../data/auto-e2e/2026高数试卷.pdf'),path.resolve('../data/auto-e2e/2026高数答案.pdf')]);
  await expect(page.locator('.doc-row')).toHaveCount(2);
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('button',{name:'生成 / 调整速通方案',exact:true}).click();
  await page.getByRole('tab',{name:'专项练习',exact:true}).click();
  await expect(page.locator('.question-card')).toHaveCount(1,{timeout:60000});
  const choice=page.locator('.question-card').filter({hasText:'1+1=?'});
  await expect(choice.getByRole('heading',{name:/已匹配资料答案/})).toBeVisible({timeout:60000});
  await page.getByRole('button',{name:'下一题',exact:true}).click();
  await page.locator('.sprint-answer > summary').click();
  const solved=page.locator('.question-card').filter({hasText:'说明加法 1+2'});
  await expect(solved.getByRole('heading',{name:'AI 解答 · 解题过程',exact:true})).toBeVisible({timeout:60000});
  await expect(solved).toContainText('1+2=3');
  await expect(page.getByRole('button',{name:'核对无误，确认题目',exact:true})).toHaveCount(0);
  await page.screenshot({path:'test-results/automatic-provided-and-ai-answers.png',fullPage:true});
  const courses=await (await page.request.get('/api/v1/courses')).json();
  const base='/api/v1/courses/'+courses[0].id;
  const documents=await (await page.request.get(base+'/documents')).json();
  expect(documents.every((d:any)=>d.extraction.verification.human_confirmed===false)).toBe(true);
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'删除当前课程',exact:true}).click();
  await expect(page.getByRole('option',{name:/自动准备浏览器验收/})).toHaveCount(0);
  expect((await page.request.get(base)).status()).toBe(404);
  expect((await page.request.get(base+'/documents/'+documents[0].id+'/download')).status()).toBe(404);
});
