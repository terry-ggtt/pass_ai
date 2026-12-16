import {useState, type DragEvent} from 'react';
import {UploadCloud} from 'lucide-react';

/** Render a keyboard-accessible file picker and drop target. disabled blocks selection;
 * onFiles receives the selected FileList for the existing upload queue and owns errors.
 * Returns a labelled input; drops do not navigate away or start implicit AI processing. */
export default function UploadDropzone({disabled,onFiles}:{disabled:boolean,onFiles:(files:FileList)=>void}){
  const [dragging,setDragging]=useState(false);
  /** Accept the drop event's files once, prevent browser navigation, and clear drag styling. */
  function drop(event:DragEvent<HTMLLabelElement>):void{
    event.preventDefault();setDragging(false);
    if(!disabled&&event.dataTransfer.files.length)onFiles(event.dataTransfer.files);
  }
  return <label className={'upload-zone'+(dragging&&!disabled?' is-dragging':'')} onDrop={drop}
    onDragOver={event=>{event.preventDefault();if(!disabled)setDragging(true);}}
    onDragLeave={event=>{if(!event.currentTarget.contains(event.relatedTarget as Node|null))setDragging(false);}}>
    <UploadCloud/><strong>{disabled?'正在处理资料…':'拖入文件，或点击上传'}</strong><small>PDF、PPTX、DOCX、图片 · 每份最大 30 MB</small>
    <input aria-label="选择资料上传" type="file" accept=".pdf,.pptx,.docx,.png,.jpg,.jpeg,.webp" multiple disabled={disabled}
      onChange={event=>{if(event.target.files?.length)onFiles(event.target.files);event.target.value='';}}/>
  </label>;
}
