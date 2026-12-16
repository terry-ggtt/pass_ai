import {useEffect,useRef,useState} from 'react';
import {api,type Row} from './api';

/** Fetch bounded private answer-style examples for base on demand; discard results after a course change and never call an external model. */
export default function AnswerStylePanel({base}:{base:string}){
  const [data,setData]=useState<Row|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const current=useRef(base);current.current=base;
  useEffect(()=>{setData(null);setError('');setBusy(false);},[base]);
  /** Read course-local samples and publish only if base is still current; show safe API failures. */
  async function load(){const requested=base;setBusy(true);setError('');try{const result=await api(base+'/answer-style');if(current.current===requested)setData(result);}catch(e){if(current.current===requested)setError((e as Error).message);}finally{if(current.current===requested)setBusy(false);}}
  return <section className="panel"><div className="section-head"><div><h2>本课程答案风格</h2><p className="muted">生成解答时参考上传答案的步骤、术语与分点方式；不将样例当作学校统一标准。</p></div><button disabled={busy} onClick={()=>void load()}>{busy?'正在读取…':'查看答案风格依据'}</button></div>{error&&<p role="alert">{error}</p>}{data&&<><p className="notice">{data.notice}</p>{data.status==='insufficient'?<p>尚无可用答案样例，可上传参考答案或含解答的试卷。</p>:<><p>已找到 {data.examples.length} 个答案片段。{data.hints.join('；')}</p>{data.examples.map((example:Row,index:number)=><details key={index}><summary>{example.filename} · 第 {example.source.page} 页 · {example.automatic?'自动整理样例':example.confirmed?'已确认':'资料样例'}</summary><p className="preserve-text">{example.text}</p></details>)}</>}</>}</section>;
}
