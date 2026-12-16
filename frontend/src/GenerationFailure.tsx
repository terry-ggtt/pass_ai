import {AlertCircle,RotateCcw,ArrowRight} from 'lucide-react';
import MathText from './MathText';
import {errorText,isUsageFailure,type Row} from './api';

/** Map a server error and result label to a concise explanation and an appropriate recovery action; returns presentation metadata without changing retry policy. */
export function failureMessage(error:string,label:string){
  if(/依据不能定位|来源未就绪|没有已确认且索引|来源.*变更/.test(error))return {type:'source',title:'需要先核对课程资料',description:'来源尚未就绪或已发生变化。请核对原件与引用，再重新生成。'};
  if(isUsageFailure(error))return {type:'usage',title:'AI 请求暂时无法继续',description:'请先查看额度恢复时间，或联系管理员处理服务余额。'};
  if(/重复|相同题目|相同内容/.test(error))return {type:'retry',title:'这次生成的题目重复了',description:'与原题或已有练习重复，未添加新题。可以重试生成。'};
  if(/HTTP 5\d\d|503|超时|连接中断|无法连接|网络|HTTP 429/.test(error))return {type:'retry',title:'生成服务暂时不可用',description:'本次请求未完成，请稍后重试。'};
  if(/质量|未通过|校验|审核|答案.*明确/.test(error))return {type:'retry',title:'这次结果未通过检查',description:'本次未发布新结果，可以重新尝试生成。'};
  return {type:'retry',title:label+'暂未生成',description:'本次请求未完成。查看详细原因后，可以再试一次。'};
}

/** Present a compact, persistent inline failure for label/error. disabled gates actions; callbacks retry, inspect sources or show usage; optional draft stays collapsed and cannot be published here. Returns no automatic network action. */
export default function GenerationFailure({label,error,disabled,onRetry,onSourceIssue,onUsage,draft}:{label:string,error:string,disabled:boolean,onRetry:()=>void,onSourceIssue?:()=>void,onUsage:()=>void,draft?:Row}){
  const message=failureMessage(error,label);
  const action=message.type==='source'?onSourceIssue:message.type==='usage'?onUsage:onRetry;
  const actionLabel=message.type==='source'?'检查课程资料':message.type==='usage'?'查看额度与恢复办法':'重试生成'+label;
  return <div className="generation-status generation-error generation-failure" role="status" aria-label={label+'生成提示'}>
    <div className="generation-failure-main"><span className="generation-failure-icon"><AlertCircle size={19}/></span><div className="generation-failure-copy"><strong>{message.title}</strong><p>{message.description}</p></div>{action&&<button className="generation-recovery" disabled={disabled} onClick={action}>{message.type==='retry'?<RotateCcw size={15}/>:<ArrowRight size={15}/>}<span>{actionLabel}</span></button>}</div>
    <div className="generation-failure-details"><details><summary>查看详细原因</summary><MathText>{errorText(error||'处理未完成，请重试。')}</MathText></details>{draft?.question&&<details><summary>预览未通过草稿（不可加入题库）</summary><p className="generation-draft-note">此草稿未通过检查，仅供查看。</p><MathText>{draft.question.stem}</MathText><MathText>{draft.question.reference_answer}</MathText></details>}</div>
  </div>;
}
