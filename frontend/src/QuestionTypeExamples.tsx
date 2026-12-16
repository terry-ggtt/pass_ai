import {useState,type ReactNode} from 'react';
import {type Row} from './api';
import MathText from './MathText';

const methods:Record<string,{name:string,steps:string[],check:string}>={
  choice:{name:'选择题',steps:['先判断考查概念及适用条件，再独立推导或排除干扰项。','核对选项中的符号、范围与特殊情况，最后选择对应选项。'],check:'以题目给定选项和参考答案为准，不能只记答案字母。'},
  fill:{name:'填空题',steps:['识别空格要求的量，写出所需公式与条件。','代入计算，核对符号、单位和定义域，按要求填写最简结果。'],check:'练习时保留推导；是否按步骤给分以实际考试要求为准。'},
  true_false:{name:'判断题',steps:['检查命题的条件、范围和量词。','成立时给出理由；不成立时找反例，题目要求改正时写出正确表述。'],check:'避免把充分条件和必要条件混淆。'},
  short:{name:'简答题',steps:['先用一句话回答核心定义或结论。','按要点分条，写出关键术语、适用条件及题目要求的说明。'],check:'对照例题答案检查遗漏，不用无关内容代替关键要点。'},
  calculation:{name:'计算题',steps:['列出已知量、所求量与公式适用条件。','写出关键等式，分步代入和运算，避免只给结果。','检查结果、符号及单位；有多个小问时分别作答。'],check:'优先展示关键方法与中间步骤，具体步骤分以原评分标准为准。'},
  proof:{name:'证明题',steps:['明确已知条件与待证结论，选用可用定义或定理。','写出关键推导及每一步依据，不能把待证结论当已知。','回到题目所求，说明条件满足并完成结论。'],check:'检查是否遗漏前提、特殊情况或必要的双向证明。'},
  essay:{name:'论述题',steps:['给出明确观点，界定关键概念。','按“原理—分析—例证”组织各论点，逐项回应题目。','总结结论与适用边界，案例题必须结合案例事实。'],check:'用资料支持观点，避免只堆术语、不分析题目。'}
};

/** Return whether original q has a visible saved root answer; this ranks examples without generating content or claiming child answers solve the entire parent. */
function answered(q:Row):boolean{return !!(q.reference_answer||q.linked_reference||q.answer_bundle?.full||q.answer_matches?.length);}

/** Group current owner questions by root type, show one source example at a time through renderQuestion, and label methods as general advice rather than teacher scoring. */
export default function QuestionTypeExamples({questions,renderQuestion}:{questions:Row[],renderQuestion:(q:Row)=>ReactNode}){
  const [selected,setSelected]=useState(''),[index,setIndex]=useState(0);
  const originals=questions.filter(q=>q.confirmed&&q.origin==='historical'&&!q.content._source_stale);
  const available=Object.keys(methods).filter(kind=>originals.some(q=>q.content.type===kind));
  const kind=available.includes(selected)?selected:available[0],guide=methods[kind];
  const examples=originals.filter(q=>q.content.type===kind).sort((a,b)=>Number(answered(b.content))-Number(answered(a.content))||a.id.localeCompare(b.id));
  const current=Math.min(index,Math.max(0,examples.length-1));
  if(!guide)return <p className="empty">暂无可按题型分类的已验证原题，请先上传并提取试卷。</p>;
  return <div className="type-examples">
    <div className="actions type-selectors" aria-label="题型分类">{available.map(type=><button key={type} aria-pressed={kind===type} onClick={()=>{setSelected(type);setIndex(0);}}>{methods[type].name} · {originals.filter(q=>q.content.type===type).length} 题</button>)}</div>
    <section className="type-score-guide" aria-label={guide.name+'得分方法'}><h3>{guide.name} · 如何组织答案</h3><p className="muted">通用答题建议，不代表教师真实评分细则；下方优先展示本课程已有解答的历史例题。</p><ol>{guide.steps.map(step=><li key={step}>{step}</li>)}</ol><p>{guide.check}</p></section>
    <div className="sprint-pagination" aria-label="题型例题分页"><button disabled={current===0} onClick={()=>setIndex(current-1)}>上一道例题</button><span>{guide.name}解题示例 · 第 {current+1} / {examples.length} 题</span><button disabled={current+1>=examples.length} onClick={()=>setIndex(current+1)}>下一道例题</button></div>
    {!answered(examples[current].content)&&<p className="notice">此原题暂无已有解答，可使用下方生成解答按钮按需处理；尚无依据的得分点不会冒充教师评分标准。</p>}
    {examples[current].content.rubric?.length>0&&<details open className="type-saved-rubric"><summary>此例题已保存的得分要点</summary><p className="muted">来自资料提取或参考分析，请对照原件核实是否为教师实际评分标准。</p>{examples[current].content.rubric.map((point:Row,i:number)=><div key={i}><MathText>{point.point}</MathText><span>{point.score} 分</span></div>)}</details>}
    {renderQuestion(examples[current])}
  </div>;
}
