import {useState} from 'react';
import {type Row} from './api';
import './figures.css';

/** Display server-derived figures filtered by option; failed loads remain visible and never substitute invented content. */
export default function QuestionFigures({figures=[],option=''}:{figures?:Row[],option?:string}){
  return <>{figures.filter(f=>(f.option||'')===option).map((figure,index)=><Figure key={`${index}:${figure.preview}`} figure={figure}/>)}</>;
}

/** Render figure with a keyboard-accessible full-size disclosure; figure.preview must be a derived local source URL or SVG data URI. */
function Figure({figure}:{figure:Row}){
  const [failed,setFailed]=useState(false);
  const src=typeof figure.preview==='string'&&(/^(\/api\/v1\/figures\/source\/|data:image\/svg\+xml;base64,)/).test(figure.preview)?figure.preview:'';
  return <figure className="question-figure">
    {!src||failed?<p role="status">题图暂不可用，请对照原件补全后作答。</p>:<details><summary aria-label="查看题图，展开可放大"><img src={src} alt={figure.caption||'题目配图'} loading="lazy" onError={()=>setFailed(true)}/><span>点击展开原图</span></summary><div className="figure-expanded"><img src={src} alt={(figure.caption||'题目配图')+'（放大）'} loading="lazy"/></div></details>}
    {figure.caption&&<figcaption>{figure.caption}</figcaption>}
  </figure>;
}
