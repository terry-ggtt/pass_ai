import {test,expect,type Page} from '@playwright/test';
import path from 'node:path';

const capture=path.resolve('../data/ui-refinement-20261110');

/** Verify first-use disclosure, explicit consent, and both upload entry points using intercepted requests. page is an isolated browser; no real files or model requests leave it. */
test('简洁引导、按需授权与拖放上传',async({page})=>{
  const {writes}=await workspace(page,{onboardingDone:false});
  const guide=page.locator('.home-help details');
  await expect(guide).not.toHaveAttribute('open','');
  await guide.locator('summary').click();
  await expect(guide.getByText('创建课程 → 上传资料 → 学习与练习 → 模拟检验。')).toBeVisible();
  await page.locator('.course-tile').filter({has:page.getByRole('heading',{name:'高等数学',exact:true})}).click();
  await page.getByRole('navigation',{name:'课程功能'}).getByRole('button',{name:'课程资料'}).click();
  const consent=page.locator('.upload-consent');
  await expect(consent).not.toHaveAttribute('open','');
  await consent.locator('summary').click();
  const authorization=page.getByRole('checkbox',{name:'允许外部 AI 处理我选择的课程资料片段'});
  await expect(authorization).not.toBeChecked();await authorization.check();
  await expect(authorization).toBeChecked();
  expect(writes.filter(w=>w.path==='/account/profile')).toHaveLength(1);
  await consent.locator('summary').click();
  let uploads=0;
  await page.route('**/api/v1/courses/math/documents',async route=>{
    if(route.request().method()!=='POST')return route.fallback();
    uploads++;await route.fulfill({json:{id:'upload'}});
  });
  const transfer=await page.evaluateHandle(()=>{const data=new DataTransfer();data.items.add(new File(['sample'],'notes.pdf',{type:'application/pdf'}));return data;});
  await page.locator('.upload-zone').dispatchEvent('drop',{dataTransfer:transfer});
  await expect(page.getByRole('region',{name:'文件上传进度'})).toContainText('已接收，等待后台处理');
  const picker=page.getByLabel('选择资料上传',{exact:true});
  for(let i=0;i<2;i++){
    await picker.setInputFiles({name:'notes.pdf',mimeType:'application/pdf',buffer:Buffer.from('sample')});
    await expect(picker).toBeEnabled();
    await expect(page.getByRole('region',{name:'文件上传进度'})).toContainText('已接收，等待后台处理');
  }
  expect(uploads).toBe(3);
  expect(writes.some(w=>w.path.includes('/generate'))).toBe(false);
  await transfer.dispose();
});

