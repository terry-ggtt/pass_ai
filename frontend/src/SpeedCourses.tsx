import {StudyEmpty} from './StudyJourney';
import {useEffect,useRef,useState} from 'react';
import {api,type Row} from './api';
import CourseText from './CourseText';
import {MessageCircle,PanelRightClose,Send,BookOpen} from 'lucide-react';
import './speed-courses.css';

const sections:Record<string,string>={concept:'先把概念讲明白',essentials:'必须知道的概念和公式',recognition:'看到题目怎么认',method:'按步骤做题',worked_example:'带你做一道例题',pitfalls:'容易错在哪里',self_check:'怎样检查答案',practice:'自己试一题'};

/** Source-bound course reader and collapsible tutor.
 * @param base Owned course API prefix for persisted jobs and tutoring requests.
 * @param docs Owned document metadata available for selecting course evidence.
 * @param onNavigate Optional callback for opening the prerequisite document module.
 * @returns Course reader and contextual chat; errors retain user input without automatic model retries.
 */
export default function SpeedCourses({base,docs,onNavigate}:{base:string,docs:Row[],onNavigate?:(tab:string)=>void}){
  const [jobs,setJobs]=useState<Row[]>([]),[selected,setSelected]=useState<string[]>([]),[topic,setTopic]=useState(0),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [chat,setChat]=useState(false),[selection,setSelection]=useState(''),[message,setMessage]=useState(''),[reveal,setReveal]=useState(false),[menu,setMenu]=useState<{x:number,y:number}|null>(null);
  const [toc,setToc]=useState(false);
  const input=useRef<HTMLTextAreaElement>(null),launcher=useRef<HTMLButtonElement>(null),history=useRef<HTMLDivElement>(null),mounted=useRef(true);
  const chatTurn=useRef<{signature:string,id:string}|null>(null);
  const outline=jobs.find(j=>j.kind==='speed_outline'&&j.state==='succeeded'&&!j.stale);
  const topics=outline?.result.content.topics||[];
  const lesson=jobs.find(j=>j.kind==='speed_lesson'&&j.parent_id===outline?.id&&j.topic_index===topic&&j.state==='succeeded'&&!j.stale);
  const pending=jobs.some(j=>['queued','running'].includes(j.state));
  const conversation=jobs.filter(j=>j.kind==='speed_chat'&&j.parent_id===lesson?.id&&!j.stale).slice().reverse();
  /** Refresh persisted jobs; only update a still-mounted course view. */
  async function refresh(){try{const rows=await api(base+'/speed-courses');if(mounted.current)setJobs(rows);}catch(e){if(mounted.current)setError((e as Error).message);}}
  useEffect(()=>{mounted.current=true;void refresh();const timer=setInterval(()=>void refresh(),4000);return()=>{mounted.current=false;clearInterval(timer);};},[base]);
  useEffect(()=>{setChat(false);setSelection('');setMessage('');setReveal(false);setMenu(null);},[lesson?.id,topic]);
  useEffect(()=>{if(chat)input.current?.focus();},[chat]);
  useEffect(()=>{history.current?.scrollTo({top:history.current.scrollHeight});},[chat,conversation.length,conversation.map(j=>j.state).join(',')]);
  /** Submit an action and refresh durable state, retaining input on failure.
   * @param payload Outline, lesson or chat command; chat receives a retry-stable turn ID.
   * @returns Promise settled after refresh; errors appear in UI, with no silent model retry.
   */
  async function submit(payload:Row){if(busy)return;if(payload.action==='chat'){const signature=JSON.stringify(payload);if(chatTurn.current?.signature!==signature)chatTurn.current={signature,id:crypto.randomUUID()};payload={...payload,turn_id:chatTurn.current.id};}setBusy(true);setError('');try{await api(base+'/speed-courses',payload);await refresh();if(payload.action==='chat'){setMessage('');chatTurn.current=null;}}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
  /** Send on Enter; preserve Shift+Enter and Chinese IME confirmation. @param event Textarea key event. @returns Nothing; may submit one nonempty chat turn. */
  function chatKey(event:React.KeyboardEvent<HTMLTextAreaElement>){if(event.key!=='Enter'||event.shiftKey||event.nativeEvent.isComposing||event.keyCode===229)return;event.preventDefault();if(!busy&&!pending&&message.trim()&&lesson)void submit({action:'chat',parent_id:lesson.id,selection,message,reveal_answer:reveal});}
  /** Open contextual tutoring for current selection; no model request occurs until send. */
  function ask(){setMenu(null);setChat(true);}
  /** Collapse tutoring without clearing the draft/history; restore keyboard focus. */
  function collapse(){setChat(false);launcher.current?.focus();}
  /** Open tutoring with selected course text, retaining the previous context if none is selected. */
  function openChat(){const selectedText=window.getSelection();const text=selectedText?.anchorNode?.parentElement?.closest('.speed-course-layout article')?selectedText.toString().trim():'';if(text)setSelection(text.slice(0,3000));ask();}
  /** Show an anchored menu for selected text or the clicked learning block; native menu remains elsewhere. */
  function context(event:React.MouseEvent<HTMLElement>){const block=(event.target as HTMLElement).closest('[data-lesson-block]');if(!block)return;event.preventDefault();setSelection((window.getSelection()?.toString()||block.textContent||'').slice(0,3000));setMenu({x:Math.min(event.clientX,window.innerWidth-210),y:Math.min(event.clientY,window.innerHeight-100)});}
  return <section className={'speed-courses'+(chat?' chat-expanded':'')}>
    <div className="speed-course-intro"><span className="eyebrow">LEARN · UNDERSTAND · PRACTICE</span><h2>AI 速通课程</h2><p>先讲懂概念，再教会方法。根据你确认的资料组织重点，不把掌握要求当作必考预测。</p></div>
    {!docs.some(d=>d.confirmed)&&!outline&&<StudyEmpty title="先准备学习依据" description="上传并核对课程资料，再根据自己的资料生成概念、方法与例题。" actionLabel="前往课程资料" onAction={onNavigate?()=>onNavigate('documents'):undefined}/>}
    {outline&&<div className="course-generation-summary"><BookOpen size={18}/><span>共 {topics.length} 节 · 已生成 {topics.filter((_:Row,i:number)=>jobs.some(j=>j.kind==='speed_lesson'&&j.parent_id===outline.id&&j.topic_index===i&&j.state==='succeeded'&&!j.stale)).length} 节</span><small>按需继续，生成进度不等于掌握程度</small></div>}
    {(docs.some(d=>d.confirmed)||outline)&&<details className="course-evidence-picker" open={!outline}><summary>选择课程依据</summary>{docs.filter(d=>d.confirmed).map(d=><label className="check" key={d.id}><input type="checkbox" checked={selected.includes(d.id)} onChange={e=>setSelected(e.target.checked?[...selected,d.id]:selected.filter(id=>id!==d.id))}/>{d.filename}</label>)}
      {!docs.some(d=>d.confirmed)&&<p>请先在“课程资料”中上传并确认正文。旧 Word 可使用“重新识别原件”恢复表格与图片位置。</p>}
      <button disabled={busy||pending||!selected.length} onClick={()=>void submit({action:'outline',document_ids:selected})}>生成学习目录和第一节</button>
    </details>}
    {error&&<p role="alert">{error}</p>}{pending&&<p role="status">正在按节生成：先生成目录和第一节，后续课时在你继续学习时生成。关闭页面后仍可回来查看。</p>}
    {jobs.filter((j,i)=>j.state==='failed'&&!j.stale&&!jobs.slice(0,i).some(n=>n.kind===j.kind&&n.parent_id===j.parent_id&&n.topic_index===j.topic_index)).slice(0,1).map(j=><p role="alert" key={j.id}>上次任务未完成：{j.error}。可重新点击相应生成或发送按钮。</p>)}
    {jobs.some(j=>j.stale)&&<p className="notice">部分旧课程的资料已变化，内容已暂停显示，请重新生成目录。</p>}
    {outline&&<><details className="course-source-note"><summary>课程编排与资料说明</summary><CourseText>{outline.result.content.notice}</CourseText></details><div className="speed-course-layout"><div className="course-toc"><button className="course-toc-toggle" aria-expanded={toc} onClick={()=>setToc(!toc)}><BookOpen size={17}/>课程目录 · {topics.length} 节<span>{toc?'收起':'展开'}</span></button><nav className={toc?'toc-open':''} aria-label="速通课时目录">{topics.map((t:Row,i:number)=><button aria-current={i===topic?'page':undefined} key={i} onClick={()=>{setTopic(i);setToc(false);}}><span className="course-topic-index">{String(i+1).padStart(2,'0')}</span>{t.title}</button>)}</nav></div><article onContextMenu={context}>
      <div className="course-lesson-head"><span className="eyebrow">第 {topic+1} / {topics.length} 节</span><h3>{topics[topic]?.title}</h3><div className="course-goals"><p><strong>学习目标</strong>{topics[topic]?.task}</p><p><strong>掌握要求</strong>{topics[topic]?.requirement||'资料未注明'}</p></div><details><summary>为什么学习这一节</summary><CourseText>{topics[topic]?.why_priority}</CourseText></details></div>
      {topics[topic]?.missing?.length>0&&<p className="notice">待补资料：{topics[topic].missing.join('；')}</p>}
      {!lesson?<button disabled={busy||pending} onClick={()=>void submit({action:'lesson',parent_id:outline.id,topic_index:topic})}>开始学习这一节</button>:<>
        <p className="notice">{lesson.result.notice}</p>
        {Object.entries(sections).map(([key,title],i)=><section key={key} data-lesson-block={key}><h4><span>{String(i+1).padStart(2,'0')}</span>{title}</h4><CourseText layout={key==='worked_example'||key==='practice'?'example':key==='method'?'steps':key==='concept'?'concept':key==='essentials'?'essentials':key==='recognition'?'recognition':'prose'}>{lesson.result.content[key]}</CourseText></section>)}
        <details><summary>需要一点提示</summary><CourseText>{lesson.result.content.hints}</CourseText></details>
        <details><summary>查看完整解答</summary><CourseText layout="solution">{lesson.result.content.solution}</CourseText></details>
        <details><summary>资料依据</summary>{lesson.result.content.citations.map((c:Row,i:number)=>{const s=lesson.result.sources.find((s:Row)=>s.id===c.evidence_id);return <blockquote key={i}><p>{s?.filename} · 逻辑页 {s?.page}</p><CourseText>{c.quote}</CourseText></blockquote>;})}</details>
        {topic+1<topics.length?<button disabled={busy||pending} onClick={()=>{const next=topic+1;setTopic(next);if(!jobs.some(j=>j.kind==='speed_lesson'&&j.parent_id===outline.id&&j.topic_index===next&&j.state==='succeeded'&&!j.stale))void submit({action:'lesson',parent_id:outline.id,topic_index:next});}}>继续学习下一节</button>:<p>已到课程最后一节，可回到目录复习。</p>}
      </>}
    </article></div></>}
    {menu&&<div className="passai-context-menu" role="menu" style={{left:menu.x,top:menu.y}}><button role="menuitem" onClick={ask}>问 PassAI</button><button role="menuitem" onClick={()=>{void navigator.clipboard?.writeText(selection).catch(()=>setError('无法复制，请使用 Ctrl+C'));setMenu(null);}}>复制选中内容</button><button onClick={()=>setMenu(null)}>关闭</button></div>}
    {lesson&&<button ref={launcher} className="passai-chat-launcher" aria-label={chat?'收起问 PassAI':'打开问 PassAI'} aria-expanded={chat} aria-controls="passai-course-chat" onClick={chat?collapse:openChat}><MessageCircle size={20}/><span>问 PassAI</span></button>}
    {chat&&lesson&&<aside id="passai-course-chat" className="passai-chat" aria-label="问 PassAI" onKeyDown={e=>{if(e.key==='Escape'){e.stopPropagation();collapse();}}}>
      <header><div><h3><MessageCircle size={18}/>问 PassAI</h3><small>陪你理解这节课</small></div><button aria-label="关闭侧栏" title="收起侧栏 (Esc)" onClick={collapse}><PanelRightClose size={20}/></button></header>
      <div className="passai-chat-topic">当前课时 · {topics[topic]?.title}</div>
      <div ref={history} className="passai-chat-history" aria-live="polite" role="log" aria-label="对话记录">
        {!conversation.length&&<div className="passai-chat-empty"><BookOpen size={28}/><h4>哪里还没理解？</h4><p>可以问概念、推导或解题步骤。选中正文后提问，会带上选中的内容。</p></div>}
        {conversation.map(j=><section key={j.id}><div className="passai-user-message"><small>你</small><p>{j.message}</p></div><div className="passai-assistant-message"><small>PassAI</small>{j.state==='succeeded'?<CourseText>{j.result.content.answer}</CourseText>:<p role={j.state==='failed'?'alert':'status'}>{j.state==='failed'?j.error:'正在思考…'}</p>}</div></section>)}
      </div>
      <div className="passai-chat-compose">
        {selection&&<div className="passai-chat-context"><div><small>引用课程内容</small><button aria-label="移除引用" onClick={()=>setSelection('')}>×</button></div><blockquote><CourseText>{selection.slice(0,500)}</CourseText></blockquote></div>}
        <div className="passai-chat-suggestions">{['再简单一点','这一步为什么这样做？','怎样检查是否做对？'].map(q=><button key={q} onClick={()=>{setMessage(q);input.current?.focus();}}>{q}</button>)}</div>
        <label className="passai-chat-input">你的问题<textarea ref={input} placeholder="向 PassAI 提问…" maxLength={2000} value={message} onKeyDown={chatKey} onChange={e=>setMessage(e.target.value)}/></label><small className="passai-key-hint">Enter 发送 · Shift+Enter 换行</small>
        <div className="passai-chat-send"><label className="check"><input type="checkbox" checked={reveal} onChange={e=>setReveal(e.target.checked)}/>允许讲完整答案</label><button className="primary" aria-label="发送给 PassAI" disabled={busy||pending||!message.trim()} onClick={()=>void submit({action:'chat',parent_id:lesson.id,selection,message,reveal_answer:reveal})}><Send size={16}/>发送</button></div>
        {error&&<p className="error" role="alert">{error}</p>}
      </div>
    </aside>}
  </section>;
}

