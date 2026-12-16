import {test,expect,type Page} from '@playwright/test';
import path from 'node:path';

const capture=path.resolve('../data/generation-failure-release-20261107');

/** Mount the real generation card for error on page. Captures explicit recovery commands in writes; no actual model or stored record is touched. */
async function mountFailure(page:Page,error:string){
  const writes:any[]=[];
  await page.route('**/failure-action',async route=>{writes.push(route.request().postDataJSON());await new Promise(resolve=>setTimeout(resolve,150));await route.fulfill({json:{job_id:'retry'}});});
  await page.goto('/');
  await page.evaluate(async error=>{
    const rp='/node_modules/.vite/deps/react.js',dp='/node_modules/.vite/deps/react-dom_client.js',vp='/src/QuestionGeneration.tsx';
    const React=await import(/* @vite-ignore */rp),DOM=await import(/* @vite-ignore */dp),View=await import(/* @vite-ignore */vp);
    document.getElementById('root')!.style.display='none';const host=document.createElement('div');host.style.cssText='max-width:1000px;padding:24px;margin:40px auto';document.body.appendChild(host);
    const usage=document.createElement('details');usage.className='ai-usage';usage.innerHTML='<summary>AI 用量</summary><p>额度恢复说明</p>';document.body.appendChild(usage);
    const R=React.default||React;
    /** Test wrapper retains the queued response after an explicit retry; returns real generation component with controlled commands. */
    function Fixture(){
      const [state,setState]=R.useState('failed');
      const question={id:'original',confirmed:true,origin:'historical',content:{type:'fill',stem:'求矩阵的特征值',knowledge:[]}};
      const job={id:'failed',kind:'generate',generation_kind:'variant',resource_id:'original',target_type:'fill',target_difficulty:'medium',variation_mode:'integrated_structure',state,error,result:{variant_draft:{question:{stem:'未通过的草稿内容',reference_answer:'此答案待核对'}}}};
      /** Record action and payload then simulate a durable queued retry; returns the controlled response. */
      async function retry(action:string,payload:unknown){const result=await fetch('/failure-action',{method:'POST',body:JSON.stringify({action,payload})}).then(r=>r.json());setState('queued');return result;}
      return R.createElement(View.default,{question,jobs:[job],variants:[],onGenerate:(kind:string,options:unknown)=>retry('generate',{kind,options}),onRetry:(j:unknown)=>retry('retry',j),onConfirm:async()=>{},onSourceIssue:()=>void fetch('/failure-action',{method:'POST',body:JSON.stringify({action:'source'})})});
    }
    (DOM.default||DOM).createRoot(host).render(R.createElement(Fixture));
  },error);
  return writes;
}

/** Verify concise duplicate guidance, collapsed detail/draft, compact geometry and single explicit retry using the unchanged fixed targets. */
test('重复失败提示紧凑，规则不展示，重试不重复提交',async({page})=>{
  const error='变式题与原题或已有练习完全重复，请改变设问或解题路径';
  const writes=await mountFailure(page,error);
  await expect(page.locator('.variant-fixed-settings')).toHaveCount(0);
  const failure=page.getByRole('status',{name:'变式题生成提示'});
  await expect(failure).toContainText('这次生成的题目重复了');
  await expect(page.getByText(error,{exact:true})).not.toBeVisible();
  await expect(page.getByText('未通过的草稿内容',{exact:true})).not.toBeVisible();
  expect((await failure.boundingBox())!.height).toBeLessThan(180);
  await failure.screenshot({path:path.join(capture,'desktop-card.png')});
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await failure.screenshot({path:path.join(capture,'mobile-card.png')});
  await page.getByText('查看详细原因',{exact:true}).click();await expect(page.getByText(error,{exact:true})).toBeVisible();
  await page.getByText('预览未通过草稿（不可加入题库）',{exact:true}).click();await expect(page.getByText('未通过的草稿内容',{exact:true})).toBeVisible();
  expect(writes).toHaveLength(0);
  await page.getByRole('button',{name:'重试生成变式题',exact:true}).click();
  await expect(page.getByRole('progressbar',{name:'变式题生成进度'})).toBeVisible();expect(writes).toHaveLength(1);expect(writes[0].action).toBe('retry');
  await expect(page.getByRole('button',{name:'变式题处理中…'})).toBeDisabled();
});

