import {test,expect} from '@playwright/test';
import {execFileSync} from 'node:child_process';

/** Verify real deployed community create/reply/edit/like/report/delete flows with isolated synthetic users. */
test('课程社区两人讨论与举报处理',async({browser})=>{
  const seed=JSON.parse(execFileSync('docker',['exec','passai-production-api-1','python','/app/scripts/seed_community_browser.py'],{encoding:'utf8'}));
  const contexts=[];
  try{
    const pages=[];
    for(const role of ['a','b','operator']){
      const context=await browser.newContext();contexts.push(context);
      expect((await context.request.post('http://127.0.0.1:8000/api/v1/auth/login',{data:seed[role]})).ok()).toBeTruthy();
      const page=await context.newPage();await page.goto('http://127.0.0.1:8000/');
      await page.getByRole('button',{name:'高校与共享资料库',exact:true}).click();
      pages.push(page);
    }
    const [a,b,admin]=pages;
    for(const page of [a,b]){
      await page.getByRole('button',{name:'查看课程资料',exact:true}).click();
      await page.getByRole('button',{name:'考试经验',exact:true}).click();
    }
    await b.getByRole('button',{name:'课程资料',exact:true}).click();
    await expect(b.getByRole('heading',{name:'社区自编测试卷.pdf'})).toBeVisible();
    await b.getByText('同学评价',{exact:false}).click();
    await b.getByRole('button',{name:'夯 · 0',exact:true}).click();
    await expect(b.getByRole('button',{name:'夯 · 1',exact:true})).toHaveAttribute('aria-pressed','true');
    await b.getByRole('button',{name:'普通 · 0',exact:true}).click();
    await expect(b.getByRole('button',{name:'普通 · 1',exact:true})).toHaveAttribute('aria-pressed','true');
    await b.getByLabel('资料排序').selectOption('rating');
    await b.getByLabel('加入哪个备考项目').selectOption(seed.target_id);
    await b.getByRole('button',{name:'资料详情与预览'}).click();
    await expect(b.getByRole('dialog',{name:'资料预览'})).toContainText('函数导数');
    await b.getByRole('button',{name:'关闭预览'}).click();
    await b.getByRole('button',{name:'加入我的备考资料'}).click();
    await expect(b.getByRole('status').filter({hasText:'已加入备考资料'})).toBeVisible();
    await b.getByRole('button',{name:'考试经验',exact:true}).click();
    await a.getByRole('button',{name:'发布帖子',exact:true}).click();
    await a.getByLabel('标题',{exact:true}).fill('先理解条件，再刷原题');
    await a.getByLabel('内容',{exact:true}).fill('整理矩阵题的前提条件，再练习历年原题。');
    await a.getByRole('button',{name:'发布',exact:true}).click();
    await a.getByRole('button',{name:'先理解条件，再刷原题',exact:true}).click();
    await b.getByLabel('帖子排序').selectOption('hot');
    await b.getByRole('button',{name:'先理解条件，再刷原题',exact:true}).click();
    await expect(b.getByRole('button',{name:'编辑帖子',exact:true})).toHaveCount(0);
    await b.getByLabel('发表评论').fill('请问先复习哪一章？');
    await b.getByRole('button',{name:'发送评论'}).click();
    await expect(b.getByText('请问先复习哪一章？',{exact:true})).toBeVisible();
    await b.getByRole('button',{name:/^点赞/}).click();
    await expect(b.getByRole('button',{name:/^取消点赞/})).toBeVisible();
    await a.getByRole('button',{name:'返回帖子列表'}).click();
    await a.getByRole('button',{name:'先理解条件，再刷原题',exact:true}).click();
    await a.getByRole('button',{name:'回复',exact:true}).click();
    await a.getByLabel('回复选中的评论').fill('先从矩阵基础开始。');
    await a.getByRole('button',{name:'发送评论'}).click();
    await expect(a.getByText('先从矩阵基础开始。',{exact:true})).toBeVisible();
    await a.setViewportSize({width:390,height:844});
    expect(await a.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await a.screenshot({path:'test-results/community-mobile.png',fullPage:true});
    b.once('dialog',dialog=>dialog.accept('测试举报处理入口'));
    await b.getByRole('button',{name:'举报',exact:true}).first().click();
    await expect(b.getByRole('status').filter({hasText:'举报已提交'})).toBeVisible();
    await admin.getByRole('button',{name:'审核工作台',exact:true}).click();
    await expect(admin.getByText('举报原因：测试举报处理入口')).toBeVisible();
    admin.once('dialog',dialog=>dialog.accept('测试内容正常'));
    await admin.getByRole('button',{name:'不违规，关闭举报'}).click();
    await expect(admin.getByText('举报原因：测试举报处理入口')).toHaveCount(0);
    a.once('dialog',dialog=>dialog.accept());await a.getByRole('button',{name:'删除帖子',exact:true}).click();
    await expect(a.getByRole('button',{name:'先理解条件，再刷原题',exact:true})).toHaveCount(0);
  }finally{
    for(const context of contexts)await context.close();
    execFileSync('docker',['exec','passai-production-api-1','python','/app/scripts/seed_campus_browser.py','--cleanup',[seed.a.user_id,seed.b.user_id,seed.operator.user_id].join(',')]);
  }
});
