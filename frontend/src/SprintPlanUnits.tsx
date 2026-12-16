import type {Row} from './api';

/** Group selected-day tasks into ordered knowledge units with summed minutes and completion counts; leave input tasks and stage IDs unchanged. */
export function groupPlanTasks(tasks:Row[]):Row[]{
  const units=new Map<string,Row>();
  for(const task of tasks){
    const key=task.knowledge_id?`knowledge:${task.knowledge_id}`:`name:${task.name}`;
    if(!units.has(key))units.set(key,{key,name:task.name,knowledge_id:task.knowledge_id,tasks:[],minutes:0,completed:0});
    const unit=units.get(key)!;
    unit.tasks.push(task);unit.minutes+=Number(task.minutes)||0;
    if(task.state==='done')unit.completed++;
  }
  return [...units.values()];
}

/** Return cards for grouped units; busy disables writes, onToggle receives the original stage and onPractice receives its unit. Callbacks own persistence/navigation. */
export default function SprintPlanUnits({units,busy,onToggle,onPractice}:{units:Row[],busy:boolean,onToggle:(task:Row)=>void,onPractice:(unit:Row)=>void}){
  return <>{units.map(unit=><article className="sprint-plan-unit" key={unit.key}>
    <div className="section-head"><div><h3>{unit.name}</h3><small>已完成 {unit.completed} / {unit.tasks.length} 个阶段 · 参考 {unit.minutes} 分钟</small></div><button className="text" onClick={()=>onPractice(unit)}>去练习</button></div>
    <details><summary>学习阶段{unit.completed===unit.tasks.length?' · 全部完成':''}</summary>
      {unit.tasks.map((task:Row)=><label className="sprint-task" key={task.id}><input type="checkbox" disabled={busy} checked={task.state==='done'} onChange={()=>onToggle(task)}/><span>{task.label}<small>参考 {task.minutes} 分钟</small></span></label>)}
    </details>
  </article>)}</>;
}
