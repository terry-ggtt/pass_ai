import {useEffect,useState} from 'react';
import {api,type Row} from './api';

/** Present live private usage/reset/action for owned base, refreshing when jobs reach a new state; isAdmin exposes only the authorized circuit reset action. */
export default function AiUsage({base,jobs,isAdmin=false}:{base:string,jobs:Row[],isAdmin?:boolean}){
  const [usage,setUsage]=useState<Row|null>(null),[error,setError]=useState('');
  const marker=jobs.slice(0,8).map(j=>j.id+':'+j.state).join('|');
  useEffect(()=>{let live=true;api(base+'/ai-usage').then(value=>{if(live)setUsage(value);}).catch(e=>{if(live)setError(e.message);});return()=>{live=false;};},[base,marker]);
  /** Reset only the provider circuit after admin refill; daily quotas remain enforced server-side. */
  async function restore(){try{await api('/ops/model-circuit/reset',{});setUsage(await api(base+'/ai-usage'));}catch(e){setError((e as Error).message);}}
  /** Refresh only local budget aggregates after a reset or admin action; no model is called. */
  async function refresh(){try{setUsage(await api(base+'/ai-usage'));setError('');}catch(e){setError((e as Error).message);}}
  if(!usage)return error?<p className="muted" role="status">AI 用量暂时无法读取，请稍后刷新。</p>:null;
  return <details className={'ai-usage '+(!usage.can_request?'notice':'')} open={!usage.can_request}>
    <summary><span className={usage.can_request?'usage-available':'usage-paused'}>{usage.can_request?'AI 服务可用':'AI 请求已暂停'}</span><span className="usage-summary-link">今日用量与说明</span></summary>
    <p>今日用量 {(usage.course.tokens/1000).toFixed(1)}k{usage.budget_enabled===false?' token · 额度上限已临时取消':` / ${(usage.course.token_limit/1000).toFixed(0)}k token`}。</p>
    <p>{usage.action}{usage.budget_enabled!==false&&<> 下次额度恢复：{new Date(usage.reset_at).toLocaleString('zh-CN')}。</>}</p>
    <p>本课程 {usage.course.calls}{usage.budget_enabled!==false&&`/${usage.course.call_limit}`} 次请求 · 账号 {(usage.account.tokens/1000).toFixed(1)}k{usage.budget_enabled!==false&&`/${(usage.account.token_limit/1000).toFixed(0)}k`} token。</p>
    <p>默认只自动整理和匹配资料答案；需要时再生成解答，避免对整门课自动批量付费。生成失败也可能消耗额度。</p><button onClick={()=>void refresh()}>刷新用量</button>
    {isAdmin&&usage.provider_blocked&&<button onClick={()=>void restore()}>服务余额已处理，恢复请求</button>}{error&&<p role="alert">{error}</p>}
  </details>;
}
