import {useEffect,useState} from 'react';
import {api,type Row} from './api';

/** Search verified campus by draft query before creation; onSelect receives a real candidate for explicit joining. Returns suggestions without merging course identities. */
export default function CourseDuplicateSuggestions({query,onSelect}:{query:string,onSelect:(row:Row)=>void}){
  const [rows,setRows]=useState<Row[]>([]),[error,setError]=useState('');
  useEffect(()=>{let live=true;setRows([]);setError('');if(!query.trim())return;const timer=setTimeout(()=>{
    api('/shared-courses?'+new URLSearchParams({q:query.trim(),limit:'5'})).then(data=>{if(live)setRows(data);}).catch(()=>{if(live)setError('暂时无法查找相似课程，提交时仍会检查完全重复的课程。');});
  },250);return()=>{live=false;clearTimeout(timer);};},[query]);
  return <div aria-label="相似课程建议">{error&&<p role="status">{error}</p>}{rows.length>0&&<><p>这些课程可能已存在，请先核对教师、专业和学期：</p>{rows.map(row=><div className="path-row" key={row.id}><span>{row.name} · {row.teacher} · {row.major} · {row.semester}</span><button type="button" onClick={()=>onSelect(row)}>{row.joined?'查看已有课程':'加入已有课程'}</button></div>)}</>}</div>;
}
