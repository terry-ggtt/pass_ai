import {useEffect,useId,useState,type KeyboardEvent} from 'react';
import {api,type Row} from './api';

/** Search the official metadata catalogue for value; onChange updates the course's school text without binding identity. */
export function SchoolPicker({value,onChange}:{value:string,onChange:(school:string)=>void}){
  const id=useId(),[open,setOpen]=useState(false),[items,setItems]=useState<Row[]>([]),[active,setActive]=useState(-1),[loading,setLoading]=useState(false),[error,setError]=useState('');
  useEffect(()=>{let current=true;setItems([]);setActive(-1);setError('');if(!value.trim()){setLoading(false);return;}setLoading(true);const timer=setTimeout(()=>{void api('/course-options/schools?q='+encodeURIComponent(value)).then(r=>{if(current)setItems(r.items);}).catch(e=>{if(current)setError(e.message);}).finally(()=>{if(current)setLoading(false);});},180);return()=>{current=false;clearTimeout(timer);};},[value]);
  /** Select name from a catalogue result, notify the parent and close the suggestion list. */
  function select(name:string){onChange(name);setOpen(false);setActive(-1);}
  /** Navigate suggestions with event's arrows, select with Enter, or close with Escape while keeping normal form keyboard behavior. */
  function keydown(event:KeyboardEvent<HTMLInputElement>){if(event.nativeEvent.isComposing)return;if(event.key==='Escape'){event.preventDefault();setOpen(false);}else if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();setOpen(true);setActive(index=>items.length?(index<0?(event.key==='ArrowDown'?0:items.length-1):(index+(event.key==='ArrowDown'?1:-1)+items.length)%items.length):-1);}else if(event.key==='Enter'&&open&&items.length){event.preventDefault();select(items[Math.max(0,active)].name);}}
  return <div className="school-field" onBlur={event=>{if(!event.currentTarget.contains(event.relatedTarget as Node))setOpen(false);}}><label htmlFor={id}>学校</label><div className="school-combobox"><input id={id} role="combobox" aria-autocomplete="list" aria-expanded={open} aria-controls={id+'-options'} aria-activedescendant={open&&active>=0?id+'-'+active:undefined} autoComplete="off" maxLength={120} value={value} placeholder="输入学校名称，如安徽" onFocus={()=>setOpen(true)} onChange={event=>{onChange(event.target.value);setOpen(true);}} onKeyDown={keydown}/>{open&&<div className="school-suggestions"><ul id={id+'-options'} role="listbox" aria-label="学校匹配结果">{items.map((school,index)=><li id={id+'-'+index} key={school.code} role="option" aria-selected={active===index}><button type="button" tabIndex={-1} className={active===index?'selected':''} onMouseDown={event=>event.preventDefault()} onClick={()=>select(school.name)}><strong>{school.name}</strong><small>{school.province} · {school.level}</small></button></li>)}</ul>{loading?<p role="status">正在查找学校…</p>:error?<p role="alert">学校目录暂不可用，请稍后重试。</p>:!items.length&&<p>{value.trim()?'未找到匹配学校，可修改关键词；已有名称可保留。':'输入名称，选择匹配的学校'}</p>}<small className="catalogue-note">教育部普通高校名称目录 · 仅用于课程信息</small></div>}</div></div>;
}

/** Return the suggested semester at date in China time; January belongs to the previous autumn semester. */
export function currentSemester(date=new Date()):string{
  const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit'}).formatToParts(date);
  const year=Number(parts.find(p=>p.type==='year')!.value),month=Number(parts.find(p=>p.type==='month')!.value);
  return `${month===1?year-1:year}${month>=2&&month<=7?'春':'秋'}`;
}

/** Return just the adjacent semesters around now, preserving supplied legacy value as an explicit option. */
export function semesterOptions(value:string):{value:string,label:string}[]{
  const current=currentSemester(),year=Number(current.slice(0,4));
  const terms=current.endsWith('秋')?[`${year+1}春`,current,`${year}春`]:[`${year}秋`,current,`${year-1}秋`];
  const options=terms.map(term=>({value:term,label:term+(term===current?'（当前学期）':'')}));
  if(value&&!options.some(item=>item.value===value))options.unshift({value,label:value+'（已有记录）'});
  return options;
}

/** Suggest complete names for value using local aliases and authorized campus metadata; onChange changes text only, never membership. */
export function CourseNamePicker({value,onChange}:{value:string,onChange:(name:string)=>void}){
  const id=useId(),[result,setResult]=useState<Row>({items:[],shared_courses:[]}),[loading,setLoading]=useState(false),[error,setError]=useState('');
  useEffect(()=>{let current=true;setResult({items:[],shared_courses:[]});setError('');if(!value.trim()){setLoading(false);return;}setLoading(true);const timer=setTimeout(()=>{void api('/course-options/names?q='+encodeURIComponent(value)).then(data=>{if(current)setResult(data);}).catch(()=>{if(current)setError('课程建议暂不可用，可继续填写课程名称。');}).finally(()=>{if(current)setLoading(false);});},180);return()=>{current=false;clearTimeout(timer);};},[value]);
  const options=Array.from(new Set([...result.items.map((r:Row)=>r.name),...result.shared_courses.map((r:Row)=>r.name)])) as string[];
  return <div className="course-name-field"><label htmlFor={id}>课程名称</label><input id={id} required maxLength={120} autoComplete="off" list={id+'-names'} value={value} placeholder="如计网，可选择计算机网络" onChange={event=>onChange(event.target.value)}/><datalist id={id+'-names'}>{options.map(name=><option key={name} value={name}/>)}</datalist>{loading&&<small role="status">正在查找课程名称…</small>}{error&&<small role="status">{error}</small>}{result.items.length>0&&<div className="course-name-choices" aria-label="课程名称建议">{result.items.filter((r:Row)=>r.name!==value).map((r:Row)=><button type="button" key={r.name} onClick={()=>onChange(r.name)}>{r.name}</button>)}</div>}{result.shared_courses.length>0&&<div className="course-match-hints"><small>本校共享课程候选（名称相同也需核对）</small>{result.shared_courses.map((r:Row)=><p key={r.id}><strong>{r.name}</strong><small>编号 {r.course_code||'未提供'} · {r.major||'专业未提供'} · {r.teacher||'教师未提供'} · {r.semester||'学期未提供'}</small></p>)}<small>保存后在“高校与共享资料库”选择对应课程，加入并关联；此处仅补全名称。</small></div>}<small className="muted">可输入简称选择完整名称；不同教师、专业和学期的课程需分别核对。</small></div>;
}
