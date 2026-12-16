import {useEffect,useState} from 'react';
import {ArrowRight, BookOpen, Search, GraduationCap} from 'lucide-react';
import {api,type Row} from './api';

/** Browse authorized catalogue rows. onJoin opens or joins a selected server row; onCreate opens creation, busy gates actions and joinedOnly filters server membership. Returns paginated search with stale-response suppression. */
export default function CampusCourses({catalogue,joinedOnly,busy,onJoin,onCreate}:{catalogue:Row[],joinedOnly:boolean,busy:boolean,onJoin:(course:Row)=>void,onCreate:()=>void}){
  const [query,setQuery]=useState(''),[semester,setSemester]=useState('');
  const [remote,setRemote]=useState<Row[]|null>(null),[page,setPage]=useState(0),[loading,setLoading]=useState(false),[error,setError]=useState('');
  useEffect(()=>{let live=true;setLoading(true);setRemote(null);setError('');const timer=setTimeout(()=>{
    const params=new URLSearchParams({q:query.trim(),semester,joined_only:String(joinedOnly),offset:String(page*25),limit:'26'});
    api('/shared-courses?'+params).then(rows=>{if(live)setRemote(rows);}).catch(e=>{if(live)setError(e.message);}).finally(()=>{if(live)setLoading(false);});
  },250);return()=>{live=false;clearTimeout(timer);};},[query,semester,joinedOnly,page,catalogue]);
  const source=joinedOnly?catalogue.filter(c=>c.joined):catalogue;
  const rows=remote?remote.slice(0,25):source.filter(c=>(!semester||c.semester===semester)&&[c.name,c.course_code,c.teacher,c.major].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  return <section className="campus-browser">
    <div className="section-head"><div><h2>{joinedOnly?'已加入课程':'发现本校课程'}</h2><p className="muted">{joinedOnly?'从课程进入资料、讨论和考点分析。':'找到对应的教师和学期，加入后即可查看课程资料。'}</p></div><button onClick={onCreate}>找不到课程？创建课程</button></div>
    <div className="campus-searchbar"><label className="campus-search"><Search size={19}/><input aria-label="搜索课程" placeholder="搜索课程名称、编号、教师或专业" value={query} onChange={e=>{setQuery(e.target.value);setPage(0);}}/></label><select aria-label="筛选课程学期" value={semester} onChange={e=>{setSemester(e.target.value);setPage(0);}}><option value="">全部学期</option>{[...new Set(source.map(c=>c.semester).filter(Boolean))].map(s=><option key={s} value={s}>{s}</option>)}</select></div>
    <p className="campus-result-count">本页显示 {rows.length} 门课程{(query||semester)&&<button className="text" onClick={()=>{setQuery('');setSemester('');setPage(0);}}>清除筛选</button>}</p>
    {loading&&<p role="status">正在搜索本校课程…</p>}{error&&<p role="alert">{error}</p>}<div className="campus-course-grid">{rows.map(c=><article className="campus-course-card" key={c.id}><div className="campus-card-top"><span className="campus-course-icon"><BookOpen size={23}/></span>{c.joined&&<span className="pill green">已加入</span>}</div><h3>{c.name}</h3><p>{c.course_code||'课程编号未提供'} · {c.major||'专业未提供'}</p><dl><div><dt>授课教师</dt><dd>{c.teacher||'教师未提供'}</dd></div><div><dt>开课学期</dt><dd>{c.semester||'学期未提供'}</dd></div></dl><button className={c.joined?'campus-open':'primary'} disabled={busy} onClick={()=>onJoin(c)}>{c.joined?'查看课程资料':'加入课程'}<ArrowRight size={16}/></button></article>)}</div>
    <div className="actions"><button disabled={!page||loading} onClick={()=>setPage(page-1)}>上一页课程</button><span>第 {page+1} 页</span><button disabled={loading||!remote||remote.length<=25} onClick={()=>setPage(page+1)}>下一页课程</button></div>
    {!rows.length&&!loading&&!error&&<div className="panel campus-empty"><GraduationCap size={36}/><h3>{query||semester?'没有找到匹配课程':joinedOnly?'还没有加入课程':'本校还没有课程'}</h3><p>{query||semester?'试试课程简称、教师姓名，或清除筛选。':joinedOnly?'到“发现课程”找到自己的教学班，再查看共享资料。':'你可以创建第一个课程，邀请同学一起整理资料。'}</p></div>}
  </section>;
}
