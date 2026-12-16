import {type Row} from './api';

/** Display per-file real transfer progress and server acceptance separately; cancel stops remaining transfers without claiming to recall accepted files. */
export default function UploadQueue({items,onCancel,active}:{items:Row[],onCancel:()=>void,active:boolean}){
  if(!items.length)return null;
  return <section className="upload-queue" aria-label="文件上传进度"><div className="section-head"><h3>本次上传</h3>{active&&<button type="button" onClick={onCancel}>停止上传</button>}</div>{items.map(item=><div key={item.id} className="transfer-row"><strong>{item.name}</strong><span>{item.state==='queued'?'已接收，等待后台处理':item.state==='failed'?item.error:item.state==='waiting'?'等待上传':item.percent===100?'传输完成，正在校验文件…':`正在上传 ${item.percent}%`}</span><progress aria-label={item.name+' 上传进度'} value={item.percent} max={100}/></div>)}</section>;
}
