import {StudyEmpty} from './StudyJourney';
import MistakeButton from './MistakeButton';
import SprintPlanUnits,{groupPlanTasks} from './SprintPlanUnits';
import QuestionTypeExamples from './QuestionTypeExamples';
import StudyUnits from './StudyUnits';
import SourceQuote from './SourceQuote';
import {readPosition,savePosition} from './navigation';
import QuestionContent from './QuestionContent';
import {useEffect,useRef,useState} from 'react';
import {api,type Row} from './api';
import MathText from './MathText';
import QuestionAnswer from './QuestionAnswer';
import QuestionGeneration from './QuestionGeneration';
import './sprint.css';

const types:Row={choice:'选择题',fill:'填空题',true_false:'判断题',short:'简答题',calculation:'计算题',proof:'证明题',essay:'论述题'};
const metrics:Row={frequency:'历史考频',score_share:'历史分值占比',teacher:'教师重点（按来源折减）',slides:'课件强调',stability:'题型稳定性',recency:'最近出现'};
const defaults:Row={days:2,daily_minutes:240,total_score:100,target_score:60,foundation:'weak',types:[],top_k:20};

/** Return whether question or its leaf children includes name; composite roots may have no direct knowledge labels. */
function includesKnowledge(question:Row,name:string):boolean{return question.knowledge?.includes(name)||(question.children||[]).some((child:Row)=>includesKnowledge(child,name));}

