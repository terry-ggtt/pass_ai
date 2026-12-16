import type {Row} from './api';

const states:Record<string,string>={skipped:'直接使用文本',queued:'等待图像识别',accepted:'已采用图像识别结果',rejected:'图像结果未通过核对，保留原文本',failed:'图像识别失败，保留现有文本',deferred_budget:'超出本次图像处理页数，需核对',blocked_capability_or_consent:'需要图像识别，当前模型或授权不满足',blocked_previous_failure:'前序页面失败，尚未识别'};
const reasons:Record<string,string>={sparse_text:'文字过少',replacement_characters:'乱码较多',private_font_symbols:'特殊字体符号',rotated_reading_order:'阅读方向异常',unresolved_columns:'多栏顺序待核对',image_content:'存在图片内容',fragmented_text:'文字碎片较多',ocr_uncertainty:'扫描识别存在不确定性',text_usable:'文本检查通过',answer_sheet:'答题纸',blank_page:'空白页'};

/** Show persisted routing diagnostics for document; return nothing for legacy documents without plans. */
export default function PageRoutingInfo({document}:{document:Row}){
  const plan=document.extraction?.page_routing;
  if(!plan?.pages?.length)return null;
  return <details className="material-guide"><summary>页面识别情况{plan.mode==='shadow'?'（对比评估）':''}</summary>{plan.pages.map((page:Row)=><p key={page.page}>第 {page.page} 页：{states[page.status]||page.status}。{(page.reasons||[]).map((r:string)=>reasons[r]||r).join('、')}</p>)}</details>;
}
