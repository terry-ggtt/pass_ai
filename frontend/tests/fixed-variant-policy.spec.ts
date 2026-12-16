import {test,expect} from '@playwright/test';

/** Mount the real generation card with an old failed job; verify fixed targets and migration through a new request. */
test('变式固定同题型标准难度，旧基础任务改用综合结构规则',async({page})=>{
  const sent:any[]=[];let retries=0;
  await page.route('**/variant-policy-fixture',route=>{sent.push(route.request().postDataJSON());return route.fulfill({json:{job_id:'new-policy'}});});
  await page.route('**/variant-policy-fixture/retry',route=>{retries++;return route.fulfill({json:{job_id:'old-policy'}});});
  await page.goto('/');
  await page.evaluate(async()=>{
    const React=await import(/* @vite-ignore */'/node_modules/.vite/deps/react.js'),DOM=await import(/* @vite-ignore */'/node_modules/.vite/deps/react-dom_client.js'),View=await import(/* @vite-ignore */'/src/QuestionGeneration.tsx');
    document.getElementById('root')!.style.display='none';const host=document.createElement('div');host.className='content';document.body.appendChild(host);
    const question={id:'fixed-source',confirmed:true,origin:'historical',content:{type:'fill',difficulty:'hard',stem:'原题',knowledge:[]}};
    const jobs=[{id:'old-failed',kind:'generate',generation_kind:'variant',resource_id:question.id,state:'failed',target_type:'choice',target_difficulty:'easy',variation_mode:'consolidation',error:'变式题与原题或已有练习完全重复'}];
    (DOM.default||DOM).createRoot(host).render((React.default||React).createElement(View.default,{question,jobs,variants:[],onGenerate:async(kind:string,options:any)=>fetch('/variant-policy-fixture',{method:'POST',body:JSON.stringify({kind,...options})}).then(r=>r.json()),onRetry:async()=>fetch('/variant-policy-fixture/retry',{method:'POST'}).then(r=>r.json()),onConfirm:async()=>{}}));
  });
  await expect(page.getByLabel('本题出题规则')).toHaveCount(0);
  await expect(page.locator('.variant-fixed-settings')).toHaveCount(0);
  await expect(page.locator('.question-generation select')).toHaveCount(0);
  await page.getByRole('button',{name:'重试生成变式题',exact:true}).click();
  await expect.poll(()=>sent.length).toBe(1);
  expect(sent[0]).toEqual({kind:'variant',type:'fill',difficulty:'medium',variation_mode:'integrated_structure'});
  expect(retries).toBe(0);
  await page.getByRole('button',{name:'生成同考点变式题',exact:true}).click();
  await expect.poll(()=>sent.length).toBe(2);
  expect(sent[1]).toEqual(sent[0]);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:'test-results/fixed-variant-policy.png',fullPage:true});
});
