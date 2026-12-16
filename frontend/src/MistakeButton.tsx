import {useRef,useState} from 'react';
import {api} from './api';

/** Toggle owned questionId membership from included; base selects course and onChanged reloads persisted collection after success. */
export default function MistakeButton({base,questionId,included,onChanged}:{base:string,questionId:string,included:boolean,onChanged:()=>Promise<void>}){
  const lock=useRef(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  /** Persist the explicit inverse membership once; retain old label on failure and prevent duplicate clicks while syncing. */
  async function toggle(){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{await api(base+'/mistakes/'+questionId,{enabled:!included},'PUT');await onChanged();}catch(e){setError((e as Error).message);}finally{setBusy(false);lock.current=false;}}
  return <div><button aria-pressed={included} disabled={busy} onClick={()=>void toggle()}>{busy?'正在更新错题库…':included?'取消加入错题库':'加入错题库'}</button>{error&&<p role="alert" className="notice">{error}</p>}</div>;
}
