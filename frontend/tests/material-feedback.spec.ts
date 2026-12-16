import {test,expect} from '@playwright/test';
import path from 'node:path';

test('现有资料试算、课程答案风格、确认后跳过与错传资料删除',async({page})=>{
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`material-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Material-browser-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'创建第一门课程',exact:true}).click();
  await page.getByLabel('课程名称',{exact:true}).fill('资料试算与答案风格验收');
  await page.getByRole('button',{name:'保存课程',exact:true}).click();
  await page.locator('input[type=file]').setInputFiles(path.resolve('../samples/calculus/calculus-2023.pdf'));
  const row=page.locator('.doc-row');
  await expect(row).toHaveCount(1);
  await expect(row.getByRole('button',{name:'预览 / 修正',exact:true})).toBeEnabled({timeout:30000});
  const courses=await (await page.request.get('/api/v1/courses')).json();
  const base='/api/v1/courses/'+courses[0].id;
  const documents=await (await page.request.get(base+'/documents')).json();
  const doc=documents[0],text=doc.pages[0].text;
  const position=text.indexOf('说明导数');
  expect(position).toBeGreaterThanOrEqual(0);
  const source={page:doc.pages[0].page,quote:text.slice(position,position+20)};
  const answerPosition=text.lastIndexOf('参考答案');
  expect(answerPosition).toBeGreaterThanOrEqual(0);
  const answerQuote=text.slice(answerPosition,answerPosition+55);
  const token=(await page.context().cookies()).find(cookie=>cookie.name==='passai_csrf')!.value;
  const response=await page.request.put(base+'/documents/'+doc.id,{headers:{'X-CSRF-Token':token},data:{...doc,
    expected_revision:doc.revision,confirm:false,extraction:{questions:[{type:'short',stem:'说明导数的定义',score:5,knowledge:['导数'],source}],
    signals:[],warnings:[],answer_fragments:[{label:'第二题',text:answerQuote,knowledge:['导数'],source:{page:1,quote:answerQuote}}]}}});
  expect(response.status()).toBe(200);
  // Statistical and style services remain private APIs after their standalone pages were removed.
  const analysis=await page.request.post(base+'/analysis',{headers:{'X-CSRF-Token':token},data:{}});
  expect(analysis.status()).toBe(200);expect((await analysis.json()).payload.rows[0].estimate).toBeTruthy();
  const style=await (await page.request.get(base+'/answer-style')).json();expect(style.examples.length).toBe(1);
  await page.getByRole('button',{name:'刷新数据',exact:true}).click();
  await page.getByRole('button',{name:/^课程资料/}).click();
  await row.getByRole('button',{name:'预览 / 修正',exact:true}).click();
  await page.getByRole('button',{name:'确认并建立索引',exact:true}).click();
  await expect(page.getByRole('button',{name:'全部提取',exact:true})).toBeDisabled();
  page.once('dialog',dialog=>dialog.accept());
  await row.getByRole('button',{name:'删除',exact:true}).click();
  await expect(page.locator('.doc-row')).toHaveCount(0);
  expect((await page.request.get(base+'/documents/'+doc.id+'/download')).status()).toBe(404);
  expect((await (await page.request.get(base+'/answer-style')).json()).status).toBe('insufficient');
});
