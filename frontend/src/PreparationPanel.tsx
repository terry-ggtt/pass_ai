import {useEffect,useRef,useState} from 'react';
import {api,type Row} from './api';

/** Start and observe authorized automatic course preparation for base; refresh cards on count changes and discard old-course responses. */
export default function PreparationPanel({base,consented,onRefresh}:{base:string,consented:boolean,onRefresh:()=>Promise<void>}){
  const [data,setData]=useState<Row|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const current=useRef(base),refresh=useRef(onRefresh);current.current=base;refresh.current=onRefresh;
  /** Queue an explicit bounded retry or initial automatic pass; never confirm questions on the student's behalf in the browser. */
  async function start(retry=false){const requested=base;setBusy(true);setError('');try{await api(base+'/prepare'+(retry?'?retry_failed=true':''),{});if(current.current===requested)await refresh.current();}catch(e){if(current.current===requested)setError((e as Error).message);}finally{if(current.current===requested)setBusy(false);}}
  useEffect(()=>{let active=true;let previous='';let polling=false;setData(null);setError('');
    /** Read this effect's course progress, refreshing only on a real state transition; canceled effects cannot publish stale cards. */
    async function poll(){if(polling)return;polling=true;try{const value=await api(base+'/preparation');if(!active)return;setData(value);const key=JSON.stringify(value);if(key!==previous)await refresh.current();previous=key;}catch(e){if(active)setError((e as Error).message);}finally{polling=false;}}
    void poll();const timer=setInterval(()=>void poll(),2500);return()=>{active=false;clearInterval(timer);};},[base,consented]);
  return <section className="panel"><div className="section-head"><div><h2>资料整理与答案匹配</h2><p className="muted">上传后自动校验和恢复题目、匹配已有资料答案；新解答按需生成，避免整门课自动付费。</p></div><button disabled={!consented||busy} onClick={()=>void start(true)}>{busy?'正在启动…':'刷新整理结果'}</button></div>{!consented&&<p>请先开启 AI 资料处理授权，已有题目和解答仍可查看。</p>}{error&&<p role="alert" className="notice">{error}</p>}{data&&<><p role="status">可用题目 {data.questions} 道 · 已有解答 {data.answered} 道 · 资料匹配 {data.matched_answers} 道 · AI 解答 {data.ai_answers} 道{data.pending>0?` · ${data.pending} 项后台处理中`:' · 当前处理已结束'}</p>{data.failed_answers>0&&<p className="notice">{data.failed_answers} 道解答尚未完成，可在需要的原题处查看原因与按需生成。</p>}{data.phase==='quota_exhausted'&&<p className="notice">今日模型额度已用完，已有解答保留；额度恢复后可继续处理。</p>}</>}</section>;
}
