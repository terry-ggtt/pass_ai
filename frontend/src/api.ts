/** Shared API boundary; browser cookies and CSRF authorize requests. */
export type Row = Record<string, any>;

/** Translate safe server/network detail into student-facing text without exposing deployment variable names or internal exception data. */
export function errorText(detail:unknown):string{
  const value=typeof detail==='string'?detail:'提交内容不完整，请检查后重试';
  if(/HTTP 5\d\d/.test(value))return 'AI 上游服务暂时不可用（'+value.match(/HTTP 5\d\d/)![0]+'），不是应用内额度问题。已有结果保留，可稍后重试；持续失败请联系管理员检查模型服务。';
  if(value.includes('PASSAI_')||value.includes('模型未配置'))return 'AI 服务暂未启用或未授权，请在个人中心检查授权；也可以先练习已有题目。';
  if(value.includes('HTTP 402'))return 'AI 服务余额不足，已暂停请求。请联系平台管理员充值后恢复；已有资料与答案仍可使用，请勿反复重试。';
  if(value.includes('额度已用完'))return value+'。额度按北京时间每日零点恢复；请先使用已有资料和答案，不要反复提交。';
  if(value.includes('HTTP 401')||value.includes('HTTP 403'))return 'AI 服务认证失败，请联系平台管理员后重试。';
  if(value.includes('CSRF'))return '登录状态已变化，请重新登录后重试。';
  return value;
}

/** Return whether detail is an actual usage/balance block; legacy 5xx text mentioning quotas must remain a retryable service error. */
export function isUsageFailure(detail:string):boolean{
  if(/HTTP 5\d\d|响应超时|无法连接模型服务|限流|HTTP 429/.test(detail))return false;
  return /额度|余额|HTTP 402/.test(detail);
}

/** Read the current non-secret anti-forgery token from same-origin cookies for a state-changing request. */
function csrfToken():string{return document.cookie.split('; ').find(x=>x.startsWith('passai_csrf='))?.split('=')[1]||'';}

/** Request path with optional JSON/FormData body and method; return parsed result or throw a user-safe error. */
export async function api(path: string, body?: unknown, method?: string): Promise<any> {
  const csrf = csrfToken();
  const headers: Record<string,string> = {'X-CSRF-Token': csrf};
  if (body !== undefined && !(body instanceof FormData)) headers['Content-Type']='application/json';
  const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),45000);
  let response:Response;
  try{response=await fetch('/api/v1'+path,{method:method || (body===undefined?'GET':'POST'),headers,credentials:'same-origin',signal:controller.signal,body:body===undefined?undefined:body instanceof FormData?body:JSON.stringify(body)});}catch(e){throw new Error((e as Error).name==='AbortError'?'请求超时，后台可能仍在处理，请稍后刷新。':'网络连接失败，请检查网络后重试。');}finally{clearTimeout(timeout);}
  if (response.status===204) return null;
  const result = await response.json().catch(()=>({detail:'服务暂时不可用，请稍后重试'}));
  if(response.status===401&&!path.startsWith('/auth/'))window.dispatchEvent(new Event('passai-session-expired'));
  if (!response.ok) throw new Error(errorText(result.detail));
  return result;
}

/** Upload FormData to same-origin path, reporting actual transfer percentage to onProgress; signal cancels waiting and may not recall bytes already accepted. */
export function upload(path:string,data:FormData,onProgress:(percent:number)=>void,signal?:AbortSignal):Promise<Row>{
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest();xhr.open('POST','/api/v1'+path);xhr.withCredentials=true;xhr.timeout=180000;xhr.setRequestHeader('X-CSRF-Token',csrfToken());
    /** Remove the abort listener after any terminal event to avoid keeping abandoned upload references. */
    function cleanup(){signal?.removeEventListener('abort',cancel);}
    /** Cancel this upload; server-side work may continue if all bytes were already received. */
    function cancel(){xhr.abort();}
    xhr.upload.onprogress=event=>{if(event.lengthComputable)onProgress(Math.round(event.loaded/event.total*100));};
    xhr.onload=()=>{cleanup();let result:Row;try{result=JSON.parse(xhr.responseText);}catch{reject(new Error('服务返回异常，请刷新资料清单确认是否接收。'));return;}if(xhr.status>=200&&xhr.status<300)resolve(result);else reject(new Error(errorText(result.detail)));};
    xhr.onerror=()=>{cleanup();reject(new Error('上传连接中断，请检查网络并刷新资料清单。'));};
    xhr.ontimeout=()=>{cleanup();reject(new Error('上传超时，请刷新清单确认是否接收后再重试。'));};
    xhr.onabort=()=>{cleanup();reject(new Error('已停止上传；已接收的文件可能仍完成处理，请刷新清单确认。'));};
    signal?.addEventListener('abort',cancel,{once:true});if(signal?.aborted){cleanup();reject(new Error('已停止上传'));return;}xhr.send(data);
  });
}
