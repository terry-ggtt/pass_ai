import MathText from './MathText';
import {type Row} from './api';
import QuestionFigures from './QuestionFigures';

/** Render content's full source question tree; path labels actual subquestions; context carries parent math notation without treating omitted scores as zero. */
export default function QuestionContent({content,path=[],context=''}:{content:Row,path?:number[],context?:string}){
  return <div className={path.length?'question-subquestion':'question-content'}>
    {content.materials?.map((material:Row,i:number)=><section key={i} aria-label="共享材料"><small>共享材料 {i+1}{material.complete===false?' · 待补全':''}</small><MathText>{material.text}</MathText><QuestionFigures figures={material.figures}/>{material.sources?.length>0&&<small>来源页：{[...new Set(material.sources.map((s:Row)=>s.page))].join('、')}</small>}</section>)}
    {path.length>0&&<small>第 {path.join('.')} 小问{content.score==null?' · 原卷未明确分配子题分值':` · ${content.score} 分`}</small>}
    <MathText context={context} className={path.length?'subquestion-stem':'question-stem'}>{content.stem}</MathText>
    <QuestionFigures figures={content.figures}/>
    {Object.entries(content.options||{}).map(([label,text])=><div className="question-option" key={label}>{label}. <MathText>{String(text)}</MathText><QuestionFigures figures={content.figures} option={label}/></div>)}
    {content.children?.map((child:Row,index:number)=><QuestionContent key={index} content={child} path={[...path,index+1]} context={context+'\n'+content.stem}/>)}
  </div>;
}
