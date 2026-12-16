import {Search,NotebookPen} from 'lucide-react';
import {StudyEmpty} from './StudyJourney';
import {useState} from 'react';
import {type Row} from './api';
import QuestionContent from './QuestionContent';
import QuestionAnswer from './QuestionAnswer';
import MathText from './MathText';
import MistakeButton from './MistakeButton';

/** Collect unique labels across a root and its actual children; composite questions may have no root-level label. */
function knowledge(content:Row):string[]{return Array.from(new Set<string>([...(content.knowledge||[]),...(content.children||[]).flatMap((child:Row)=>knowledge(child))]));}

/** Render owned mistakes with current base/docs/jobs. onChanged syncs collection changes; optional onNavigate opens practice. Returns searchable revision cards while preserving all historical attempts. */
export default function MistakeLibrary({base,mistakes,docs,jobs,onChanged,onNavigate}:{base:string,mistakes:Row[],docs:Row[],jobs:Row[],onChanged:()=>Promise<void>,onNavigate?:(tab:string)=>void}){
  const [filter,setFilter]=useState(''),[page,setPage]=useState(0),[query,setQuery]=useState('');
  const names=Array.from(new Set<string>(mistakes.flatMap(m=>knowledge(m.question.content))));
  const rows=mistakes.filter(m=>(!filter||knowledge(m.question.content).includes(filter))&&[m.question.content.stem,...knowledge(m.question.content)].join(' ').toLowerCase().includes(query.trim().toLowerCase())),index=Math.min(page,Math.max(0,Math.ceil(rows.length/6)-1));
  return <><section className="panel mistake-library-tools"><div className="section-head"><h2><NotebookPen size={20}/>我的错题库</h2><span className="pill">{mistakes.length} 道待复习题目</span></div><p>在考试速通的原题旁点击“加入错题库”；模拟考试失分题也会记录在这里。</p><div className="document-library-tools"><label className="document-search"><Search size={18}/><input aria-label="搜索错题" placeholder="搜索题目内容或知识点" value={query} onChange={e=>{setQuery(e.target.value);setPage(0);}}/></label><label>按知识点筛选<select value={filter} onChange={e=>{setFilter(e.target.value);setPage(0);}}><option value="">全部知识点</option>{names.map(n=><option key={n}>{n}</option>)}</select></label></div></section>
    {!rows.length&&<StudyEmpty title={mistakes.length?'没有匹配的错题':'把值得再练的题留在这里'} description={mistakes.length?'试试其他关键词或知识点。':'在考试速通收藏原题，或完成一次模拟考试后，回到这里复盘。'} actionLabel={mistakes.length?'清除筛选':'前往考试速通'} onAction={mistakes.length?()=>{setFilter('');setQuery('');}:onNavigate?()=>onNavigate('sprint'):undefined}/> }
    {rows.slice(index*6,index*6+6).map(m=><section className="panel question-card" key={m.id}><MistakeButton base={base} questionId={m.question_id} included onChanged={onChanged}/><QuestionContent content={m.question.content}/><details><summary>查看参考答案与解题过程</summary>{m.question.origin==='generated'?<><p className="muted">AI 模拟题参考答案，需结合推导核对。</p><MathText>{m.question.content.reference_answer}</MathText>{m.question.content.rubric?.map((r:Row,i:number)=><div key={i}><MathText>{r.point}</MathText><small>{r.score} 分 · AI 参考分配</small></div>)}</>:<QuestionAnswer question={m.question} docs={docs} jobs={jobs}/>}</details><details><summary>历史练习与收藏记录 · {m.history.length} 条</summary>{m.history.map((event:Row,i:number)=><p key={i}>{event.kind==='collection'?(event.enabled?'手动加入':'取消收藏'):'模拟考试失分'} · {event.at}{event.grade?` · ${event.grade.score}/${event.grade.max_score} 分`:''}</p>)}</details></section>)}
    {rows.length>6&&<div className="actions"><button disabled={!index} onClick={()=>setPage(index-1)}>上一页</button><span>{index+1}/{Math.ceil(rows.length/6)} 页</span><button disabled={(index+1)*6>=rows.length} onClick={()=>setPage(index+1)}>下一页</button></div>}
  </>;
}
