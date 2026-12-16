import {type Row} from './api';
import StudyUnits from './StudyUnits';

/** Select formal row or its explicitly labeled material estimate for the evidence dialog; input row retains separate historical statistics. */
export function displayRow(row:Row):Row{
  return row.score==null&&row.estimate?{...row,...row.estimate,trajectory:{},signals:[]}:row;
}

/** Render parallel historical/material scores from rows and send the chosen evidence to onEvidence without mixing their facts. */
export default function AnalysisResults({rows,onEvidence,base}:{rows:Row[],onEvidence:(row:Row)=>void,base?:string}){
  return <section className="panel">{base&&<StudyUnits key={base} base={base}/>}<details open={!base}><summary>查看细分考点分数与依据（原始统计）</summary><table><thead><tr><th>知识点</th><th>优先级分数</th><th>指标覆盖</th><th>建议</th><th>证据</th></tr></thead><tbody>{rows.map(row=>{
    const shown=displayRow(row),trial=shown.basis==='available_materials';
    return <tr key={row.knowledge_id}><td><strong>{row.name}</strong></td><td><div className="score-cell"><div className="bar"><i style={{width:`${shown.score||0}%`}}/></div>{shown.score?.toFixed(1)??'—'}</div>{trial&&<small className="muted">现有资料试算 · 非历史考频</small>}{!trial&&row.estimate?.score!=null&&<small className="muted">资料试算 {row.estimate.score.toFixed(1)}</small>}</td><td>{Math.round(shown.coverage*100)}%</td><td>{shown.priority}</td><td><button onClick={()=>onEvidence(shown)}>查看依据</button>{!trial&&row.estimate?.evidence?.length>0&&<button onClick={()=>onEvidence({...row,...row.estimate,trajectory:{},signals:[]})}>查看试算</button>}</td></tr>;
  })}</tbody></table></details></section>;
}
