import {type Page} from '@playwright/test';

/** Open current sprint practice for fixture questionIds and optional rows; refresh owned question fixtures without creating any paid task. */
export async function fixturePractice(page:Page,questionIds:string[],rows:any[]=[]){
  await page.route('**/api/v1/courses/*/sprint',route=>route.fulfill({json:{id:'ui-sprint',payload:{config:{days:2,total_score:100,target_score:60,foundation:'weak',types:[],top_k:20},rows,examples:questionIds.map(question_id=>({question_id})),tasks:[],sample_count:0,distinct_years:0,complete_sample_count:0,scored_sample_count:0,algorithm_version:'sprint-v2'}}}));
  await page.getByRole('button',{name:'考试速通',exact:true}).click();
  await page.getByRole('button',{name:'刷新数据',exact:true}).click();
  await page.getByRole('tab',{name:'专项练习',exact:true}).click();
}
