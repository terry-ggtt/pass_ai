import MathText from './MathText';
import katex from 'katex';

type Layout='prose'|'concept'|'essentials'|'recognition'|'steps'|'example'|'solution';
const protectedSpan=/(```[\s\S]*?```|`[^`\n]*`|\$\$[\s\S]*?\$\$|\$[^$\n]+\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\[[^\]]*\]\([^)]*\)|https?:\/\/\S+)/g;

/** Convert a rectangular legacy array to TeX without evaluating its entries.
 * @param source Bracketed rows from legacy course text.
 * @param determinant Whether an explicit det prefix requests determinant bars.
 * @returns TeX matrix or null for ambiguous, ragged or unsupported arrays.
 */
function matrixTex(source:string,determinant:boolean):string|null {
  const rows=source.slice(1,-1).split(/\]\s*,\s*\[/).map(row=>row.replace(/^\s*\[|\]\s*$/g,'').split(',').map(cell=>cell.trim()));
  if(rows.length<2||rows.length>12||!rows[0].length||rows[0].length>12||rows.some(row=>row.length!==rows[0].length||row.some(cell=>!/^[-+]?(?:\d+(?:\.\d+)?|[A-Za-z](?:_[a-z0-9]+)?)$/.test(cell))))return null;
  const env=determinant?'vmatrix':'bmatrix';
  return '\\begin{'+env+'}'+rows.map(row=>row.join(' & ')).join(' \\\\ ')+'\\end{'+env+'}';
}

/** Format explicit prose structure outside protected math/code spans.
 * @param text Plain prose fragment, without math or code.
 * @param layout Reading context; solutions/examples also separate derivation labels.
 * @returns Markdown paragraphs and real numbered lists; wording is preserved.
 */
function structure(text:string,layout:Layout):string {
  let result=text;
  const numbered=/(?:^|[\s：:；;。])(?:步骤\s*)?(\d{1,2})[)）]/g;
  if(layout==='steps'||(text.match(numbered)||[]).length>=2)result=result.replace(numbered,(_all,n:string)=>'\n\n'+n+'. ');
  result=result.replace(/步骤\s*([一二三四五六七八九十\d]+)\s*[：:、]/g,'\n\n**步骤 $1**\n\n');
  if(layout==='example'||layout==='solution'){
    result=result.replace(/^\s*[，；;。]+[ \t]*/,'\n\n');
    result=result.replace(/(【[^】\n]+】)/g,'$1\n\n').replace(/(验算直接算|直接验算|验算|构造[^：:\n]{0,8}|计算[^：:\n]{0,8}|解|结论|答案)[：:]/g,'\n\n**$1：**\n\n');
    result=result.replace(/[；;]/g,'；\n\n').replace(/。(?=[^\n])/g,'。\n\n');
  }
  return result;
}

/** Repair legacy formula boundaries and lay out course prose without mutating stored text.
 * @param text Stored prose; existing math, code and links are protected.
 * @param layout Section reading context used for paragraph/step layout.
 * @returns Safe Markdown with validated legacy TeX; unsupported expressions remain readable text.
 */
export function courseMarkdown(text:string='',layout:Layout='prose'):string {
  const markdown=text.split(protectedSpan).map((part,index)=>{
    if(index%2)return part;
    const matrices=part.replace(/(?:(\b[A-Za-z][A-Za-z0-9_{}^+*/=()' \t-]*?)(det)\s*|(\b[A-Za-z]'?\s*=\s*)|\b(det)\s*)?(\[\s*\[[^\[\]\n]+\](?:\s*,\s*\[[^\[\]\n]+\])+\s*\])([ \t]*=[ \t]*[-+]?\d+(?:\.\d+)?)?/g,(original,expression:string|undefined,det:string|undefined,assignment:string|undefined,bareDet:string|undefined,array:string,suffix:string|undefined)=>{
      const tex=matrixTex(array,!!(det||bareDet));
      const prefix=(expression||assignment||'').replace(/_([0-9]+[a-z]?|[a-z](?:[a-z]|[0-9]+)?)(?![a-z0-9])/g,'_{$1}');
      return tex?'\n\n$$\n'+prefix+tex+(suffix||'')+'\n$$\n\n':original;
    });
    return matrices.split(protectedSpan).map((fragment,i)=>{
      if(i%2)return fragment;
      const formatted=structure(fragment,layout);
      return formatted.replace(/[A-Za-z\\(0-9][A-Za-z0-9_{}^+\-=*/|().'\\ \t]*/g,raw=>{
        if(!/(?<![A-Za-z0-9_])[A-Za-z]_(?:\{[^}]+\}|[A-Za-z0-9]+)|\^(?:\{|[-A-Za-z0-9])|\\(?:frac|sum|sqrt|alpha|beta|lambda)\b|[0-9)]\s*=[-+()0-9]/.test(raw))return raw;
        // A capital after a numeric index begins the next factor: c_1M_1j -> c_1 M_{1j}.
        const formula=raw.trim().replace(/_([0-9]+[a-z]?|[a-z](?:[a-z]|[0-9]+)?)(?![a-z0-9])/g,'_{$1}');
        try{katex.renderToString(formula,{throwOnError:true,trust:false,strict:'ignore'});}catch{return raw;}
        return '$'+formula+'$'+raw.slice(raw.trimEnd().length);
      });
    }).join('');
  }).join('');
  return ['concept','essentials','recognition'].includes(layout)?readingMarkdown(markdown):markdown;
}

/** Split dense explanatory paragraphs and isolate substantial equations without touching code or math internals.
 * @param markdown Course Markdown after legacy formula repair.
 * @returns Short prose paragraphs and display equations, preserving original wording and existing lists.
 */
function readingMarkdown(markdown:string):string {
  const spans:string[]=[];
  let prefix='\uE000';while(markdown.includes(prefix))prefix+='\uE000';
  const token=new RegExp(prefix+'(\\d+)\uE001([，；。]?)','g');
  const masked=markdown.replace(protectedSpan,span=>{const index=spans.push(span)-1;return prefix+index+'\uE001';});
  const inlineInLists=new Set<number>();
  // Existing Markdown lists already provide reading units; retain their indentation and paragraph structure.
  const paragraphs=masked.split(/\n\s*\n/).map(paragraph=>{
    if(/^\s*(?:[-*+] |\d+\. |```|#{1,6} )/m.test(paragraph)){
      for(const match of paragraph.matchAll(new RegExp(token.source,'g')))inlineInLists.add(Number(match[1]));
      return paragraph;
    }
    return paragraph.replace(/([。！？；])(?=[^\n])/g,'$1\n\n');
  });
  return paragraphs.join('\n\n').replace(token,(_all,index:string,punctuation:string)=>{
    const span=spans[Number(index)];
    if(inlineInLists.has(Number(index))||!/^\$[^$\n]+\$$/.test(span))return span+punctuation;
    const formula=span.slice(1,-1);
    return formula.length>=14&&formula.includes('=')?'\n\n$$\n'+formula+'\n$$\n\n':span+punctuation;
  });
}

/** Render a course section or tutoring answer through the safe shared math renderer.
 * @param children Stored text, optionally absent during loading.
 * @param layout Section layout, defaulting to prose.
 * @returns Markdown/KaTeX course content without executing HTML or trusted TeX.
 */
export default function CourseText({children,layout='prose'}:{children?:string|null,layout?:Layout}) {
  return <MathText className={'course-reading course-reading-'+layout}>{courseMarkdown(children||'',layout)}</MathText>;
}
