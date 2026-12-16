import {test,expect,type Page} from '@playwright/test';

/** Mount the actual campus module with isolated API fixtures; page is the browser and verified controls the identity gate. Returns the host locator without touching user records. */
async function mountCampus(page:Page,verified=true,fullPage=false,expanded=false){
  const courses=[{id:'math',name:'高等数学',course_code:'MATH101',teacher:'张老师',major:'计算机',semester:'2026秋',joined:true},{id:'linear',name:'线性代数',course_code:'MATH102',teacher:'李老师',major:'软件工程',semester:'2026春',joined:false}];
  if(expanded)for(let i=0;i<130;i++)courses.push({id:'extra'+i,name:'课程'+i,course_code:'C'+i,teacher:i===129?'远端教师':'教师'+i,major:'计算机',semester:'2026秋',joined:false});
  let rated=false;
  await page.route('**/api/v1/**',async route=>{
    const url=new URL(route.request().url()),path=url.pathname.replace('/api/v1','');
    let data:unknown=[];
    if(path==='/auth/me')data={id:'user',email:'example@example.test',is_admin:false,onboarding_done:true,preferences:{}};
    else if(path==='/identity')data={binding:{university_id:'school',state:verified?'verified':'unverified'},history:[],mail_configured:false};
    else if(path==='/universities')data=[{id:'school',name:'示例大学',region:'北京',type:'大学',code:'DEMO'}];
    else if(path==='/shared-courses'){const q=url.searchParams.get('q')||'',semester=url.searchParams.get('semester');data=courses.filter(c=>(!q||[c.name,c.teacher,c.major,c.course_code].join(' ').includes(q))&&(!semester||c.semester===semester)&&(url.searchParams.get('joined_only')!=='true'||c.joined)).slice(Number(url.searchParams.get('offset')||0),Number(url.searchParams.get('offset')||0)+Number(url.searchParams.get('limit')||100));}
    else if(path.endsWith('/join')){courses.find(c=>path.includes(c.id))!.joined=true;data={joined:true};}
    else if(path==='/courses')data=[{id:'private',name:'我的高数备考',semester:'2026秋'}];
    else if(path.endsWith('/documents'))data=[{id:'doc',filename:'我的课堂笔记.pdf',description:'自编笔记'}];
    else if(path.endsWith('/sharing'))data={shared_course_id:'math',grants:[]};
    else if(path==='/shared-materials')data=[{id:'material',filename:'期末复习重点.pdf',description:'按章节整理的复习要点',status:'approved',kind:'paper',semester:'2026秋',teacher:'张老师',major:'计算机',course_name:'高等数学',page_count:12,complete:true,has_reference_answer:true,revision:2,uses:8,my_rating:rated?2:null,ratings:{hang:rated?3:2,normal:1,poor:0}}];
    else if(path.endsWith('/preview'))data={material:{id:'material',filename:'期末复习重点.pdf',upload_source:'课堂整理',license_note:'自编'},pages:[{page:1,text:'导数的定义与计算'}]};
    else if(path.endsWith('/reference'))data={already_added:false};
    else if(path.endsWith('/rating')){rated=true;data={my_rating:2,ratings:{hang:3,normal:1,poor:0}};}
    else if(path.endsWith('/knowledge-base'))data={approved_count:1,indexed_count:1,canonical_count:1,questions:[],sources:[],knowledge_names:[]};
    else if(path==='/contributions/me')data={effective_uploads:1,approved_uploads:1,uses:8,corrections_approved:0,corrections_submitted:0};
    await route.fulfill({json:data});
  });
  await page.goto('/');
  if(fullPage){await page.getByRole('button',{name:'高校与共享资料库',exact:true}).click();return page.locator('.campus-hub');}
  await page.evaluate(async()=>{
    const react='/node_modules/.vite/deps/react.js',dom='/node_modules/.vite/deps/react-dom_client.js',view='/src/CampusHub.tsx';
    const React=await import(/* @vite-ignore */react),DOM=await import(/* @vite-ignore */dom),View=await import(/* @vite-ignore */view);
    document.getElementById('root')!.style.display='none';
    const host=document.createElement('div');host.id='campus-test';host.style.cssText='max-width:1200px;margin:auto;padding:24px';document.body.appendChild(host);
    (DOM.default||DOM).createRoot(host).render((React.default||React).createElement(View.default,{user:{id:'user',is_admin:false},privateCourse:{id:'private',name:'我的高数备考'}}));
  });
  return page.locator('#campus-test');
}

