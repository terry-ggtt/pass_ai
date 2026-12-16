import {fixturePractice} from './sprint-fixture';
import {test,expect} from '@playwright/test';

/** Real private demo lifecycle with explicit UI fixtures: nested maths, citation maths and actionable quota guidance without issuing paid generation. */
test('小问及小字公式完整显示，额度失败提供恢复指引而非反复请求',async({page})=>{
  let generations=0;
  await page.goto('/');
  await page.getByRole('button',{name:'创建账户',exact:true}).click();
  await page.getByLabel('邮箱',{exact:true}).fill(`cost-ui-${Date.now()}@example.com`);
  await page.getByLabel('密码',{exact:true}).fill('Cost-ui-2026!');
  await page.getByRole('button',{name:'注册并进入',exact:true}).click();
  await page.getByRole('button',{name:'用示例课程体验',exact:true}).click();
  await expect(page.getByRole('heading',{name:'高等数学 · 示例课程',exact:true})).toBeVisible();
  const courses=await (await page.request.get('/api/v1/courses')).json();
  const documents=await (await page.request.get('/api/v1/courses/'+courses[0].id+'/documents')).json();
  const documentId=documents[0].id;
  await page.route('**/api/v1/courses/*/documents',async route=>{
    const response=await route.fetch(),data=await response.json();
    data.find((d:any)=>d.id===documentId).pages[0].text+='\n原文参数 $x^2$。';
    await route.fulfill({response,json:data});
  });
  const question={id:'nested-source',origin:'historical',confirmed:true,content:{type:'calculation',stem:'设二次型 $f(x)=x^TAx$，求：',
    knowledge:['特征值'],score:19,source:{page:1,quote:'$x^TAx$'},options:{},children:[
      {type:'proof',stem:'证明 $A^{-1}$ 的特征值为 $1/\\lambda$。',score:null,knowledge:['特征值'],options:{},children:[],source:{page:1,quote:'$1/\\lambda$'}},
      {type:'calculation',stem:'计算 $\\det(A)$。',score:null,knowledge:['行列式'],options:{},children:[],source:{page:1,quote:'$\\det(A)$'}}]}};
  await page.route('**/api/v1/courses/*/questions',route=>route.fulfill({json:[question]}));
  await page.route('**/api/v1/courses/*/jobs',route=>route.fulfill({json:[{id:'quota-job',resource_id:question.id,kind:'generate',generation_kind:'answer',state:'failed',stage:'reading_sources',error:'该课程今日模型调用额度已用完',result:{}}]}));
  await page.route('**/api/v1/courses/*/generate',route=>{generations++;return route.fulfill({status:429,json:{detail:'不应触发'}});});
  await page.route('**/api/v1/courses/*/ai-usage',route=>route.fulfill({json:{course:{tokens:300000,token_limit:300000,calls:150,call_limit:150},account:{tokens:300000,token_limit:600000},can_request:false,provider_blocked:false,reset_at:'2026-11-04T16:00:00Z',action:'额度按北京时间每日零点恢复；已有资料和答案仍可使用。'}}));
  const evidence=[{document_id:'fixture-source',filename:'自编公式引用',year:2024,type:'proof',score:null,source:{page:1,quote:'$\\lambda^{-1}$'},stem:'证明 $A^{-1}$ 的特征值',uploads:[documentId]},
    {document_id:documentId,filename:'自编截断引用',year:2024,type:'proof',score:null,source:{page:documents[0].pages[0].page,quote:'^2$'},stem:'引用边界测试',uploads:[documentId]}];
  const row={name:'特征值',knowledge_id:'fixture-point',priority:20,speed_priority:10,band:'B',exam_rank:1,study_rank:1,examples:[{question_id:question.id}],evidence,metrics:{},trajectory:{},repeat_year_groups:[],attempts:0,mastery:null,basis:'available_materials',confidence_label:'资料有限'};
  await fixturePractice(page,[question.id],[row]);
  await page.getByRole('button',{name:'刷新数据',exact:true}).click();
  await expect(page.locator('.question-subquestion')).toHaveCount(2);
  await expect(page.locator('.question-subquestion .katex-html').first()).toBeVisible();
  await expect(page.locator('.question-subquestion .katex-error')).toHaveCount(0);
  await page.getByRole('button',{name:'查看额度与恢复办法',exact:true}).click();
  await expect(page.locator('.ai-usage')).toHaveAttribute('open');
  await expect(page.locator('.ai-usage')).toContainText('北京时间每日零点');
  expect(generations).toBe(0);
  await page.getByRole('tab',{name:'考点榜单',exact:true}).click();
  await page.getByLabel('排序方式',{exact:true}).selectOption('exam');
  await page.getByRole('button',{name:/：查看依据$/}).first().click();
  const dialog=page.getByRole('dialog',{name:'考点证据'});
  for(const summary of await dialog.locator(':scope > details > summary').all())await summary.click();
  for(const summary of await dialog.getByText('查看原文引用',{exact:true}).all())await summary.click();
  await expect(page.locator('.citation-quote .katex-html').first()).toBeVisible();
  await expect(page.locator('.citation-quote .katex-html')).toHaveCount(2);
  await expect(page.locator('.citation-quote .katex-error')).toHaveCount(0);
  await page.screenshot({path:'test-results/cost-citation-math.png',fullPage:true});
  await page.keyboard.press('Escape');
  await page.getByRole('tab',{name:'专项练习',exact:true}).click();
  await page.setViewportSize({width:390,height:844});
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
  await page.screenshot({path:'test-results/cost-nested-question-mobile.png',fullPage:true});
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'删除当前课程',exact:true}).click();
});
