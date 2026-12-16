import {useEffect,useState} from 'react';

declare const __PASSAI_BUILD_ID__:string;

/** Compare the running bundle with the public server build; offer explicit refresh without interrupting unsaved answers or forms. */
export default function FrontendUpdateNotice(){
  const [updated,setUpdated]=useState(false);
  useEffect(()=>{
    let active=true,pending=false;
    /** Read only public version metadata; transient failures must not interrupt the student's work. */
    async function check(){
      if(pending||document.visibilityState==='hidden')return;
      pending=true;const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),5000);
      try{const response=await fetch('/api/v1/frontend-version',{cache:'no-store',signal:controller.signal});
        if(response.ok){const value=await response.json();if(active&&value.build_id&&value.build_id!==__PASSAI_BUILD_ID__)setUpdated(true);}
      }catch{}finally{clearTimeout(timeout);pending=false;}
    }
    void check();const timer=setInterval(()=>void check(),60000);
    window.addEventListener('focus',check);document.addEventListener('visibilitychange',check);
    return()=>{active=false;clearInterval(timer);window.removeEventListener('focus',check);document.removeEventListener('visibilitychange',check);};
  },[]);
  return updated?<div className="frontend-update notice" role="status"><span>页面已有更新，请保存当前输入后刷新。</span><button onClick={()=>window.location.reload()}>刷新页面</button></div>:null;
}