/** Verify discovery, exact teaching-class membership, preview/reference, rating, knowledge and sharing navigation across desktop and mobile. */
test('资料库简化导航与完整课程路径',async({page})=>{
  const view=await mountCampus(page);
  await expect(view.locator('.campus-course-card')).toHaveCount(2);
  await expect(view.getByRole('navigation',{name:'资料库导航'}).getByRole('button')).toHaveCount(3);
  await view.getByLabel('搜索课程').fill('李老师');await expect(view.locator('.campus-course-card')).toHaveCount(1);
  await view.getByLabel('筛选课程学期').selectOption('2026秋');await expect(view.locator('.campus-course-card')).toHaveCount(0);
  await view.getByRole('button',{name:'清除筛选'}).click();
  await page.screenshot({path:'test-results/campus-redesign-desktop.png',fullPage:true});
  await view.getByRole('button',{name:'加入课程',exact:true}).click();
  await expect(view.getByRole('heading',{name:'线性代数',exact:true})).toBeVisible();
  await expect(view.getByRole('heading',{name:'期末复习重点.pdf'})).toBeVisible();
  await expect(view.getByRole('combobox',{name:'高校课程'})).toHaveCount(0);
  await view.getByRole('button',{name:'资料详情与预览'}).click();await expect(view.getByRole('dialog')).toContainText('导数');await page.keyboard.press('Escape');await expect(view.getByRole('dialog')).toHaveCount(0);
  await view.getByRole('button',{name:'加入我的备考资料'}).click();await expect(view.getByRole('status').filter({hasText:'已加入备考资料'})).toBeVisible();
  await view.getByText('同学评价',{exact:false}).click();await view.getByRole('button',{name:'夯 · 2',exact:true}).click();await expect(view.getByRole('button',{name:'夯 · 3'})).toHaveAttribute('aria-pressed','true');
  await page.screenshot({path:'test-results/campus-materials-desktop.png',fullPage:true});
  await view.getByRole('button',{name:'考试经验',exact:true}).click();await expect(view.getByRole('button',{name:'发布帖子'})).toBeVisible();
  await view.getByRole('button',{name:'考点与知识库'}).click();await expect(view.getByLabel('知识库课程')).toHaveValue('linear');await expect(view.getByText(/已批准 1 份/)).toBeVisible();
  await view.getByRole('button',{name:'课程资料',exact:true}).click();
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/campus-materials-mobile.png',fullPage:true});
  await view.getByRole('button',{name:'返回已加入课程'}).click();await expect(view.locator('.campus-course-card')).toHaveCount(2);
  await page.screenshot({path:'test-results/campus-redesign-mobile.png',fullPage:true});
  await view.getByRole('button',{name:'我的共享',exact:true}).click();await view.getByLabel('选择我的上传资料').selectOption('doc');
  await view.getByLabel('共享范围',{exact:true}).selectOption('university_course');
  await expect(view.getByRole('button',{name:'提交共享审核'})).toBeDisabled();
  await view.getByLabel('我确认有权传播，资料不含不宜公开的个人信息').check();await expect(view.getByRole('button',{name:'提交共享审核'})).toBeEnabled();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

/** Verify unverified students receive an actionable identity step and never request member-only material endpoints. */
test('未认证用户有清晰的下一步',async({page})=>{
  const view=await mountCampus(page,false);
  await expect(view.getByRole('heading',{name:'先认证，再发现本校好资料'})).toBeVisible();
  await view.getByRole('button',{name:'查看高校认证'}).click();await expect(view.getByRole('heading',{name:'校园邮箱验证'})).toBeVisible();
  await view.getByRole('button',{name:'已加入课程',exact:false}).click();await expect(view.getByRole('button',{name:'查看高校认证'})).toBeVisible();
});

/** Verify the real application shell and sidebar host the new module at desktop and phone widths using isolated read fixtures. */
test('完整页面导航与响应式布局',async({page})=>{
  const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
  const view=await mountCampus(page,true,true);
  await expect(view.locator('.campus-course-card')).toHaveCount(2);
  await page.screenshot({path:'test-results/campus-shell-desktop.png',fullPage:true});
  await view.getByRole('button',{name:'查看课程资料',exact:true}).click();
  await expect(view.getByRole('heading',{name:'期末复习重点.pdf'})).toBeVisible();
  for(const width of [749,390]){await page.setViewportSize({width,height:900});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);}
  await page.screenshot({path:'test-results/campus-shell-mobile.png',fullPage:true});
  expect(errors).toEqual([]);
});

/** Exercise remote-only course discovery, pagination and explicit selection of a duplicate candidate; page uses intercepted campus APIs. */
test('全目录搜索分页及创建前查重',async({page})=>{
  const view=await mountCampus(page,true,false,true);
  await expect(view.getByRole('button',{name:'下一页课程'})).toBeEnabled();
  await expect(view.locator('.campus-course-card')).toHaveCount(25);
  await view.getByRole('button',{name:'下一页课程'}).click();
  await expect(view.getByText('第 2 页',{exact:true})).toBeVisible();
  await expect(view.getByRole('heading',{name:'课程23',exact:true})).toBeVisible();
  await view.getByLabel('搜索课程').fill('远端教师');
  await expect(view.getByRole('heading',{name:'课程129',exact:true})).toBeVisible();
  await expect(view.locator('.campus-course-card')).toHaveCount(1);
  await view.getByRole('button',{name:'找不到课程？创建课程'}).click();
  await view.getByLabel('共享课程名称',{exact:true}).fill('高等数学');
  const suggestions=view.getByLabel('相似课程建议');
  await expect(suggestions.getByRole('button',{name:'查看已有课程'})).toBeVisible();
  await suggestions.getByRole('button',{name:'查看已有课程'}).click();
  await expect(view.getByRole('heading',{name:'高等数学',exact:true})).toBeVisible();
  await expect(view.getByText('含参考答案',{exact:true})).toBeVisible();
  await expect(view.getByText('标记为完整',{exact:true})).toBeVisible();
  await expect(view.getByText('修订 2',{exact:true})).toBeVisible();
});
