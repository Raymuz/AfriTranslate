"""One frozen native model per process. No customer content logged or persisted."""
from pathlib import Path
import threading, os, io, base64, json, logging, hashlib, re
from .config import DIRECT, LANGS, MODEL, TOKENIZER, plan
from .direct import Service14, LIMIT_TEXT, LIMIT_FILE
from . import documents as doc
from .conversation import lookup, key, VERSION
from .ocr import adapted_processor

def fail(code,status=422,**more):
    return status,dict(ok=False,error={'code':code},**more)

def model_from_disk():
    from . import native
    from .sealed import restore_private
    env=restore_private(native,MODEL,TOKENIZER)
    if set(env.mapping)!=DIRECT:raise ValueError('Missing routes')
    return env.translate

def concerns(source, output, src, tgt):
    # Surface indicators only. Never convert a length ratio to an accuracy score.
    def words(s):
        return re.findall(r"[^\W\d_]+",key(s))
    a,b=words(source),words(output)
    flags=set()
    if not b and a:
        flags.add('NO_WORDS')
    if a and a==b:
        flags.add('POSSIBLE_SOURCE_COPY')
    if len(a)>=2 and len(b)==1 and {src,tgt}<={'en','es','fr','de'}:
        flags.add('POSSIBLE_OMISSION')
    if len(a)>=6 and len(b)<=len(a)//3 and {src,tgt}<={'en','es','fr','de'}:
        flags.add('POSSIBLE_OMISSION')
    if any(x==y for x,y in zip(b,b[1:])) and not any(x==y for x,y in zip(a,a[1:])):
        flags.add('POSSIBLE_REPETITION')
    if len(b)<=12 and len(a)==len(set(a)) and any(len(w)>=5 and b.count(w)>1 for w in b):
        flags.add('POSSIBLE_REPETITION')
    negative={'en':{'not','never','nothing','nobody','no','cannot'},
              'fr':{'pas','jamais','rien','aucun','aucune','personne','non'},
              'de':{'nicht','nie','nichts','niemand','kein','keine','keinen','keiner','keines','keinem','nein'},
              'es':{'no','nunca','nada','nadie','ninguna','ningún','ninguno'}}
    if src in negative and tgt in negative:
        neg_src=bool(negative[src].intersection(a)) or (src=='en' and "n't" in key(source))
        neg_tgt=bool(negative[tgt].intersection(b)) or (tgt=='en' and "n't" in key(output))
        if neg_src != neg_tgt:
            flags.add('CHECK_NEGATION')
    if tgt=='de' and len(b)==2 and b[0] in ('wie','wo','wann') and b[1] in ('ist','sind','bist','seid'):
        flags.add('INCOMPLETE_QUESTION')
    return flags

class Engine:
    def __init__(self,loader=model_from_disk):
        self.loader=loader
        self.native=None
        self.lock=threading.Lock()

    def ensure(self):
        if self.native is None:
            try:self.native=self.loader()
            except Exception as e:
                logging.warning('AfriTranslate unavailable (%s)',type(e).__name__)
                return False
        return callable(self.native)

    def call(self,action,p=None):
        if action=='health':return 200,dict(ok=True,service='AfriTranslate')
        if action=='languages':
            return 200,dict(ok=True,languages=LANGS,direct=sorted(DIRECT),pivot='en',
                           pivot_status='experimental',max_text=LIMIT_TEXT,max_bytes=LIMIT_FILE)
        if action=='export':
            s=p.get('text') if isinstance(p,dict) else None
            if not isinstance(s,str) or not s.strip() or len(s)>200000:return fail('INVALID_TEXT')
            from docx import Document
            buf=io.BytesIO()
            file=Document()
            for line in s.split('\n'):file.add_paragraph(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',line))
            file.save(buf)
            return 200,{'ok':True,'content_base64':base64.b64encode(buf.getvalue()).decode()}
        if action=='ready':
            with self.lock:
                return (200,dict(ok=True,model=MODEL,directions=42)) if self.ensure() else fail('MODEL_UNAVAILABLE',503)
        if action not in ('translate','qa','document'):return fail('NOT_FOUND',404)
        if not isinstance(p,dict):return fail('INVALID_INPUT',400)
        a,b=p.get('src'),p.get('tgt')
        route=plan(a,b)
        if not route:return fail('UNSUPPORTED_PAIR')
        if action=='qa':
            if not all(isinstance(p.get(k),str) and p[k].strip() and len(p[k])<=LIMIT_TEXT for k in ('source','target')):
                return fail('INVALID_TEXT')
            q=doc.stage13_review(p['source'],p['target'],src=a,tgt=b,model_id=MODEL)
            from .direct import summary14
            detail=summary14(q)
            flags=concerns(p['source'],p['target'],a,b)
            reference=lookup(p['source'],a,b)
            if reference and key(reference)!=key(p['target']):
                flags.add('CHECK_PHRASE_DIFFERENCE')
            detail.update(meaning_warnings=sorted(flags),suggested_translation=reference)
            return fail('QA_HOLD',qa=detail) if q['hard_holds'] else (200,dict(ok=True,qa=detail))
        if not self.lock.acquire(blocking=False):return fail('INFERENCE_BUSY',429)
        try:
            if not self.ensure():return fail('MODEL_UNAVAILABLE',503)
            usage={'native_calls':0,'phrase_matches':0}
            warnings=set()
            def translate(text,src,tgt):
                matched=lookup(text,src,tgt)
                if matched is not None:
                    usage['phrase_matches']+=1
                    return matched,{'route':[src,tgt]}
                current=text
                for x,y in zip(route,route[1:]):
                    usage['native_calls']+=1
                    result,_=self.native(current,x,y)
                    warnings.update(concerns(current,result,x,y))
                    if len(route)>2:
                        q=doc.stage13_review(current,result,src=x,tgt=y,model_id=MODEL)
                        if q['hard_holds']:raise ValueError('Intermediate QA')
                    current=result
                return current,{'route':route}
            service=Service14(translate,doc.stage13_process_file,doc.stage13_review,DIRECT|{a+'-'+b},MODEL)
            service.processor=adapted_processor(service,{})
            status,res=service.call('/v1/'+action,p)
            if status==200:
                if usage['phrase_matches']:
                    method='mixed' if usage['native_calls'] else 'phrase_memory'
                else:
                    method='native' if usage['native_calls'] else 'protected_only'
                actual=route if usage['native_calls'] else [a,b]
                res.update(**usage,method=method,phrase_version=VERSION,
                           route=actual,experimental=len(actual)>2)
                res['qa']['meaning_warnings']=sorted(warnings)
                if 'document' in res:
                    file=res['document']
                    res['translation']=doc._qa13_office(base64.b64decode(file['content_base64']),'.'+file['format'])[0]
            return status,res
        except Exception:return fail('PROCESSING_UNAVAILABLE',503)
        finally:self.lock.release()

engine=Engine()
