import {test,expect} from '@playwright/test';

/** Mount the real course view with bounded mocked jobs; verify right-click tutoring, source menu and mobile layout. */
test('速通课程展示概念方法并从右键打开问PassAI',async({page})=>{
  const topic={title:'Cache地址拆分',why_priority:'资料明确要求',task:'学会拆地址',requirement:'理解',missing:[]};
  const content=Object.fromEntries(['concept','essentials','recognition','method','worked_example','pitfalls','self_check','practice','hints','solution'].map(k=>[k,k==='concept'?'Cache是CPU身边的临时存放区':'先确认编址单位，再分配地址位数。']));
  content.essentials='元素 a_ij 的余子式 M_ij；代数余子式 A_ij=(-1)^{i+j}M_ij。\n\n$$\\frac{1}{2}+\\frac{1}{3}=\\frac{5}{6}$$\n\n`M_ij` 保留代码。普通编号 2026 不变。\n\n$$'+Array(15).fill('a_{ij}M_{ij}').join('+')+'$$';
  content.essentials+='\n\n关键技巧：若要求 c_1M_1j+c_2M_2j+...，先把M换成A。';
  content.method='步骤：1) 把组合中的M全部换成A：M_ij=(-1)^{i+j}A_ij，整理系数。2) 选定同一列并构造新行列式。3) 计算并按列展开核对。';
  content.worked_example='【AI自拟例题，非资料原题】设D=[[2,1,0],[1,3,2],[0,1,1]]，求 M_12-2M_22+A_32。解：先统一为A。构造：D\'= [[2,-1,0],[1,2,2],[0,1,1]]。验算：按列展开。';
  content.solution='M_13=(-1)^{1+3}A_13=A_13；M_23=(-1)^{2+3}A_23=-A_23。构造D\'：把第3列换成(2,-1,-1)^T。验算直接算：A_13=(-1)^4*det[[3,1],[0,2]]=6；A_23=-2。结论：答案为19。';
  let sent=false,lessonRequests=0;
  await page.route('**/api/v1/courses/mock/speed-courses',async route=>{
    if(route.request().method()==='POST'){const body=route.request().postDataJSON();if(body.action==='lesson'){lessonRequests++;expect(body.topic_index).toBe(1);return route.fulfill({status:202,json:{job_id:'next'}});}expect(body.action).toBe('chat');expect(body.selection).toContain('Cache');sent=true;return route.fulfill({status:202,json:{job_id:'chat'}});}
    return route.fulfill({json:[...(sent?[{id:'chat',kind:'speed_chat',parent_id:'lesson',state:'succeeded',message:'再简单一点',result:{content:{answer:'可以把它想象成桌边的草稿区。'}}}]:[]),{id:'lesson',kind:'speed_lesson',parent_id:'outline',topic_index:0,state:'succeeded',result:{content:{...content,citations:[]},sources:[],notice:'AI辅助课程'}},{id:'outline',kind:'speed_outline',state:'succeeded',result:{content:{topics:[topic,{...topic,title:"第二节"}],notice:'资料重点'}}}]});
  });
  await page.goto('/');
  await page.evaluate(async()=>{
    const reactPath='/node_modules/.vite/deps/react.js',domPath='/node_modules/.vite/deps/react-dom_client.js',componentPath='/src/SpeedCourses.tsx';
    const React=await import(/* @vite-ignore */reactPath),DOM=await import(/* @vite-ignore */domPath),View=await import(/* @vite-ignore */componentPath);
    document.getElementById('root')!.style.display='none';const host=document.createElement('div');document.body.appendChild(host);
    (DOM.default||DOM).createRoot(host).render((React.default||React).createElement(View.default,{base:'/courses/mock',docs:[]}));
  });
  await expect(page.getByRole('heading',{name:'AI 速通课程',exact:true})).toBeVisible();
  await expect(page.locator('[data-lesson-block="essentials"] .katex').first()).toBeVisible();
  await expect(page.locator('.katex-error')).toHaveCount(0);
  await expect(page.locator('[data-lesson-block="essentials"] code')).toHaveText('M_ij');
  expect(await page.locator('[data-lesson-block="essentials"] annotation').allTextContents()).toContain('M_{ij}');
  expect(await page.locator('[data-lesson-block="essentials"] annotation').allTextContents()).toContain('c_{1}M_{1j}+c_{2}M_{2j}+...');
  await expect(page.locator('[data-lesson-block="method"] ol>li')).toHaveCount(3);
  await expect(page.locator('[data-lesson-block="worked_example"] .katex-display')).toHaveCount(2);
  await page.getByText('查看完整解答',{exact:true}).click();
  await expect(page.locator('.katex-error')).toHaveCount(0);
  await expect(page.locator('details').filter({has:page.getByText('查看完整解答',{exact:true})}).locator('.katex-display')).toHaveCount(1);
  await expect(page.locator('[data-lesson-block] button')).toHaveCount(0);
  await page.getByRole('button',{name:'打开问 PassAI',exact:true}).click();
  await page.getByRole('textbox',{name:'你的问题'}).fill('保留输入草稿');
  await page.getByRole('button',{name:'关闭侧栏'}).click();
  await page.getByRole('button',{name:'打开问 PassAI',exact:true}).click();
  await expect(page.getByRole('textbox',{name:'你的问题'})).toHaveValue('保留输入草稿');
  await page.getByRole('textbox',{name:'你的问题'}).press('Escape');
  await page.screenshot({path:'test-results/course-reading-desktop.png',fullPage:true});
  await page.locator('[data-lesson-block="concept"]').click({button:'right'});
  await page.getByRole('menuitem',{name:'问 PassAI'}).click();
  const chat=page.getByRole('complementary',{name:'问 PassAI'});
  await expect(chat).toBeVisible();await chat.getByRole('button',{name:'再简单一点',exact:true}).click();
  const question=chat.getByRole('textbox',{name:'你的问题'});
  await question.press('Shift+Enter');await expect(question).toHaveValue('再简单一点\n');
  await question.fill('再简单一点');
  await question.dispatchEvent('keydown',{key:'Enter',code:'Enter',isComposing:true});
  expect(sent).toBe(false);
  await question.press('Enter');
  await expect(chat.getByText('可以把它想象成桌边的草稿区。')).toBeVisible();
  await page.screenshot({path:'test-results/course-chat-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
  await chat.getByRole('button',{name:'关闭侧栏'}).click();await expect(chat).not.toBeVisible();
  await page.getByRole('button',{name:/课程目录/}).click();
  await expect(page.getByRole('navigation',{name:'速通课时目录'})).toBeVisible();
  await page.getByRole('button',{name:/课程目录/}).click();
  await page.screenshot({path:'test-results/course-reading-mobile.png',fullPage:true});
  await page.getByRole('button',{name:'打开问 PassAI',exact:true}).click();
  await expect(chat.getByText('可以把它想象成桌边的草稿区。')).toBeVisible();
  await page.screenshot({path:'test-results/course-chat-mobile.png',fullPage:true});
  await chat.getByRole('button',{name:'关闭侧栏'}).click();
  expect(lessonRequests).toBe(0);
  await page.getByRole('button',{name:'继续学习下一节'}).click();
  await expect.poll(()=>lessonRequests).toBe(1);
});

/** Verify the shipped app shell with isolated API fixtures; no account, stored course or model is mutated. */
test('完整页面课程排版与可收缩聊天在桌面和平板手机可用',async({page})=>{
  const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
  await page.addInitScript(()=>sessionStorage.setItem('passai:position:reader-fixture',JSON.stringify({courseId:'reader-fixture',tab:'speed-courses',screen:'course'})));
  const title='行列式的计算与代数余子式';
  const prose='把行列式想成按规则算出的一个数。求某个元素的余子式，就是把它所在行、列划掉后剩下的小行列式；代数余子式再乘上正负号。';
  const content=Object.fromEntries(['concept','essentials','recognition','method','worked_example','pitfalls','self_check','practice','hints','solution'].map(key=>[key,key==='essentials'?'元素 a_ij 的余子式 M_ij；代数余子式 A_ij=(-1)^{i+j}M_ij。\n\n$$D=\\sum_{i=1}^{n}a_{ij}A_{ij}$$':prose]));
  let posts=0;
  await page.route('**/api/v1/**',async route=>{
    if(route.request().method()!=='GET'){posts++;return route.fulfill({status:500,json:{detail:'不应自动调用模型'}});}
    const path=new URL(route.request().url()).pathname;
    let json:unknown=[];
    if(path.endsWith('/auth/me'))json={id:'reader-fixture',email:'reader@example.com',preferences:{}};
    else if(path==='/api/v1/courses')json=[{id:'reader-fixture',name:'线性代数',semester:'2026秋'}];
    else if(path.endsWith('/ai-usage'))json={can_request:true,budget_enabled:false,course:{tokens:0,calls:0},account:{tokens:0}};
    else if(path.endsWith('/speed-courses'))json=[{id:'lesson',kind:'speed_lesson',parent_id:'outline',topic_index:0,state:'succeeded',result:{content:{...content,citations:[]},sources:[],notice:'AI 辅助课程，请结合资料核对。'}},{id:'outline',kind:'speed_outline',state:'succeeded',result:{content:{notice:'仅依据已确认资料整理。',topics:Array.from({length:13},(_,i)=>({title:i?`第 ${i+1} 节 · 线性代数学习任务`:title,task:'理解行列式与代数余子式的关系',requirement:'掌握行列式性质与展开法',why_priority:'资料中多次出现相关计算任务',missing:[]}))}}}];
    await route.fulfill({json});
  });
  await page.goto('/');
  await expect(page.getByRole('heading',{name:title,exact:true})).toBeVisible();
  await expect(page.locator('[data-lesson-block="essentials"] .katex')).toHaveCount(4);
  await expect(page.locator('.katex-error')).toHaveCount(0);
  await page.getByRole('button',{name:'打开问 PassAI',exact:true}).click();
  const chat=page.getByRole('complementary',{name:'问 PassAI'});
  await expect(chat.getByRole('textbox',{name:'你的问题'})).toBeFocused();
  const article=await page.locator('.speed-course-layout article').boundingBox(),panel=await chat.boundingBox();
  expect(article!.x+article!.width).toBeLessThanOrEqual(panel!.x+1);
  await page.screenshot({path:'test-results/course-full-desktop.png'});
  await chat.getByRole('button',{name:'关闭侧栏'}).click();
  for(const width of [749,390]){
    await page.setViewportSize({width,height:871});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    await page.getByRole('button',{name:/课程目录/}).click();
    await expect(page.getByRole('navigation',{name:'速通课时目录'})).toBeVisible();
    await page.getByRole('button',{name:/课程目录/}).click();
    await page.getByRole('button',{name:'打开问 PassAI',exact:true}).click();
    await expect(chat.getByRole('button',{name:'关闭侧栏'})).toBeInViewport();
    await expect(chat.getByRole('button',{name:'发送给 PassAI'})).toBeInViewport();
    await page.screenshot({path:`test-results/course-full-${width}.png`});
    await chat.getByRole('button',{name:'关闭侧栏'}).click();
  }
  expect(posts).toBe(0);expect(errors).toEqual([]);
});

/** Render the selected real stored lesson read-only; this optional fixture never regenerates course content. */
test('现有行列式课程的真实文本排版回归',async({page})=>{
  test.skip(!process.env.PASSAI_COURSE_LAYOUT_FIXTURE,'需要本地只读课程快照');
  const {readFileSync}=await import('node:fs');
  const content=JSON.parse(readFileSync(process.env.PASSAI_COURSE_LAYOUT_FIXTURE!,'utf8').replace(/^\uFEFF/,''));
  if(process.env.PASSAI_MATRIX_LAYOUT_FIXTURE)content.matrix_concept=JSON.parse(readFileSync(process.env.PASSAI_MATRIX_LAYOUT_FIXTURE,'utf8').replace(/^\uFEFF/,'')).concept;
  await page.goto('/');
  await page.evaluate(async content=>{
    const React=await import(/* @vite-ignore */'/node_modules/.vite/deps/react.js');
    const DOM=await import(/* @vite-ignore */'/node_modules/.vite/deps/react-dom_client.js');
    const View=await import(/* @vite-ignore */'/src/CourseText.tsx');
    document.getElementById('root')!.style.display='none';
    const host=document.createElement('article');host.className='speed-courses';host.style.cssText='max-width:850px;margin:30px auto;padding:24px;background:white';document.body.appendChild(host);
    (DOM.default||DOM).createRoot(host).render((React.default||React).createElement('div',{},...['concept','essentials','recognition',...(content.matrix_concept?['matrix_concept']:[]),'method','worked_example','solution'].map(key=>(React.default||React).createElement('section',{'data-real-block':key,key},(React.default||React).createElement('h2',{},key),(React.default||React).createElement(View.default,{layout:key==='worked_example'?'example':key==='solution'?'solution':key==='method'?'steps':key==='matrix_concept'?'concept':key},content[key])))));
  },content);
  await expect(page.locator('[data-real-block="method"] ol>li')).toHaveCount(3);
  expect(await page.locator('[data-real-block="concept"] p').count()).toBeGreaterThanOrEqual(3);
  expect(await page.locator('[data-real-block="essentials"] .katex-display').count()).toBeGreaterThanOrEqual(2);
  expect(await page.locator('[data-real-block="recognition"] p').count()).toBeGreaterThanOrEqual(3);
  if(content.matrix_concept){
    expect(await page.locator('[data-real-block="matrix_concept"] .katex-display').count()).toBeGreaterThanOrEqual(2);
    await page.locator('[data-real-block="matrix_concept"]').screenshot({path:'test-results/matrix-concept-reading.png'});
  }
  await page.locator('[data-real-block="essentials"]').screenshot({path:'test-results/essentials-reading.png'});
  await expect(page.locator('.katex-error')).toHaveCount(0);
  expect(await page.locator('[data-real-block="essentials"] annotation').allTextContents()).toContain('c_{1}M_{1j}+c_{2}M_{2j}+...');
  expect(await page.locator('[data-real-block="solution"] .katex-display').count()).toBeGreaterThanOrEqual(4);
  expect(await page.locator('[data-real-block="worked_example"] p').count()).toBeGreaterThan(10);
  await page.screenshot({path:'test-results/course-actual-formatted.png',fullPage:true});
});
