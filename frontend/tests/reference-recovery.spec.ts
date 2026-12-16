import {test,expect} from '@playwright/test';

/** Mount the actual recovery component with metadata-only fixtures. page is isolated; verify failed requests keep the retry action and successful retries navigate once. */
test('失效引用恢复保留错误并允许重试',async({page})=>{
  let requests=0;
  await page.route('**/api/v1/**',async route=>{
    if(route.request().url().endsWith('/material-references'))return route.fulfill({json:[{id:'ref',available:false}]});
    if(route.request().url().endsWith('/recover-owned-originals')){
      requests++;
      return requests===1?route.fulfill({status:503,json:{detail:'暂时无法恢复'}}):route.fulfill({json:{course_id:'clean-course'}});
    }
    await route.fulfill({status:401,json:{detail:'请先登录'}});
  });
  await page.goto('/');
  await page.evaluate(async()=>{
    const react='/node_modules/.vite/deps/react.js',dom='/node_modules/.vite/deps/react-dom_client.js',view='/src/ReferenceRecovery.tsx';
    const React=await import(/* @vite-ignore */react),DOM=await import(/* @vite-ignore */dom),View=await import(/* @vite-ignore */view);
    document.getElementById('root')!.style.display='none';
    const host=document.createElement('div');host.id='recovery-test';document.body.appendChild(host);
    (DOM.default||DOM).createRoot(host).render((React.default||React).createElement(View.default,{base:'/courses/locked',onRecovered:async(id:string)=>{host.dataset.recovered=id;}}));
  });
  const view=page.locator('#recovery-test');
  await expect(view).toContainText('旧项目保留');
  await view.getByRole('button',{name:'从自有原件恢复课程'}).click();
  await expect(view.getByRole('alert')).toContainText('暂时无法恢复');
  await view.getByRole('button',{name:'从自有原件恢复课程'}).click();
  await expect(view).toHaveAttribute('data-recovered','clean-course');
  expect(requests).toBe(2);
});
