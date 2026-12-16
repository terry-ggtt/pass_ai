"""Loopback-only deterministic model protocol for self-authored automatic-preparation browser tests; never a product fallback."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json


class Handler(BaseHTTPRequestHandler):
    """Accept only a synthetic test credential and return source-bound fixture responses without any external request."""
    def log_message(self,format,*args):
        """Suppress request/credential logging for loopback test traffic; format and args are unused."""
        return

    def do_POST(self):
        """Implement synthetic chat completions for known self-authored fixtures; reject other credentials and unknown tasks."""
        if self.headers.get('Authorization')!='Bearer synthetic-e2e-only':
            self.send_error(401)
            return
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        system=body['messages'][0]['content']
        data=json.loads(body['messages'][-1]['content'])
        if '独立核验' in system:
            output={'knowledge_match':True,'clear_answer':True,'supported':True,'type_match':True,'difficulty_match':True,'explanation':'自编测试协议'}
        elif '提取完整试题树' in system:
            pages=data['pages']
            if data['kind']=='reference_answer' or data.get('fragments_only'):
                page=next(p for p in pages if '1. B' in p['text'])
                output={'answer_fragments':[{'question_number':'1','paper_label':'验收卷','text':'1. B','answer':'B',
                    'knowledge':['加法'],'source':{'page':page['page'],'quote':'1. B'}}]}
            else:
                page=pages[0]
                assert '1+1=?' in page['text'] and '说明加法' in page['text']
                output={'questions':[{'number':'1','paper_label':'验收卷','type':'choice','stem':'1+1=?','score':2,'knowledge':['加法'],
                    'source':{'page':page['page'],'quote':'1+1=?'},'options':{'A':'1','B':'2'}},
                    {'number':'2','paper_label':'验收卷','type':'short','stem':'说明加法 1+2 的计算过程','score':None,'knowledge':['加法'],
                    'source':{'page':page['page'],'quote':'说明加法 1+2 的计算过程'}}]}
        elif '生成完整' in system or '解答 question' in system:
            question=data['question']
            choice=question['type']=='choice'
            output={'answer':'B' if choice else '3','full':'解：先列出已知条件，再列式计算 1+2=3，最后写出结论。' if not choice else '解：1+1=2，所以选择 B。',
                'concise':'B' if choice else '1+2=3','mnemonic':'列式、计算、结论','structure':['列式','计算','结论'],
                'rubric':[] if question.get('score') is None else [{'point':'计算正确','score':question['score']}],
                'evidence_ids':[data['evidence'][0]['id']]}
        else:
            self.send_error(422)
            return
        result={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(output,ensure_ascii=False)}}],
            'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}}
        encoded=json.dumps(result,ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


if __name__=='__main__':
    ThreadingHTTPServer(('127.0.0.1',18080),Handler).serve_forever()
