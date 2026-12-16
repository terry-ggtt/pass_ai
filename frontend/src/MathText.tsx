import ReactMarkdown from 'react-markdown';
import {memo} from 'react';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import 'katex/dist/katex.min.css';
import './styles.css';

/** Render text as safe Markdown/math; children is stored source text, className is presentation only. context supplies parent conditions for demonstrated index families; raw HTML and trusted TeX commands remain disabled. */
function MathText({children,className='',context=''}:{children?:string|null,className?:string,context?:string}){
  const text=(children||'').replace(/\\\[([\s\S]*?)\\\]/g,'$$$$$1$$$$').replace(/\\\(([\s\S]*?)\\\)/g,'$$$1$$')
    .replace(/\$\$([\s\S]*?)\$\$/g,(_match,formula:string)=>'\n$$\n'+formula.trim()+'\n$$\n');
  // Repair a demonstrated index family, rather than treating every letter-number product as a subscript.
  const families=new Map<string,Set<string>>(),explicit=new Set<string>();
  const spans=(text+'\n'+context).match(/\$\$[\s\S]*?\$\$|\$[^$\n]*\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]/g)||[];
  for(const span of spans){
    for(const match of span.matchAll(/(?<![A-Za-zα-ωΑ-Ω\\])([A-Za-zα-ωΑ-Ω])_(?:\{)?\d+/g))explicit.add(match[1]);
    for(const match of span.matchAll(/(?<![A-Za-zα-ωΑ-Ω\\])([A-Za-zα-ωΑ-Ω])(\d+)(?!\d)(?!\^(?:[A-Za-zα-ωΑ-Ω]|\{[A-Za-zα-ωΑ-Ω]))/g)){
      const values=families.get(match[1])||new Set<string>();values.add(match[2]);families.set(match[1],values);
    }
  }
  const indexed=text.replace(/(\$\$[\s\S]*?\$\$|\$[^$\n]*\$)/g,span=>span.replace(/(?<![A-Za-zα-ωΑ-Ω\\])([A-Za-zα-ωΑ-Ω])(\d+)/g,(original,letter:string,index:string)=>explicit.has(letter)||(families.get(letter)?.size||0)>1?`${letter}_{${index}}`:original));
  return <div className={'math-content '+className}><ReactMarkdown remarkPlugins={[remarkMath]} rehypePlugins={[[rehypeKatex,{trust:false,throwOnError:false,strict:'warn'}]]} skipHtml>{indexed}</ReactMarkdown></div>;
}

export default memo(MathText);