/** Supply bounded owned fixtures for page. empty controls prerequisites, withExam supplies a resumable paper; all writes are intercepted and returned for assertions. */
async function workspace(page:Page,{empty=false,withExam=false,onboardingDone=true}={}){
  const writes:{path:string,body:any}[]=[];
  const user={id:'ux-user',email:'student@example.test',display_name:'小林',is_admin:false,preferences:{onboarding_done:onboardingDone,ai_consent:false,image_ai_consent:false}};
  const courses=[{id:'math',name:'高等数学',semester:'2026年秋季',school:'示例大学',teacher:'张老师',version:1},{id:'linear',name:'线性代数',semester:'2026年秋季',teacher:'李老师',version:1}];
  const docs=empty?[]:[{id:'doc',filename:'高等数学期末复习重点.pdf',kind:'paper',year:2025,state:'ready',revision:1,confirmed:true,extracted:true,pages:[{page:1,text:'求导数'}],extraction:{questions:[],knowledge:[],warnings:[]},warnings:[]}];
  const content={type:'calculation',stem:'已知 $f(x)=x^2$，求其导数。',knowledge:['导数'],score:10,difficulty:'medium',options:{},children:[],reference_answer:'$f\'(x)=2x$',rubric:[]};
  const question={id:'q',document_id:'doc',origin:'historical',confirmed:true,content};
  const exam:any={id:'exam',title:'高数自编模拟卷',mode:'generated_template',state:'in_progress',responses:{},save_version:0,items:[{id:'item',question_id:'q',content}],grading:{},server_time:new Date().toISOString(),deadline:new Date(Date.now()+3600000).toISOString()};
  const report={id:'sprint',payload:{config:{days:7,total_score:100,target_score:60,foundation:'weak',types:[],top_k:20},rows:[],examples:[{question_id:'q'}],tasks:[],sample_count:1,distinct_years:1,complete_sample_count:1,scored_sample_count:1,algorithm_version:'sprint-v2'}};
  await page.route('**/api/v1/**',async route=>{
    const url=new URL(route.request().url()),p=url.pathname.replace('/api/v1',''),method=route.request().method();
    const body=method==='GET'?null:route.request().postDataJSON();
    if(method!=='GET')writes.push({path:p,body});
    let data:any=[];
    if(p==='/auth/me')data=user;
    else if(p==='/courses'&&method==='POST'){const added={...body,id:'new-course',version:1};courses.push(added);data=added;}
    else if(p==='/courses')data=courses;
    else if(p==='/account/summary')data={courses:2,documents:docs.length,exams:withExam?1:0};
    else if(p==='/account/profile'){Object.assign(user,{display_name:body.display_name||user.display_name,preferences:{...user.preferences,...body}});data=user;}
    else if(p==='/identity')data={binding:null,history:[]};
    else if(p==='/universities')data=[];
    else if(p.endsWith('/documents'))data=docs;
    else if(p.endsWith('/questions'))data=empty?[]:[question];
    else if(p.endsWith('/knowledge'))data=empty?[]:[{id:'point',name:'导数'}];
    else if(p.endsWith('/mistakes'))data=empty?[]:[{id:'mistake',question_id:'q',question,history:[{kind:'collection',enabled:true,at:'2026-11-07'}]}];
    else if(p.endsWith('/jobs'))data=[];
    else if(p.endsWith('/exams'))data=withExam?[exam]:[];
    else if(p.endsWith('/responses')){exam.responses=body.responses;exam.save_version++;data=exam;}
    else if(p.endsWith('/exam/start'))data=exam;
    else if(p.endsWith('/sprint'))data=empty?null:report;
    else if(p.endsWith('/study-units'))data={units:[],stale_mapping_count:0};
    else if(p.endsWith('/speed-courses'))data=[];
    else if(p.endsWith('/templates'))data=[];
    else if(p.endsWith('/ai-usage'))data={can_request:true,budget_enabled:false,course:{tokens:1200,calls:3},account:{tokens:1200},action:'可按需发起请求'};
    else if(p.endsWith('/sharing'))data={grants:[]};
    else if(p.includes('/course-options'))data={items:[],shared_courses:[]};
    await route.fulfill({json:data});
  });
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'小林，今天准备学什么？'})).toBeVisible();
  return {writes,user,exam};
}

/** Exercise all visible modules with the real shell, searching owned material and mistakes, preserving resume identity and verifying phone/tablet geometry without generating AI content. */
test('全模块导航、搜索与三种屏幕布局',async({page})=>{
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
  const {writes}=await workspace(page);
  await page.getByLabel('搜索我的课程').fill('李老师');await expect(page.locator('.course-tile-wrap')).toHaveCount(1);
  await page.getByLabel('搜索我的课程').fill('');
  await page.screenshot({path:path.join(capture,'home-desktop.png'),fullPage:true});
  await page.locator('.course-tile').filter({has:page.getByRole('heading',{name:'高等数学',exact:true})}).click();
  const nav=page.getByRole('navigation',{name:'课程功能'});
  for(const [key,label] of [['overview','备考概览'],['documents','课程资料'],['speed-courses','AI 速通课程'],['sprint','考试速通'],['mistakes','错题库'],['exams','考试模拟'],['settings','课程设置']]){
    await page.setViewportSize({width:1440,height:1000});
    await nav.getByRole('button',{name:label,exact:key!=='documents'}).click();
    await expect(page.locator('.content')).toHaveAttribute('data-module',key);
    if(key==='documents'){
      await page.getByLabel('查找我的资料').fill('找不到的文件');await expect(page.getByRole('heading',{name:'没有匹配的资料'})).toBeVisible();await page.getByRole('button',{name:'清除筛选'}).click();await expect(page.locator('.doc-row')).toHaveCount(1);
    }
    if(key==='mistakes'){
      await page.getByLabel('搜索错题').fill('不存在');await expect(page.locator('.question-card')).toHaveCount(0);await page.getByRole('button',{name:'清除筛选'}).click();await expect(page.locator('.question-card')).toHaveCount(1);
    }
    await page.screenshot({path:path.join(capture,key+'-desktop.png'),fullPage:true});
    for(const width of [749,390]){await page.setViewportSize({width,height:900});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),label+' width '+width).toBe(true);}
    await page.screenshot({path:path.join(capture,key+'-mobile.png'),fullPage:true});
  }
  await nav.getByRole('button',{name:'错题库',exact:true}).click();
  await page.getByRole('button',{name:'我的课程',exact:true}).click();
  await page.getByRole('button',{name:'继续学习',exact:true}).click();await expect(page.locator('.content')).toHaveAttribute('data-module','mistakes');
  await page.getByRole('button',{name:'个人中心',exact:true}).click();
  await expect(page.getByLabel('如何称呼你')).toHaveValue('小林');
  await page.screenshot({path:path.join(capture,'account-mobile.png'),fullPage:true});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.setViewportSize({width:1440,height:1000});await page.screenshot({path:path.join(capture,'account-desktop.png'),fullPage:true});
  await page.getByRole('button',{name:'高校与共享资料库',exact:true}).click();await expect(page.getByRole('heading',{name:'高校与课程资料库'})).toBeVisible();
  expect(writes).toEqual([]);expect(errors).toEqual([]);
});

