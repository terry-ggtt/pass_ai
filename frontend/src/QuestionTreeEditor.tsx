import MathText from './MathText';
import {type Row} from './api';
import QuestionFigures from './QuestionFigures';
import {useRef,useState} from 'react';

/** Edit node's materials and descendants through onChange; preserve source metadata and never set verification status. */
export function QuestionTreeEditor({node,onChange}:{node:Row,onChange:(node:Row)=>void}){
  return <>
    <FigureEditor node={node} onChange={onChange}/>
    {(node.materials||[]).map((m:Row,i:number)=><label key={i}>共享材料 {i+1}<textarea required value={m.text} onChange={e=>onChange({...node,materials:node.materials.map((v:Row,j:number)=>j===i?{...v,text:e.target.value}:v)})}/></label>)}
    {(node.children||[]).map((child:Row,i:number)=><fieldset key={i}><legend>小问 {i+1}</legend>
      <label>题干<textarea required value={child.stem} onChange={e=>update(i,{...child,stem:e.target.value})}/></label>
      {Object.entries(child.options||{}).map(([label,value])=><label key={label}>选项 {label}<textarea value={String(value)} onChange={e=>update(i,{...child,options:{...child.options,[label]:e.target.value}})}/></label>)}
      <label>参考答案<textarea required value={child.reference_answer} onChange={e=>update(i,{...child,reference_answer:e.target.value})}/></label>
      <label>分值<input type="number" min="0" step="0.01" value={child.score??''} onChange={e=>update(i,{...child,score:e.target.value===''?null:Number(e.target.value)})}/></label>
      {(child.rubric||[]).map((r:Row,j:number)=><div key={j}><label>评分点<textarea required value={r.point} onChange={e=>update(i,{...child,rubric:child.rubric.map((v:Row,k:number)=>k===j?{...v,point:e.target.value}:v)})}/></label><label>得分<input type="number" min="0" step="0.01" value={r.score} onChange={e=>update(i,{...child,rubric:child.rubric.map((v:Row,k:number)=>k===j?{...v,score:Number(e.target.value)}:v)})}/></label></div>)}
      <QuestionTreeEditor node={child} onChange={next=>update(i,next)}/>
    </fieldset>)}
  </>;
  /** Replace child at index with next; preserve sibling objects and source metadata. */
  function update(index:number,next:Row){
    onChange({...node,children:node.children.map((c:Row,i:number)=>i===index?next:c)});
  }
}

/** Edit node source-crop page, normalized bounds and option binding via onChange; server binds document/revision when saving. */
export function FigureEditor({node,onChange,sourceDocument}:{node:Row,onChange:(node:Row)=>void,sourceDocument?:Row}){
  const figures:Row[]=node.figures||[];
  /** Replace figure at index with patch and invalidate its derived preview; preserve sibling figures. */
  function patch(index:number,change:Row){onChange({...node,figures:figures.map((f,i)=>i===index?{...f,...change,...('spec' in change?{preview:''}:{})}:f)});}
  return <section className="figure-editor" aria-label="题图校对"><strong>题图校对</strong><p className="muted">裁剪坐标按原页宽高比例填写（0～1）。只保留题图及标注，避开答案区；旋转页面使用原始方向坐标。</p>
    {figures.map((f,i)=><fieldset key={i}><legend>配图 {i+1}</legend>{f.origin==='source'&&sourceDocument?<SourceCrop figure={f} document={sourceDocument} onChange={bbox=>patch(i,{bbox})}/>:<QuestionFigures figures={[{...f,option:''}]}/>}<label>图注<input value={f.caption||''} onChange={e=>patch(i,{caption:e.target.value})}/></label>
      {f.origin==='source'&&<div className="figure-fields"><label>来源页<input type="number" min="1" max="300" value={f.page} onChange={e=>patch(i,{page:Number(e.target.value)})}/></label>{['左','上','右','下'].map((name,k)=><label key={name}>{name}<input type="number" min="0" max="1" step="0.01" value={f.bbox[k]} onChange={e=>patch(i,{bbox:f.bbox.map((v:number,j:number)=>j===k?Number(e.target.value):v)})}/></label>)}</div>}
      <label>所属选项（留空为题干图）<input value={f.option||''} maxLength={12} onChange={e=>patch(i,{option:e.target.value})}/></label><button type="button" onClick={()=>onChange({...node,figures:figures.filter((_,j)=>j!==i)})}>移除配图 {i+1}</button></fieldset>)}
    {sourceDocument&&<button type="button" onClick={()=>onChange({...node,figures:[...figures,{origin:'source',page:node.source?.page||1,bbox:[0,0,1,1],caption:'',required:true}]})}>从原件添加配图</button>}
  </section>;
}

/** Let the user drag a normalized crop on document's original page for figure; onChange returns only a nonempty bbox, without saving or calling AI. */
function SourceCrop({figure,document,onChange}:{figure:Row,document:Row,onChange:(bbox:number[])=>void}){
  const start=useRef<number[]|null>(null),[draft,setDraft]=useState<number[]|null>(null);
  const box=draft||figure.bbox;
  const src=`/api/v1/figures/source/${encodeURIComponent(document.id)}/${document.revision}/${figure.page}`;
  /** Convert pointer event coordinates on the displayed page to normalized positions, clamping outside drags. */
  function position(e:React.PointerEvent<HTMLDivElement>){const r=e.currentTarget.getBoundingClientRect();return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))];}
  /** Construct a sorted bounding box from normalized pointer a and b; returns [left,top,right,bottom]. */
  function bounds(a:number[],b:number[]){return [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[0],b[0]),Math.max(a[1],b[1])];}
  return <><p className="muted">在原页上拖动框选题图，也可在下方精确调整范围。</p><div className="source-crop" aria-label="在原页框选题图"
    onPointerDown={e=>{e.preventDefault();start.current=position(e);e.currentTarget.setPointerCapture(e.pointerId);}}
    onPointerMove={e=>{if(start.current)setDraft(bounds(start.current,position(e)));}}
    onPointerCancel={()=>{start.current=null;setDraft(null);}}
    onPointerUp={e=>{if(start.current){const next=bounds(start.current,position(e));start.current=null;setDraft(null);if(next[2]-next[0]>.01&&next[3]-next[1]>.01)onChange(next);}}}>
    <img src={src} alt="原始试卷页，拖动框选配图" draggable={false}/><span className="source-crop-box" style={{left:`${box[0]*100}%`,top:`${box[1]*100}%`,width:`${(box[2]-box[0])*100}%`,height:`${(box[3]-box[1])*100}%`}}/>
  </div></>;
}

/** Render all descendant answers and scoring points for node; parent answer remains displayed by the caller. */
export function ChildAnswers({node}:{node:Row}){
  return <>{node.children?.map((child:Row,i:number)=><section key={i}><h4>小问 {i+1} 参考答案</h4><MathText>{child.reference_answer}</MathText>{child.rubric?.map((r:Row,j:number)=><div key={j}><MathText>{r.point}</MathText><small>{r.score} 分</small></div>)}<ChildAnswers node={child}/></section>)}</>;
}
