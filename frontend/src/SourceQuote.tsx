import MathText from './MathText';

/** Pair literal source math delimiters in text; return spans plus whether any markers were unmatched, without interpreting or altering formulas. */
function spans(text:string):{pairs:[number,number][],incomplete:boolean}{
  const pairs:[number,number][]=[];let open='',start=0,invalid=false;
  for(const match of text.matchAll(/\$\$?|\\[()[\]]/g)){
    const marker=match[0],position=match.index!;
    if(marker.startsWith('$')&&text[position-1]==='\\')continue;
    if(!open){if(marker==='\\)'||marker==='\\]'){invalid=true;continue;}open=marker;start=position;}
    else if(marker===({'\\(':'\\)','\\[':'\\]'} as Record<string,string>)[open]||marker===open&&marker.startsWith('$')){pairs.push([start,position+marker.length]);open='';}
  }
  return {pairs,incomplete:invalid||!!open};
}

/** Expand quote only to already-present same-page formula boundaries in pageText; missing/overlong context returns the original unmodified fragment. */
export function completeSourceQuote(quote:string,pageText=''):string{
  const position=pageText.indexOf(quote);if(position<0||!quote)return quote;
  let left=position,right=position+quote.length;
  for(const [start,end] of spans(pageText).pairs){if(start<left&&end>left)left=start;if(start<right&&end>right)right=end;}
  return right-left<=1600?pageText.slice(left,right):quote;
}

/** Typeset quote using verifiable pageText context; incomplete snippets expose raw source only on demand rather than displaying broken TeX as an answer. */
export default function SourceQuote({quote,pageText,className='muted citation-quote'}:{quote:string,pageText?:string,className?:string}){
  const text=completeSourceQuote(quote,pageText);
  if(spans(text).incomplete||!text.includes('$')&&!text.includes('\\(')&&!text.includes('\\[')&&/\\(?:frac|lambda|partial|sum|int|begin)\b/.test(text))return <details className={className}><summary>原文引用包含不完整公式，查看源文本或原文件</summary><pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{quote}</pre></details>;
  return <MathText className={className}>{text}</MathText>;
}