/** Show the private sprint report for base; questions/jobs/docs are live owner data and callbacks reuse existing queued generation/exam navigation. */
export default function ExamSprint({base,questions,jobs,docs,mistakes,initialReport,onReport,consented,onGenerate,onRetry,onRefresh,onNavigate}:{base:string,questions:Row[],jobs:Row[],docs:Row[],mistakes:Row[],initialReport:Row|null,onReport:(report:Row)=>void,consented:boolean,onGenerate:(q:Row,kind:string,options?:Row)=>Promise<Row>,onRetry:(j:Row)=>Promise<Row>,onRefresh:()=>Promise<void>,onNavigate:(tab:string)=>void}){
  const saved=useRef(readPosition('sprint:'+base));
  const [report,setReport]=useState<Row|null>(initialReport),[config,setConfig]=useState<Row>(initialReport?.payload.config||defaults),[busy,setBusy]=useState(false),[loading,setLoading]=useState(!initialReport),[error,setError]=useState(''),[order,setOrder]=useState('unit'),[focus,setFocus]=useState(String(saved.current.focus||''));
  const [loadAttempt,setLoadAttempt]=useState(0),[loadError,setLoadError]=useState(''),[draftChanged,setDraftChanged]=useState(false);
  const configEdited=useRef(false);
  const reportWrites=useRef(0);
  const [test,setTest]=useState<Row|null>(null),[split,setSplit]=useState({cutoff:new Date().getFullYear()-2,holdout_year:new Date().getFullYear()-1,k:10});
  const [view,setView]=useState(['ranking','practice','plan','backtest'].includes(saved.current.view)?saved.current.view:'ranking'),[showConfig,setShowConfig]=useState(false),[evidence,setEvidence]=useState<Row|null>(null);
  const [rankPage,setRankPage]=useState(0),[questionIndex,setQuestionIndex]=useState(0),[planDay,setPlanDay]=useState(1),[taskPage,setTaskPage]=useState(0);
  const [historyOptions,setHistoryOptions]=useState<Row|null>(null);
  const splitChosen=useRef(false);
  /** Read zero-model date eligibility when opening replay; suggest two known years only until the user explicitly edits the split. */
  useEffect(()=>{if(view!=='backtest')return;let current=true;api(base+'/sprint/backtest-options').then(options=>{if(!current)return;setHistoryOptions(options);if(!splitChosen.current&&options.years.length>=2){setSplit(old=>({...old,cutoff:options.years.at(-2),holdout_year:options.years.at(-1)}));}}).catch(e=>{if(current)setError(e.message);});return()=>{current=false;};},[view,base]);
  /** Keep the user's explicit year key/value from being overwritten by late eligibility responses. */
  function changeSplit(key:string,value:number){splitChosen.current=true;setSplit(old=>({...old,[key]:value}));}
  const lock=useRef(false);
  const sourceMarker=JSON.stringify(docs.map(d=>[d.id,d.revision,d.confirmed]).sort());
  const previousSources=useRef<string|null>(docs.length?sourceMarker:null);
  /** Ignore initial parent loading; later document revisions invalidate the visible report without launching paid work. */
  useEffect(()=>{if(previousSources.current===null){if(docs.length)previousSources.current=sourceMarker;return;}if(previousSources.current!==sourceMarker){setReport(value=>value?{...value,stale:true}:value);previousSources.current=sourceMarker;}},[sourceMarker]);
  useEffect(()=>{let current=true;const version=reportWrites.current;setLoadError('');api(base+'/sprint').then(value=>{if(current&&version===reportWrites.current){setReport(value);if(value&&!configEdited.current)setConfig(value.payload.config);}}).catch(e=>{if(current)setLoadError(e.message);}).finally(()=>{if(current)setLoading(false);});return()=>{current=false;};},[base,loadAttempt]);
  /** Retain the last loaded/saved report in the authenticated parent's course cache across tab navigation; never persist it to shared browser storage. */
  useEffect(()=>{if(report)onReport(report);},[report]);
  /** Apply preset patch to the editable draft only; no network request or existing report title changes before explicit submit. */
  function preset(patch:Row){configEdited.current=true;setDraftChanged(true);setConfig(old=>({...old,...patch}));setShowConfig(true);}
  /** Save an evidence-based report with optional preset patch; prevent duplicate requests and preserve a failed draft. */
  async function build(patch:Row={}){if(lock.current)return;lock.current=true;reportWrites.current++;setBusy(true);setError('');const value={...config,...patch};try{setReport(await api(base+'/sprint',value));setConfig(value);setDraftChanged(false);configEdited.current=false;setShowConfig(false);setView('ranking');setFocus('');setQuestionIndex(0);setRankPage(0);setPlanDay(1);setTaskPage(0);}catch(e){setError((e as Error).message);}finally{lock.current=false;setBusy(false);}}
  /** Optimistically complete task in current report and roll back on failure; server enforces task/course ownership. */
  async function toggle(task:Row){if(!report||lock.current)return;lock.current=true;setBusy(true);const previous=report;const done=task.state!=='done';setReport({...report,payload:{...report.payload,tasks:report.payload.tasks.map((item:Row)=>item.id===task.id?{...item,state:done?'done':'todo'}:item)}});try{setReport(await api(base+`/sprint/${report.id}/tasks`,{task_id:task.id,done},'PUT'));}catch(e){setReport(previous);setError((e as Error).message);}finally{lock.current=false;setBusy(false);}}
  /** Evaluate only dated historical documents under split; no model or future learning profile is used. */
  async function replay(){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{setTest(await api(base+'/sprint/backtest',split));}catch(e){setError((e as Error).message);}finally{lock.current=false;setBusy(false);}}
  /** Confirm generated item after explicit review, preserving its exact content and current course ownership. */
  async function confirm(q:Row){await api(base+`/questions/${q.id}`,{content:q.content,confirm:true},'PUT');await onRefresh();}
  const payload=report?.payload;
  const materialYears=new Set<number>((payload?.rows||[]).flatMap((row:Row)=>row.evidence.map((e:Row)=>e.year).filter(Boolean)));
  const rows=payload?[...payload.rows].sort((a,b)=>order==='exam'?a.exam_rank-b.exam_rank:a.study_rank-b.study_rank):[];
  const row=rows.find(r=>r.knowledge_id===focus);
  const completed=payload?.tasks.filter((t:Row)=>t.state==='done').length||0;
  const rankPages=Math.max(1,Math.ceil(rows.length/6)),currentRankPage=Math.min(rankPage,rankPages-1);
  const visibleRows=rows.slice(currentRankPage*6,currentRankPage*6+6);
  const practice=focus?questions.filter(q=>q.confirmed&&q.origin==='historical'&&!q.content._source_stale&&row&&(includesKnowledge(q.content,row.name)||row.examples.some((e:Row)=>e.question_id===q.id))):
    (payload?.examples||[]).map((entry:Row)=>questions.find(q=>q.id===entry.question_id)).filter((q:Row|undefined):q is Row=>!!q&&!q.content._source_stale);
  const currentQuestion=Math.min(questionIndex,Math.max(0,practice.length-1));
  const q=practice[currentQuestion];
  /** Resolve saved practice ID only after current authorized questions arrive; no index from another result order is trusted. */
  useEffect(()=>{if(!saved.current.questionId||!practice.length)return;const index=practice.findIndex((item:Row)=>item.id===saved.current.questionId);saved.current.questionId='';if(index>=0)setQuestionIndex(index);},[questions,report,focus]);
  /** Persist current view/focus/source ID only; actual contents and availability always come from the owned API. */
  useEffect(()=>{if(payload)savePosition('sprint:'+base,{view,focus,questionId:q?.id||saved.current.questionId||''});},[base,view,focus,q?.id,payload]);
  const planDays:number[]=Array.from(new Set<number>((payload?.tasks||[]).map((task:Row)=>task.day))).sort((a,b)=>a-b);
  const currentDay=planDays.includes(planDay)?planDay:(planDays[0]||1);
  const dayTasks:Row[]=(payload?.tasks||[]).filter((task:Row)=>task.day===currentDay);
  const dayUnits=groupPlanTasks(dayTasks);
  const taskPages=Math.max(1,Math.ceil(dayUnits.length/8)),currentTaskPage=Math.min(taskPage,taskPages-1);
  const dialog=useRef<HTMLDialogElement>(null),practiceHeading=useRef<HTMLHeadingElement>(null),answerDetails=useRef<HTMLDetailsElement>(null);
  /** Open the selected evidence in a native modal, retaining keyboard focus trapping and Escape support. */
  useEffect(()=>{if(evidence&&!dialog.current?.open)dialog.current?.showModal();},[evidence]);
  /** Move the newly selected view into sight; practice headings receive keyboard focus after point/question navigation. */
  useEffect(()=>{const frame=requestAnimationFrame(()=>{if(view==='practice')practiceHeading.current?.focus({preventScroll:true});document.getElementById('sprint-active-view')?.scrollIntoView({block:'start'});});return()=>cancelAnimationFrame(frame);},[view,focus,questionIndex]);
  /** Select view next without losing persisted report, draft options, task completion or live background jobs. */
  function navigate(next:string){setView(next);setError('');}
  /** Open only point's matching original questions; an empty set is explained rather than replaced with unrelated examples. */
  function openPractice(point:Row){setFocus(point.knowledge_id);setQuestionIndex(0);navigate('practice');}
  /** Close the native evidence modal and clear selection; browser returns focus to its invoking evidence button. */
  function closeEvidence(){dialog.current?.close();setEvidence(null);}
  /** Reveal the visible item's answer before queued generation; item identifies the current original and kind selects answer/variant. */
  function generateFor(item:Row,kind:string,options:Row={}){if(kind==='answer'&&answerDetails.current)answerDetails.current.open=true;return onGenerate(item,kind,options);}
  /** Reveal answer progress before retrying job when it is an answer task; return the existing durable retry response. */
  function retryVisible(job:Row){if(job.generation_kind==='answer'&&answerDetails.current)answerDetails.current.open=true;return onRetry(job);}
  /** Render live question item with optional grouped batch feedback; references/results remain scoped by original ID. */
  function questionCard(item:Row){
    const related=questions.filter(v=>v.origin==='generated'&&v.content.provenance?.original_question_id===item.id);
    const doc=docs.find(d=>d.id===item.document_id);
    return <article data-question-id={item.id} className="question-card sprint-practice-card" key={item.id}>
      <p className="eyebrow">{types[item.content.type]} · {item.content.score==null?'分值未标注':`${item.content.score} 分`} · {doc?.filename||'课程原题'}</p>
      <MistakeButton base={base} questionId={item.id} included={mistakes.some(m=>m.question_id===item.id)} onChanged={onRefresh}/>
      <QuestionContent content={item.content}/>

      <details ref={answerDetails} className="sprint-answer" open={order==='type'&&view==='ranking'?true:undefined}><summary>查看参考答案与解题过程</summary><QuestionAnswer question={item} jobs={jobs} docs={docs}/></details>

      <QuestionGeneration key={item.id} base={base} onChanged={onRefresh} onSourceIssue={()=>onNavigate('documents')} question={item} jobs={jobs} variants={related} onGenerate={(kind,options)=>generateFor(item,kind,options)} onRetry={retryVisible} onConfirm={confirm}/>
    </article>;
  }
  return <div className="exam-sprint">
    <section className="panel sprint-intro sprint-compact"><div className="section-head"><div><h2>先选考点，再练典型题</h2><p className="muted">{payload?`剩余 ${payload.config.days} 天 · 目标 ${payload.config.target_score} / ${payload.config.total_score} 分`:'根据剩余天数、目标和基础，整理你的备考重点。'}</p></div>{payload&&<button aria-expanded={showConfig} onClick={()=>setShowConfig(!showConfig)}>{showConfig?'收起设置':'调整备考目标'}</button>}</div>
      {!loading&&(docs.length>0||payload)&&(!payload||showConfig)&&<><div className="actions sprint-presets"><button disabled={busy||loading} onClick={()=>preset({days:1})}>我只剩 1 天</button><button disabled={busy||loading} onClick={()=>preset({target_score:Math.min(60,config.total_score)})}>优先准备及格核心考点</button><button disabled={busy||loading} onClick={()=>preset({top_k:20})}>最值得背的 20 道题</button><button disabled={busy||loading} onClick={()=>preset({types:['short','calculation']})}>只练简答题和计算题</button></div>
      {draftChanged&&<p role="status" className="notice">目标已调整，尚未应用；点击下方“生成 / 调整速通方案”后生效。</p>}<form onChange={()=>{configEdited.current=true;setDraftChanged(true);}} onSubmit={event=>{event.preventDefault();void build();}}><div className="form-grid">
        <label>剩余天数<input required type="number" min="1" max="60" value={config.days} onChange={e=>setConfig({...config,days:+e.target.value})}/></label>
        <label>目标分数<input required type="number" min="1" max={config.total_score} value={config.target_score} onChange={e=>setConfig({...config,target_score:+e.target.value})}/></label>
        <label>考试总分<input required type="number" min="1" max="1000" value={config.total_score} onChange={e=>setConfig({...config,total_score:+e.target.value})}/></label>
        <label>当前基础<select value={config.foundation} onChange={e=>setConfig({...config,foundation:e.target.value})}><option value="weak">基础薄弱</option><option value="basic">有一些基础</option><option value="good">基础较好</option></select></label>
        <label>练习范围<select value={config.types.length===2?'focused':'all'} onChange={e=>setConfig({...config,types:e.target.value==='focused'?['short','calculation']:[]})}><option value="all">全部题型</option><option value="focused">简答题和计算题</option></select></label>
      </div><button className="primary" disabled={busy||loading}>{busy?'正在根据资料计算…':'生成 / 调整速通方案'}</button></form></>}
      {loading&&<p role="status">正在读取已保存的速通方案…</p>}{(busy||loading)&&<progress aria-label="速通方案处理进度"/>}{loadError&&<p className="notice" role="alert">速通方案读取失败：{loadError}<button onClick={()=>{setLoading(!report);setLoadAttempt(value=>value+1);}}>重新读取方案</button></p>}{error&&<p role="alert" className="notice">{error}</p>}
    </section>
    {!loading&&!payload&&<StudyEmpty title={docs.length?'准备你的第一份复习方案':'先准备课程资料'} description={docs.length?'确认资料中的题目后，按剩余天数和目标整理重点。方案保存后可继续练习与安排计划。':'上传试卷、课件或老师重点，完成整理后再生成有来源的复习方案。'} actionLabel="前往课程资料" onAction={()=>onNavigate('documents')}/>}
    {payload&&<>
      <div className="sprint-nav" role="tablist" aria-label="速通功能">{[['ranking','考点榜单'],['practice','专项练习'],['plan','冲刺计划'],['backtest','历史回测']].map(([key,label])=><button key={key} id={'sprint-tab-'+key} role="tab" aria-selected={view===key} aria-controls="sprint-active-view" onClick={()=>navigate(key)}>{label}</button>)}</div>
      {report?.stale&&<p role="status" className="notice">资料或学习情况已更新，请重新生成。<button disabled={busy} onClick={()=>void build()}>更新方案</button></p>}
      <section id="sprint-active-view" role="tabpanel" aria-labelledby={'sprint-tab-'+view} className="panel sprint-view">
        {view==='ranking'&&<><div className="section-head"><div><h2>高价值考点榜单</h2><small>{payload.algorithm_version==='sprint-v2'?`${payload.sample_count} 套可用历史卷 · ${payload.distinct_years} 个年份 · ${payload.complete_sample_count} 套完整试卷 · ${payload.scored_sample_count} 套可计分整卷`:`依据包含 ${materialYears.size} 个资料年份 · ${payload.sample_count} 套完整试卷（旧统计）；更新方案后统计可用历史卷`} · 点击考点直接练习</small></div><label>排序方式<select aria-label="排序方式" value={order} onChange={e=>{setOrder(e.target.value);setRankPage(0);}}><option value="unit">按备考单元归并</option><option value="exam">考试价值优先</option><option value="speed">单位时间学习收益优先</option><option value="type">按题型分类 · 解题示例</option></select></label></div>
          {order==='unit'?<StudyUnits key={base} base={base} questions={questions} renderQuestion={questionCard}/>:order==='type'?<QuestionTypeExamples questions={questions} renderQuestion={questionCard}/>:<>{!rows.length&&<p className="empty">暂无有来源的考点，请先上传并提取资料。</p>}
          <div className="sprint-ranking">{visibleRows.map(r=><div className="sprint-rank-row" key={r.knowledge_id}><button className={'sprint-rank '+(focus===r.knowledge_id?'selected':'')} aria-label={'练习：'+r.name} onClick={()=>openPractice(r)}><strong className={'sprint-band band-'+r.band}>{r.band}</strong><span className="grow"><strong>{r.name}</strong><small>{r.basis==='history'?'历史证据':'现有资料试算'} · {r.confidence_label}{r.conflict?' · 资料有冲突':''}</small></span><span>{order==='exam'?'价值':'学习收益'} {(order==='exam'?r.priority:r.speed_priority).toFixed(1)}<small>去练习 →</small></span></button><button className="text sprint-evidence-button" aria-label={r.name+'：查看依据'} onClick={()=>setEvidence(r)}>查看依据</button></div>)}</div>
          {rankPages>1&&<div className="sprint-pagination" aria-label="考点榜单分页"><button disabled={currentRankPage===0} onClick={()=>setRankPage(currentRankPage-1)}>上一页</button><span>{currentRankPage+1} / {rankPages} 页 · {rows.length} 个考点</span><button disabled={currentRankPage+1>=rankPages} onClick={()=>setRankPage(currentRankPage+1)}>下一页</button></div>}
          </>}{payload.source_audit&&<details className="sprint-disclaimer"><summary>资料年份与统计资格（{payload.source_audit.length} 份）</summary>{payload.source_audit.map((source:Row)=><p key={source.document_id}>{source.filename} · {source.year||'年份待核对'} · {source.reason}</p>)}<p>可用历史卷按独立试卷去重；不完整试卷只贡献已识别题目，不估算整卷分值覆盖。</p></details>}<details className="sprint-disclaimer"><summary>统计说明与资料限制</summary><p>{payload.warning}</p><p>S：证据支持的核心；A：重点准备；B：时间充足补充；C：暂缓。资料试算不能当历史命中率。</p></details><small>优先级不是命中率，历史分值覆盖不等于实际得分。</small>
        </>}
        {view==='practice'&&<><div className="section-head"><div><h2 ref={practiceHeading} tabIndex={-1}>{row?row.name+' · 专项练习':'典型原题与速记卡片'}</h2><small>{practice.length} 道相关原题 · 每次专注一道题</small></div><div className="actions"><button onClick={()=>navigate('ranking')}>返回考点榜单</button>{focus&&<button onClick={()=>{setFocus('');setQuestionIndex(0);}}>全部典型题</button>}</div></div>
          {!consented&&<p className="muted">生成新答案与变式需先在课程资料或个人中心开启 AI 处理授权。</p>}
          {q?<><div className="sprint-pagination" aria-label="练习题分页"><button disabled={currentQuestion===0} onClick={()=>setQuestionIndex(currentQuestion-1)}>上一题</button><span>第 {currentQuestion+1} / {practice.length} 题</span><button disabled={currentQuestion+1>=practice.length} onClick={()=>setQuestionIndex(currentQuestion+1)}>下一题</button></div>{questionCard(q)}</>:<div className="empty"><p>{row?`${row.name} 暂无已提取可用的原题，请先补齐资料或完成提取。`:'暂无可引用的典型题，请先上传并提取课程资料。'}</p><button onClick={()=>onNavigate('documents')}>前往课程资料</button></div>}
        </>}
        {view==='plan'&&<><div className="section-head"><h2>冲刺计划 · 已完成 {completed} / {payload.tasks.length}</h2>{planDays.length>0&&<label>查看日期<select aria-label="计划日期" value={currentDay} onChange={e=>{setPlanDay(+e.target.value);setTaskPage(0);}}>{planDays.map(day=><option key={day} value={day}>第 {day} 天</option>)}</select></label>}</div>
          <p className="muted">每个考点集中展示，展开可分别完成学习阶段。顶部进度按阶段统计，完成状态会保存。</p>
          {!payload.tasks.length&&<p>当前暂无可安排的完整学习单元。可先补齐资料，或调整剩余天数和目标。</p>}
          <SprintPlanUnits units={dayUnits.slice(currentTaskPage*8,currentTaskPage*8+8)} busy={busy} onToggle={task=>void toggle(task)} onPractice={unit=>{const point=rows.find(r=>r.knowledge_id===unit.knowledge_id);if(point)openPractice(point);}}/>
          {taskPages>1&&<div className="sprint-pagination" aria-label="计划任务分页"><button disabled={currentTaskPage===0} onClick={()=>setTaskPage(currentTaskPage-1)}>上一页</button><span>{currentTaskPage+1} / {taskPages} 页</span><button disabled={currentTaskPage+1>=taskPages} onClick={()=>setTaskPage(currentTaskPage+1)}>下一页</button></div>}
          <details><summary>历史覆盖与计划依据</summary><p>预计总用时 {payload.scheduled_minutes} 分钟；每天安排仅作参考，可按进度调整。</p><p>历史分值覆盖：{payload.coverage_ratio==null?'资料不足，暂不估分':`${(payload.coverage_ratio*100).toFixed(1)}%`}</p><p>同一道历史题只计一次，覆盖不等于已经掌握或实际得分。</p><p>{payload.cost_notice}</p></details>
        </>}
        {view==='backtest'&&<><h2>历史试卷回测</h2>{historyOptions&&<details className="history-eligibility"><summary>已检查 {historyOptions.sources.length} 份资料 · {historyOptions.sources.filter((s:Row)=>s.eligible).length} 份可用于题目回测</summary><p>完整试卷不足也可评估已识别题目；真实分值覆盖仍要求完整且分值齐全。独立检查文件名、完整正文与页边日期。学年按结束年保守分组，不把入学年级当考试年份；来源冲突时单独提示。</p>{historyOptions.sources.map((source:Row)=><p key={source.document_id}>{source.filename} · {source.year||'年份未知'} · {source.reason}{source.date_basis.quote?`（${source.date_basis.source==='filename'?'文件名':source.date_basis.source?.startsWith('edge_ocr')?'边缘 OCR':source.date_basis.source?.startsWith('edge_text')?'边缘文字':'正文'}依据：${source.date_basis.quote}）`:source.date_basis.kind==='manual_year'?'（用户指定年份）':''}</p>)}</details>}<p className="muted">训练只用截止年份及以前资料，再用留出年份验证。无日期资料和个人后验记录不参与训练。</p><div className="form-grid"><label>训练截止年份<input type="number" value={split.cutoff} onChange={e=>changeSplit('cutoff',+e.target.value)}/></label><label>验证年份<input type="number" value={split.holdout_year} onChange={e=>changeSplit('holdout_year',+e.target.value)}/></label></div><button disabled={busy} onClick={()=>void replay()}>运行历史回测</button>{test&&<div role="status"><p>训练 {test.training_papers} 套 · 验证 {test.holdout_papers} 套 · {test.unstable?'样本不足，结果不稳定':'历史样本评估'}</p>{Object.entries({top_k_hit_rate:'Top-K 考点命中比例',recall_at_k:'考点覆盖 Recall@K',ndcg_at_k:'考点排序 NDCG@K',question_coverage:'已识别题目知识点覆盖',score_weighted_coverage:'按分值覆盖',type_precision:'历史题型识别精度'}).map(([key,label])=><p key={key}>{label}：{test[key]==null?'暂无有效样本':`${(test[key]*100).toFixed(1)}%`}</p>)}<p>{test.warning}</p></div>}</>}
      </section>
    </>}
    {evidence&&<dialog ref={dialog} className="modal large sprint-evidence" aria-label="考点证据" onCancel={()=>setEvidence(null)}><div className="section-head"><h2>{evidence.name} · 计算与来源</h2><button onClick={closeEvidence} aria-label="关闭考点证据">关闭</button></div><p>{evidence.reason}</p><p>掌握程度：{evidence.mastery==null?'尚未练习，不假定已掌握':`${(evidence.mastery*100).toFixed(0)}%（练习估计）`} · {evidence.attempts} 次练习</p><div className="tags">{Object.entries(evidence.metrics).map(([key,value])=><span className="tag" key={key}>{metrics[key]}：{value==null?'暂无':`${(Number(value)*100).toFixed(1)}%`}</span>)}</div><p>题型轨迹：{Object.entries(evidence.trajectory).map(([year,items])=>`${year}：${(items as string[]).map(t=>types[t]).join('、')}`).join(' → ')||'年份资料不足'}</p>{evidence.repeat_year_groups.length>0&&<p>完全相同题干与选项跨年出现：{evidence.repeat_year_groups.map((years:number[])=>years.join('、')).join('；')}</p>}{evidence.evidence.map((e:Row,i:number)=><details key={i}><summary>{e.filename} · {e.year||'年份未知'} · 第 {e.source.page} 页 · {e.score==null?'分值未标注':`${e.score} 分`}</summary><p>{e.fact==='confirmed_history'?'已验证历史试题':e.fact==='teacher_source'?'资料来源标记为教师':'资料信息，来源身份未独立核验'}</p><MathText>{e.stem}</MathText><details><summary>查看原文引用</summary><SourceQuote quote={e.source.quote} pageText={docs.find(d=>d.id===e.document_id)?.pages.find((p:Row)=>p.page===e.source.page)?.text}/></details><small>上传来源 {e.uploads.length} 份，统计一次。</small></details>)}<details><summary>计算规则与时间估算</summary><p>{payload?.formula}</p><p>{evidence.cost_basis}</p><p>{payload?.cost_notice}</p></details></dialog>}
  </div>;
}
