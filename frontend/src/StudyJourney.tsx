import {ArrowRight, BookOpen} from 'lucide-react';
import type {Row} from './api';

export const moduleDescriptions:Record<string,string>={overview:'查看准备情况，找到今天最值得做的下一步。',documents:'上传、查找和核对资料，为学习与练习准备可靠依据。','speed-courses':'围绕课程资料，把概念、方法和例题逐节讲清楚。',sprint:'从有来源的考点出发，安排复习并练习典型题。',mistakes:'把做错和想再练的题放在一起，反复理解薄弱环节。',exams:'按原卷结构准备模拟题，在限时作答中检验理解。',settings:'维护课程信息，管理这门课的资料与学习空间。'};

/** Show real course readiness from docs/questions; onNavigate opens an existing module without generating paid content. Returns one actionable next step and factual readiness counts. */
export default function StudyJourney({docs,questions,onNavigate}:{docs:Row[],questions:Row[],onNavigate:(tab:string)=>void}){
  const ready=docs.filter(d=>d.confirmed).length,usable=questions.filter(q=>q.confirmed&&!q.content._source_stale).length;
  const next=!docs.length?{tab:'documents',title:'先放入一份课程资料',body:'试卷、课件或课堂笔记都可以，上传后再逐步整理。',action:'上传第一份资料'}:!ready?{tab:'documents',title:'资料已上传，接着核对整理结果',body:'查看处理进度与预览，确认可用内容后再开始学习。',action:'查看课程资料'}:!usable?{tab:'speed-courses',title:'从资料开始，把重点讲明白',body:'选择已确认的资料，按需生成课程目录与第一节。',action:'前往 AI 速通课程'}:{tab:'sprint',title:'资料已就绪，开始重点练习',body:'查看考点依据、练习典型原题，再用错题和模拟考试复盘。',action:'进入考试速通'};
  return <section className="study-journey"><div className="journey-main"><div><span className="eyebrow">接下来的一步</span><h2>{next.title}</h2><p>{next.body}</p><button className="primary" onClick={()=>onNavigate(next.tab)}>{next.action}<ArrowRight size={17}/></button></div><div className="journey-readiness"><span>你的课程准备情况</span><strong>{ready}<small> / {docs.length} 份资料已确认</small></strong><progress aria-label="资料确认进度" value={ready} max={Math.max(1,docs.length)}/><small>{usable} 道已确认题目</small></div></div></section>;
}

/** Provide an actionable empty state. title/description explain current state; actionLabel/onAction are an optional existing navigation action. Returns no automatic network work. */
export function StudyEmpty({title,description,actionLabel,onAction}:{title:string,description:string,actionLabel?:string,onAction?:()=>void}){
  return <div className="study-empty"><span className="study-empty-icon"><BookOpen size={26}/></span><h3>{title}</h3><p>{description}</p>{actionLabel&&onAction&&<button className="primary" onClick={onAction}>{actionLabel}<ArrowRight size={16}/></button>}</div>;
}