/** Verify empty prerequisite actions lead to actual upload, creation hides optional details, and no AI permission or generation is implicit. */
test('空课程下一步引导与简化创建',async({page})=>{
  const {writes}=await workspace(page,{empty:true});
  await page.locator('.course-tile').filter({has:page.getByRole('heading',{name:'高等数学',exact:true})}).click();
  await page.getByRole('button',{name:'上传第一份资料'}).click();await expect(page.locator('.content')).toHaveAttribute('data-module','documents');
  await page.getByRole('button',{name:'AI 速通课程',exact:true}).click();await page.getByRole('button',{name:'前往课程资料',exact:true}).click();
  await page.getByRole('button',{name:'错题库',exact:true}).click();await page.getByRole('button',{name:'前往考试速通',exact:true}).click();await page.getByRole('button',{name:'前往课程资料',exact:true}).click();
  await page.getByRole('button',{name:'我的课程',exact:true}).click();await page.getByRole('button',{name:'添加课程',exact:true}).first().click();
  const dialog=page.getByRole('dialog',{name:'添加一门课程'});
  await expect(dialog.locator('details')).not.toHaveAttribute('open','');
  await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:path.join(capture,'create-mobile.png'),fullPage:false});
  await expect(dialog.getByLabel('课程名称',{exact:true})).toBeFocused();
  await page.keyboard.press('Escape');await expect(dialog).toHaveCount(0);
  await page.getByRole('button',{name:'添加课程',exact:true}).first().click();
  await dialog.getByLabel('课程名称',{exact:true}).fill('大学物理');await dialog.getByRole('button',{name:'保存课程',exact:true}).click();
  await expect(page.locator('.content')).toHaveAttribute('data-module','documents');
  expect(writes.filter(w=>w.path==='/courses')).toHaveLength(1);expect(writes[0].body.name).toBe('大学物理');expect(writes[0].body.semester).toBeTruthy();expect(writes.some(w=>w.path.includes('speed-courses'))).toBe(false);
});

/** Verify resumable exam priority, real controlled saving and answer retention without changing server timer/submit rules. */
test('模拟考试继续作答与保存反馈',async({page})=>{
  const {writes,exam}=await workspace(page,{withExam:true});
  await page.locator('.course-tile').filter({has:page.getByRole('heading',{name:'高等数学',exact:true})}).click();await page.getByRole('button',{name:'考试模拟',exact:true}).click();
  await page.getByRole('button',{name:'继续考试',exact:true}).click();
  const answer=page.getByLabel('第 1 题作答（多个小问请分别注明编号）');await answer.fill('导数为2x');
  await page.getByRole('button',{name:'保存作答',exact:true}).click();await expect(page.getByRole('status').filter({hasText:'上次保存'})).toBeVisible();
  await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:path.join(capture,'exam-runner-mobile.png'),fullPage:true});
  await page.getByRole('button',{name:'保存并返回模拟卷列表',exact:true}).click();await page.getByRole('button',{name:'继续考试',exact:true}).click();await expect(answer).toHaveValue('导数为2x');
  expect(exam.responses.item).toBe('导数为2x');expect(writes.filter(w=>w.path.includes('/responses')).length).toBe(2);expect(writes.some(w=>w.path.endsWith('/paper-simulations'))).toBe(false);
});
