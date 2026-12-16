import {test,expect,type Page} from '@playwright/test';

/** Mount actual question/editor components on page with local fixtures; no saved data or paid model requests are used. */
async function mount(page:Page){
  await page.route('**/api/v1/**',route=>route.fulfill({json:{detail:'isolated fixture'}}));
  await page.goto('/');
  await page.evaluate(async()=>{
    const rp='/node_modules/.vite/deps/react.js',dp='/node_modules/.vite/deps/react-dom_client.js';
    const cp='/src/QuestionContent.tsx',ep='/src/QuestionTreeEditor.tsx';
    const React=await import(/* @vite-ignore */rp),DOM=await import(/* @vite-ignore */dp);
    const Content=await import(/* @vite-ignore */cp),Editor=await import(/* @vite-ignore */ep);
    const R=React.default||React;document.getElementById('root')!.remove();
    const host=document.createElement('div');host.id='figure-test';host.style.cssText='max-width:900px;margin:auto;padding:16px';document.body.appendChild(host);
    const preview='data:image/svg+xml;base64,'+btoa('<svg xmlns="http://www.w3.org/2000/svg" width="600" height="380"><rect width="600" height="380" fill="white"/><path d="M80 280 L400 280 L80 60 Z" fill="none" stroke="green"/></svg>');
    const figure={origin:'generated',preview,caption:'三角形 ABC',bbox:[0,0,1,1]};
    /** Keep edits in local React state and expose the resulting crop for behavioral assertions. */
    function Fixture(){
      const [node,setNode]=R.useState({source:{page:1},figures:[]});
      return R.createElement(R.Fragment,null,
        R.createElement(Content.default,{content:{stem:'根据共享图回答问题',materials:[{kind:'figure',text:'共享条件',figures:[figure]}],children:[{stem:'选择对应的图',options:{A:'三角形',B:'另一幅图'},figures:[{...figure,option:'A'},{...figure,option:'B',preview:''}]}]}}),
        R.createElement(Editor.FigureEditor,{node,onChange:setNode,sourceDocument:{id:'d',revision:1}}),
        R.createElement('output',{'aria-label':'编辑结果'},JSON.stringify(node)));
    }
    (DOM.default||DOM).createRoot(host).render(R.createElement(Fixture));
  });
}

test('共享图和图片选项可查看放大，缺图显示提示，手机无页面溢出',async({page})=>{
  await mount(page);
  await expect(page.getByAltText('三角形 ABC',{exact:true})).toHaveCount(2);
  await expect(page.locator('.question-option').first().getByAltText('三角形 ABC',{exact:true})).toBeVisible();
  await expect(page.getByText('题图暂不可用，请对照原件补全后作答。')).toBeVisible();
  await page.getByLabel('查看题图，展开可放大').first().click();
  await expect(page.locator('.figure-expanded').first()).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/figures-mobile.png',fullPage:true});
});

test('原件配图支持拖动框选、精调坐标与删除，不触发生题',async({page})=>{
  await mount(page);
  // A controlled same-origin page preview exercises actual pointer coordinates.
  await page.route('**/api/v1/figures/source/**',route=>route.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400"><rect width="400" height="400" fill="white"/><circle cx="200" cy="200" r="80" stroke="green" fill="none"/></svg>'}));
  await page.getByRole('button',{name:'从原件添加配图'}).click();
  const crop=page.getByLabel('在原页框选题图');await crop.scrollIntoViewIfNeeded();
  await expect(crop.locator('img')).toBeVisible();
  const box=(await crop.boundingBox())!;
  await page.mouse.move(box.x+box.width*.2,box.y+box.height*.2);await page.mouse.down();
  await page.mouse.move(box.x+box.width*.7,box.y+box.height*.8);await page.mouse.up();
  const output=page.getByLabel('编辑结果');
  await expect.poll(async()=>JSON.parse((await output.textContent())!).figures[0].bbox[0]).toBeCloseTo(.2,1);
  await page.getByLabel('左',{exact:true}).fill('0.1');
  await expect.poll(async()=>JSON.parse((await output.textContent())!).figures[0].bbox[0]).toBe(.1);
  await page.screenshot({path:'test-results/figure-crop.png',fullPage:true});
  await page.getByRole('button',{name:'移除配图 1'}).click();
  await expect(output).toContainText('"figures":[]');
});
