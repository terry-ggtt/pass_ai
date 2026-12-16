import GenerationFailure from './GenerationFailure';
import './generation.css';
import QuestionContent from './QuestionContent';
import {ChildAnswers} from './QuestionTreeEditor';
import {useRef,useState,useEffect} from 'react';
import VariantEditor from './VariantEditor';
import MathText from './MathText';
import {api,type Row} from './api';

/** Return whether job represents a local submission or durable unfinished task. */
const active=(job?:Row)=>!!job&&['submitting','queued','running'].includes(job.state);
const phases:Row={reading_sources:'正在读取题目与参考资料',generating_content:'正在生成内容',checking_content:'正在检查题型、答案与引用',reviewing_answer:'正在核验答案与资料依据'};
const VARIANT_MODE='integrated_structure';
const methods:Row={question_group:'题组逐小问核对',unsupported:'需人工核对',exact_expression:'精确表达式计算',polynomial_derivative:'多项式求导',unique_real_root:'唯一实数解检查',real_solution_set:'实数解集检查',exact_matrix_determinant:'矩阵行列式验算',exact_numeric_proposition:'数值命题核验',literal_option_uniqueness:'选项唯一性检查'};

/** Show per-question answer/variant jobs and related generated results; callbacks enqueue, retry and explicitly confirm within the owned course. */
export default function QuestionGeneration({question,jobs,variants,onGenerate,onRetry,onConfirm,base,onChanged,onSourceIssue}:{question:Row,jobs:Row[],variants:Row[],onGenerate:(kind:string,options?:Row)=>Promise<Row>,onRetry:(job:Row)=>Promise<Row>,onConfirm:(variant:Row)=>Promise<void>,base?:string,onChanged?:()=>Promise<void>,onSourceIssue?:()=>void}){
  const [submitting,setSubmitting]=useState(''),[error,setError]=useState('');
  const [editing,setEditing]=useState<Row|null>(null);
  /** Clear transient editing and error state when the source changes; variant targets derive from the current source. */
  useEffect(()=>{setEditing(null);setError('');},[question.id]);
  const lock=useRef(false);
  const relevant=jobs.filter(j=>j.kind==='generate'&&j.resource_id===question.id);
  const answer=relevant.find(j=>j.generation_kind==='answer'),variant=relevant.find(j=>j.generation_kind==='variant');
  const working=!!submitting||!!editing||relevant.some(active);
  /** Serialize generation and migrate old variant settings through a fresh request.
   * @param kind Answer or variant action.
   * @param failed Optional failed job; retry only if its targets match the current fixed policy.
   * @returns Promise after submission; failures appear on this card without automatic paid retries.
   */
  async function submit(kind:string,failed?:Row){
    if(lock.current||working)return;
    lock.current=true;setSubmitting(kind);setError('');
    try{if(failed&&(kind!=='variant'||failed.target_type===question.content.type&&failed.target_difficulty==='medium'&&failed.variation_mode===VARIANT_MODE))await onRetry(failed);else await onGenerate(kind,{type:question.content.type,difficulty:'medium',variation_mode:VARIANT_MODE});}catch(e){setError((e as Error).message);}finally{lock.current=false;setSubmitting('');}
  }
  /** Confirm only the explicitly reviewed variant; item is the generated owned question, not its original source. */
  async function confirm(item:Row){if(lock.current)return;lock.current=true;setSubmitting('confirm');setError('');try{await onConfirm(item);}catch(e){setError((e as Error).message);}finally{lock.current=false;setSubmitting('');}}
  /** Discard item through the owner-scoped soft-delete API, then read current results without regenerating. */
  async function discard(item:Row){if(!base||lock.current)return;lock.current=true;setSubmitting('discard');try{await api(base+`/questions/${item.id}/discard`,{});await onChanged?.();}catch(e){setError((e as Error).message);}finally{lock.current=false;setSubmitting('');}}
  /** Reveal the shared usage/reset guidance instead of creating another doomed quota retry; existing answers remain usable. */
  function showUsage(){const panel=document.querySelector<HTMLDetailsElement>('.ai-usage');if(panel){panel.open=true;panel.scrollIntoView({block:'center',behavior:'smooth'});}}
  /** Render progress/result for job and answer/variant kind; failed tasks receive a compact recovery card. Returns live status without automatic retries. */
  function status(job:Row|undefined,kind:string){
    if((!job||job.stage==='source_corrected')&&submitting!==kind)return null;
    const label=kind==='answer'?'解答':'变式题',pending=active(job)||submitting===kind;
    if(job?.state==='failed'&&!pending)return <GenerationFailure key={kind} label={label} error={job.error||''} disabled={working} onRetry={()=>void submit(kind,job)} onSourceIssue={onSourceIssue} onUsage={showUsage} draft={job.result?.variant_draft}/>;
    return <div className="generation-status" key={kind} role="status">
      <strong>{label}：{pending?(job?.state==='submitting'?'正在提交任务':job?.state==='running'?(phases[job.stage]||'正在处理，请稍候'):'已提交，正在排队'):job?.state==='succeeded'?(kind==='answer'?'已更新，见上方 AI 解答':'已生成，结果见本题下方'):job?.state==='failed'?'生成失败，未发布新结果':job?.state==='cancelled'?'已取消':'已重新提交'}</strong>
      {pending&&<><progress aria-label={label+'生成进度'}/><small>后台处理中，请勿重复提交；完成后会自动显示。</small></>}

    </div>;
  }
  const stale=variants.filter(item=>item.content._source_stale);
  const all=variants.filter(item=>!item.content._source_stale&&!item.content.lifecycle?.discarded).sort((a,b)=>String(b.created_at||'').localeCompare(String(a.created_at||'')));
  const seen=new Set<string>();
  const ordered=all.filter(item=>{const key=JSON.stringify([item.content.type,item.content.stem.replace(/\s/g,''),Object.entries(item.content.options||{}).sort(),item.content.children||[],item.content.materials||[]]);if(seen.has(key))return false;seen.add(key);return true;});
  return <div className="question-generation"><div className="actions">
    <button disabled={!question.confirmed||working} onClick={()=>void submit('answer')}>{submitting==='answer'||active(answer)?'解答处理中…':question.content.answer_bundle?'重新生成解答':'生成解答与得分步骤'}</button>
    <button disabled={!question.confirmed||working} onClick={()=>void submit('variant')}>{submitting==='variant'||active(variant)?'变式题处理中…':'生成同考点变式题'}</button>
    {question.origin==='generated'&&!question.confirmed&&<button disabled={!!submitting||!!editing} onClick={()=>void confirm(question)}>核对无误，加入题库</button>}
    {question.origin==='generated'&&!question.confirmed&&base&&<><button onClick={()=>setEditing(question)}>编辑</button><button disabled={!!submitting} onClick={()=>void discard(question)}>丢弃</button></>}
  </div>{editing&&<p className="notice" role="status">请先保存或取消编辑，再生成新题或确认入库。</p>}{error&&<p className="notice" role="alert">{error}</p>}{status(answer,'answer')}{status(variant,'variant')}{stale.length>0&&<p className="notice">{stale.length} 道旧变式依赖已修正的识别内容，已暂停使用；记录保留，可基于正确原题重新生成。</p>}
  {editing?.id===question.id&&base&&<VariantEditor item={question} onClose={()=>setEditing(null)} onSave={async content=>{await api(base+`/questions/${question.id}`,{content,confirm:false},'PUT');await onChanged?.();}}/>}
  {ordered.length>0&&<section className="generated-variants" aria-label="本题生成的变式题"><h3>同考点变式题 · {ordered.length} 道</h3>{all.length>ordered.length&&<p className="muted">已合并显示 {all.length-ordered.length} 条相同内容的历史生成结果，原始记录保留。</p>}{ordered.map((item,index)=><details className="variant-result" key={item.id} open={index===0}><summary>AI 变式题 {index+1} · {item.confirmed?'已加入题库':'待核对'}</summary>
    <p className="notice">{item.content.validation?.status==='verified'&&item.content.lifecycle?.state==='verified'?'答案已独立验算（仅覆盖列明方法）':item.confirmed?'已人工确认，尚未独立验算':'待核对：模型审核或人工确认不等于独立验算'} · {methods[item.content.validation?.method]||'未记录独立验算方法'}{item.content.validation?.reason&&' · '+item.content.validation.reason}</p>
    {item.content.validation?.steps?.length>0&&<details><summary>查看验算步骤</summary>{item.content.validation.steps.map((step:string,i:number)=><MathText key={i}>{step}</MathText>)}</details>}
    <QuestionContent content={item.content}/>
    {item.content.generation_spec&&<details><summary>本题命题目标与核对要求</summary><p>{item.content.generation_spec.course_scope} · {item.content.generation_spec.organization==='group'?'题组':'单题'}</p><p>能力目标：{item.content.generation_spec.assessment?.abilities?.join('、')||'原题尚未标注，请人工核对'}</p><p>解题路径：{item.content.generation_spec.assessment?.solution_path?.join(' → ')||'原题尚未标注'}</p><p>{item.content.generation_spec.difficulty_rule}</p><ul>{item.content.generation_spec.verification_requirements?.map((text:string,i:number)=><li key={i}>{text}</li>)}</ul><small>难度和预计用时是命题目标，尚非真实作答数据校准结果。</small></details>}

    <p>{item.content.knowledge?.join(' / ')} · {item.content.score??'待定'} 分</p>
    <h4>AI 参考答案与解题步骤</h4><MathText>{item.content.reference_answer}</MathText>
    {item.content.rubric?.map((point:Row,i:number)=><div key={i}><MathText>{point.point}</MathText><span>{point.score} 分</span></div>)}
    <ChildAnswers node={item.content}/>
    {!item.confirmed&&<button disabled={!!submitting||!!editing} onClick={()=>void confirm(item)}>核对无误，加入题库</button>}
    {!item.confirmed&&base&&<><button disabled={!!submitting} onClick={()=>setEditing(item)}>编辑</button><button disabled={!!submitting} onClick={()=>void discard(item)}>丢弃</button></>}
    {editing&&editing.id===item.id&&base&&<VariantEditor item={editing} onClose={()=>setEditing(null)} onSave={async content=>{await api(base+`/questions/${item.id}`,{content,confirm:false},'PUT');await onChanged?.();}}/>}
  </details>)}</section>}</div>;
}
