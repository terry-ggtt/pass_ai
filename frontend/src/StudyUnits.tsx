import {useEffect,useRef,useState,type ReactNode} from 'react';
import {api,type Row} from './api';
import MathText from './MathText';

const PAGE_SIZE=6;
const roles:Row={unassigned:'未分配主次',primary:'主考点',associated:'关联考点',prerequisite:'前置知识 / 工具'};

/** Render subject-neutral owned organization for base and optional current questions/renderQuestion; returns coverage-sorted list/detail/practice UI; navigation follows evidence order without mutating stored data. */
export default function StudyUnits({base,questions=[],renderQuestion}:{base:string,questions?:Row[],renderQuestion?:(q:Row)=>ReactNode}){
  const [data,setData]=useState<Row|null>(null),[error,setError]=useState(''),[attempt,setAttempt]=useState(0);
  const [active,setActive]=useState(''),[page,setPage]=useState(0);
  const [questionId,setQuestionId]=useState(''),[evidenceIndex,setEvidenceIndex]=useState(0);
  const marker=JSON.stringify(questions.map(q=>[q.id,q.confirmed,q.content.stem,q.content.children,q.content.knowledge]));
  /** Read current course organization; ignore late responses after changing base or source list, and surface explicit retry on failure. */
  useEffect(()=>{let live=true;setError('');api(base+'/study-units').then(value=>{if(live)setData(value);}).catch(e=>{if(live)setError(e.message);});return()=>{live=false;};},[base,marker,attempt]);
  const unit=data?.units.find((u:Row)=>u.id===active),units:Row[]=[...(data?.units||[])].sort((a:Row,b:Row)=>Number(b.known_coverage_score||0)-Number(a.known_coverage_score||0));
  const pages=Math.max(1,Math.ceil(units.length/PAGE_SIZE)),current=Math.min(page,pages-1),question=questions.find(q=>q.id===questionId);
  const heading=useRef<HTMLDivElement>(null);
  /** Focus the new list/detail/practice screen on navigation; retain page state when returning to the list. */
  useEffect(()=>{if(!data)return;heading.current?.focus({preventScroll:true});heading.current?.scrollIntoView({block:'start'});},[active,questionId,page,evidenceIndex]);
  return <div className="study-units">
    <div ref={heading} tabIndex={-1} className="study-unit-heading" aria-label="备考单元"/>
    {error&&<p role="alert" className="notice">{error}<button onClick={()=>setAttempt(x=>x+1)}>重新读取</button></p>}
    {!data&&!error&&<p role="status">正在整理课程考点…</p>}
    {data&&<>{(unit||question)&&<div className="actions"><button onClick={()=>{setActive('');setQuestionId('');}}>返回备考单元列表</button>{question&&unit&&<button onClick={()=>setQuestionId('')}>返回单元详情</button>}</div>}{data.stale_mapping_count>0&&<p className="notice">{data.stale_mapping_count} 条小问归类因来源更新已暂停使用，请按新原题重新归类。</p>}
    {!unit&&!question&&<>
    {!units.length&&<p className="empty">提取资料后显示课程备考单元。</p>}
    {units.slice(current*PAGE_SIZE,(current+1)*PAGE_SIZE).map(u=><div className="path-row study-unit-row" key={u.id}>
      <button className="text" onClick={()=>{setActive(u.id);setQuestionId('');}}><strong>{u.name}</strong><small>{u.knowledge_ids.length} 个考点 · {u.question_count} 道独立题目/小问 · {u.paper_count} 份去重来源 · {u.years.length} 个资料年份</small></button>
      <span className="study-unit-coverage"><span className="coverage-value">{u.known_coverage_score} 分已知覆盖</span><small>{u.shared_score_count>0?'含跨单元共同覆盖，不可累加':''}{u.unknown_score_count>0?` · ${u.unknown_score_count} 题分值未标注`:''}</small></span>
    </div>)}
    {pages>1&&<div className="actions"><button disabled={current===0} onClick={()=>setPage(current-1)}>上一页</button><span>{current+1}/{pages} 页 · {units.length} 个备考单元</span><button disabled={current+1>=pages} onClick={()=>setPage(current+1)}>下一页</button></div>}
    </>}{unit&&!question&&<section className="notice study-unit-detail"><div className="section-head"><h3>{unit.name}</h3></div>
      <div className="tags">{unit.knowledge_ids.map((key:string)=><span className="tag" key={key}>{data.points.find((p:Row)=>p.id===key)?.name}</span>)}</div>
      <h4>常考题型 / 典型任务</h4>{unit.families.length?unit.families.map((f:Row)=><div key={f.id}><strong>{f.name}</strong><p>{f.task}</p><p>方法与适用条件：{f.constraints||'尚未注明'}</p></div>):<p>尚未归类具体任务；“选择题、简答题”是作答形式，不直接视为同一种解题方法。</p>}
      <h4>原题与真实小问</h4><p>年份为来源元数据，不等于已确认完整试卷年份；共同覆盖分值不能跨单元累加。</p>
      {unit.evidence.map((e:Row,i:number)=><details key={e.question_id+':'+e.path.join('.')}><summary>{i+1}. {e.filename} · {e.path.length?'小问 '+e.path.map((x:number)=>x+1).join('.'):'整题'} · {e.score==null?'原卷未明确分值':e.score+' 分'}{e.shared_score?'（共同覆盖）':''}{!e.directly_assessed?' · 仅前置知识':''}</summary>{e.path.length>0&&<p>整题总分：{e.root_score==null?'未标注':e.root_score+' 分'}；不会将整题分值平均分配给小问。</p>}
        {e.parent_context&&<div><strong>原题共同条件</strong><MathText>{e.parent_context}</MathText></div>}<MathText>{e.stem}</MathText>
        <div className="tags">{e.knowledge.map((k:Row)=><span key={k.id} className="tag">{k.name} · {roles[k.role]}</span>)}</div>
        {renderQuestion&&<button onClick={()=>{setEvidenceIndex(i);setQuestionId(e.question_id);}}>练习完整原题（保留共同条件）</button>}
      </details>)}
    </section>}{question&&renderQuestion&&<section aria-label="单元原题练习">{unit&&<div className="sprint-pagination" aria-label="单元练习分页"><button disabled={evidenceIndex===0} onClick={()=>{const next=evidenceIndex-1;setEvidenceIndex(next);setQuestionId(unit.evidence[next].question_id);}}>上一题</button><span>第 {evidenceIndex+1} / {unit.evidence.length} 题</span><button disabled={evidenceIndex+1>=unit.evidence.length} onClick={()=>{const next=evidenceIndex+1;setEvidenceIndex(next);setQuestionId(unit.evidence[next].question_id);}}>下一题</button></div>}{renderQuestion(question)}</section>}</>}
  </div>;
}
