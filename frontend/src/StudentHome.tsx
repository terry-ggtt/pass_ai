import {useState} from 'react';
import {ArrowRight,BookOpen,Search,Plus,MoreHorizontal} from 'lucide-react';
import {type Row} from './api';
import {readPosition} from './navigation';
import {StudyEmpty} from './StudyJourney';

/** Display searchable owned courses and a user-scoped last-course shortcut. user/courses are authenticated data; busy gates mutations; onSelect/onCreate/onDemo/onDismiss/onDelete retain existing course actions and optional onResume restores the validated module. Returns a learning home without inferred mastery. */
export default function StudentHome({user,courses,busy,onSelect,onCreate,onDemo,onDismiss,onDelete,onResume}:{user:Row,courses:Row[],busy:boolean,onSelect:(id:string)=>void,onCreate:()=>void,onDemo:()=>void,onDismiss:()=>void,onDelete:(course:Row)=>void,onResume?:(id:string)=>void}){
  const [query,setQuery]=useState('');
  const saved=readPosition(user.id),recent=courses.find(c=>c.id===saved.courseId);
  const visible=courses.filter(c=>[c.name,c.teacher,c.school,c.semester].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  return <><div className="page-title"><div><h1>{user.display_name?user.display_name+'，':'你好，'}今天准备学什么？</h1></div><button className="primary" onClick={onCreate}><Plus size={17}/>添加课程</button></div>
    {recent&&<section className="continue-learning"><span className="continue-icon"><BookOpen size={28}/></span><div><span className="eyebrow">继续这门课程</span><h2>{recent.name}</h2><p>{[recent.semester,recent.teacher].filter(Boolean).join(' · ')||'你的私人备考空间'}</p></div><button className="primary" onClick={()=>(onResume||onSelect)(recent.id)}>继续学习<ArrowRight size={16}/></button></section>}
    {courses.length>0&&<div className="home-course-toolbar"><h2>我的课程 <span>{courses.length}</span></h2><label className="document-search"><Search size={18}/><input aria-label="搜索我的课程" placeholder="搜索课程、教师或学期" value={query} onChange={e=>setQuery(e.target.value)}/></label></div>}
    {courses.length?<section className="course-grid" aria-label="我的课程">{visible.map(course=><article className="course-tile-wrap" key={course.id}><button className="course-tile" onClick={()=>onSelect(course.id)}><span className="course-tile-icon"><BookOpen size={22}/></span><span className="eyebrow">{course.semester||'私人备考空间'}</span><h2>{course.name}</h2><p>{[course.school,course.teacher].filter(Boolean).join(' · ')||'课程资料与学习记录仅你可见'}</p><span>进入课程 <ArrowRight size={15}/></span></button><details className="course-tile-menu"><summary aria-label={'管理课程：'+course.name}><MoreHorizontal size={19}/></summary><button className="danger course-remove" disabled={busy} aria-label={'删除课程：'+course.name} onClick={()=>onDelete(course)}>删除课程</button></details></article>)}<button className="course-tile add-course-tile" onClick={onCreate}><Plus size={24}/><h2>添加一门课程</h2><p>为下一门课建立独立的学习空间</p><span>创建课程 →</span></button></section>:<StudyEmpty title="从第一门课程开始" description="创建课程、上传一份资料，再逐步理解重点、练习和复盘。" actionLabel="创建第一门课程" onAction={onCreate}/>}
    {courses.length>0&&!visible.length&&<StudyEmpty title="没有找到这门课程" description="试试其他名称、教师或学期。" actionLabel="清除搜索" onAction={()=>setQuery('')}/>}
    <div className="home-help"><button className="text" disabled={busy} onClick={onDemo}>{user.preferences?.onboarding_done?'体验示例课程':'用示例课程体验'}</button><details className="first-guide"><summary>使用指南</summary><p>创建课程 → 上传资料 → 学习与练习 → 模拟检验。</p><small>示例课程为项目自编资料，非真实历年试卷。</small>{!user.preferences?.onboarding_done&&<button className="text" disabled={busy} onClick={onDismiss}>我知道了</button>}</details></div>
  </>;
}
