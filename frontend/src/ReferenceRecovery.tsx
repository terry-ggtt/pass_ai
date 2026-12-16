import {useEffect,useState} from 'react';
import {api,type Row} from './api';

/** Show metadata-only reference status for owned base. onRecovered navigates to the returned clean course ID; failures remain visible, no unavailable content is read. */
export default function ReferenceRecovery({base,onRecovered}:{base:string,onRecovered:(id:string)=>Promise<void>}){
  const [refs,setRefs]=useState<Row[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  useEffect(()=>{let live=true;setRefs([]);setError('');api(base+'/material-references').then(rows=>{if(live)setRefs(rows);}).catch(()=>{});return()=>{live=false;};},[base]);
  /** Explicitly rebuild from owned raw files and navigate; retain blocked course and retry the stable server operation on failure. */
  async function recover():Promise<void>{setBusy(true);setError('');try{const result=await api(base+'/recover-owned-originals',{});await onRecovered(result.course_id);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
  const unavailable=refs.filter(ref=>!ref.available);
  if(!unavailable.length)return null;
  return <section className="notice" aria-label="共享引用恢复"><h2>有 {unavailable.length} 份共享资料已失效</h2><p>旧项目已暂停访问。可以从你自己上传的原件新建课程；共享资料、题目、AI 解答和考试记录不复制，旧项目保留。原件仅重新本地解析，AI 提取需另行操作。</p><button disabled={busy} onClick={()=>void recover()}>{busy?'正在恢复…':'从自有原件恢复课程'}</button>{error&&<p role="alert">{error}</p>}</section>;
}
