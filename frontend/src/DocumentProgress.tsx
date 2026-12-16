import {errorText,type Row} from './api';

const actions:Row={parse:'文件解析',extract:'资料提取',index:'资料索引',shared_index:'共享索引',paper_generate:'同结构模拟卷生成',generate:'内容生成',grade:'考试评分',cleanup:'课程清理',study_sync:'自动匹配与解答',vision:'试卷图像识别'};
const results:Row={queued:'排队中',running:'处理中',succeeded:'成功',failed:'失败',retried:'已重新提交',cancelled:'已取消'};

/** Return a complete Chinese summary for job, using its scoped resource name; no internal kind/stage codes reach the UI. */
export function taskSummary(job:Row):string{return `${job.resource_name||'课程资料'} · ${actions[job.kind]||'资料处理'}${results[job.state]||'待处理'}`;}

/** Show current-revision progress for doc; failed states expose their safe reason on hover/focus and retry calls onRetry with the failed job ID. */
export default function DocumentProgress({doc,busy,onRetry}:{doc:Row,busy:boolean,onRetry:(jobId:string)=>void}){
  const job=doc.processing,failed=job?.state==='failed',pending=job&&['queued','running'].includes(job.state);
  const action=job?.kind==='vision'?'图像识别':job?.kind==='extract'?'提取':job?.kind==='parse'?'解析':'索引';
  const automatic=doc.extraction?.verification?.mode==='automatic';
  const emptyPaper=doc.kind==='paper'&&job?.kind==='extract'&&job.state==='succeeded'&&!doc.extraction?.questions?.length;
  const state=failed?action+'失败':pending?action+(job.state==='queued'?'排队中':'处理中'):emptyPaper?'未提取到可用题目':automatic&&doc.state==='ready'?'自动就绪':doc.confirmed?(doc.state==='ready'?'已就绪':'已确认'):job?.kind==='extract'&&job.state==='succeeded'?'提取完成':doc.state==='failed'?'解析失败':'待提取 / 确认';
  const tooltip='document-error-'+doc.id;
  const progress=job?.progress;
  return <><span className={'pill document-status '+(failed?'job-failure':doc.confirmed?'green':'')} tabIndex={failed?0:undefined} aria-describedby={failed?tooltip:undefined}><span>{state}</span>{failed&&<span className="failure-tooltip" id={tooltip} role="tooltip">{errorText(job.error||'处理失败，请重试或检查资料内容。')}</span>}</span>{(pending||failed)&&progress&&progress.total>0&&<small className="task-progress">{progress.stage==='vision'?'图像回读':progress.stage==='repair'?'原文补全':progress.stage==='extract'?'已提取':progress.stage==='ocr'?'正在识别扫描页':'已处理'} {progress.completed} / {progress.total} {progress.stage==='repair'?'批次':progress.stage==='extract'?'片段':'页'}<progress aria-label="文件处理进度" max={progress.total} value={progress.completed}/></small>}{failed&&<button disabled={busy} onClick={()=>onRetry(job.job_id)}>重试</button>}</>;
}