/** Verify recovery actions reflect service, quality, source and usage failures instead of offering inappropriate retries. */
test('不同失败类型提供对应的恢复操作',async({page})=>{
  for(const [error,title,action] of [
    ['HTTP 503；请检查配置、额度或重试','生成服务暂时不可用','重试生成变式题'],
    ['生成质量检查未通过：答案不够明确','这次结果未通过检查','重试生成变式题'],
    ['资料依据不能定位','需要先核对课程资料','检查课程资料'],
    ['今日额度已用完','AI 请求暂时无法继续','查看额度与恢复办法'],
  ]){
    const writes=await mountFailure(page,error);
    await expect(page.getByRole('status',{name:'变式题生成提示'})).toContainText(title);
    await expect(page.getByRole('button',{name:action,exact:true})).toBeVisible();
    if(action!=='重试生成变式题')await expect(page.getByRole('button',{name:'重试生成变式题',exact:true})).toHaveCount(0);
    expect(writes).toHaveLength(0);
    if(action==='查看额度与恢复办法'){await page.getByRole('button',{name:action,exact:true}).click();await expect(page.locator('.ai-usage')).toHaveAttribute('open','');expect(writes).toHaveLength(0);}
    if(action==='检查课程资料'){await page.getByRole('button',{name:action,exact:true}).click();await expect.poll(()=>writes.length).toBe(1);expect(writes[0].action).toBe('source');}
  }
});

/** Verify the deployed application embeds the new failure design without generation or changes to owned data; checks desktop and mobile. */
test('完整页面显示新版失败提示',async({page})=>{
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(()=>sessionStorage.setItem('passai:position:failure-user',JSON.stringify({courseId:'fixture',tab:'sprint',screen:'course'})));
  await page.addInitScript(()=>sessionStorage.setItem('passai:position:sprint:/courses/fixture',JSON.stringify({view:'practice'})));
  let writes=0;
  await page.route('**/api/v1/**',async route=>{
    if(route.request().method()!=='GET'){writes++;return route.fulfill({status:500,json:{detail:'不应自动发起生成'}});}
    const p=new URL(route.request().url()).pathname;
    let data:any=[];
    if(p.endsWith('/auth/me'))data={id:'failure-user',email:'fixture@example.test',preferences:{onboarding_done:true}};
    else if(p==='/api/v1/courses')data=[{id:'fixture',name:'线性代数',semester:'2026秋'}];
    else if(p.endsWith('/questions'))data=[{id:'source',confirmed:true,origin:'historical',content:{type:'fill',stem:'设矩阵 $A$ 与 $B$ 相似，求 $a+b$。',score:5,knowledge:['相似矩阵'],options:{}}}];
    else if(p.endsWith('/jobs'))data=[{id:'failed',resource_id:'source',kind:'generate',generation_kind:'variant',state:'failed',target_type:'fill',target_difficulty:'medium',variation_mode:'integrated_structure',error:'变式题与原题或已有练习完全重复，请改变设问或解题路径',result:{}}];
    else if(p.endsWith('/sprint'))data={id:'report',payload:{config:{days:7,target_score:60,total_score:100,foundation:'weak',types:[],top_k:20},rows:[],examples:[{question_id:'source'}],tasks:[],sample_count:0}};
    else if(p.endsWith('/ai-usage'))data={can_request:true,budget_enabled:false,course:{tokens:0,calls:0},account:{tokens:0}};
    await route.fulfill({json:data});
  });
  await page.goto('/');await expect(page.getByText('这次生成的题目重复了',{exact:true})).toBeVisible();
  await expect(page.getByLabel('本题出题规则')).toHaveCount(0);
  await page.locator('.sprint-practice-card').screenshot({path:path.join(capture,'desktop.png')});
  await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.locator('.sprint-practice-card').screenshot({path:path.join(capture,'mobile.png')});
  expect(writes).toBe(0);expect(errors).toEqual([]);
});
