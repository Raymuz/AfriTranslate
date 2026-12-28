"""One frozen native model per process. No customer content logged or persisted."""
from pathlib import Path
import threading, os, io, base64, json, logging, hashlib, re
from .config import DIRECT, LANGS, MODEL, TOKENIZER, plan
from .direct import Service14, LIMIT_TEXT, LIMIT_FILE
from . import documents as doc
from .ocr import adapted_processor

def fail(code,status=422,**more):
    return status,dict(ok=False,error={'code':code},**more)

def model_from_disk():
    from . import native
    root=Path(os.getenv('AFRI_MODEL_DIR','/data/afritranslate'))
    revision=os.getenv('AFRI_MODEL_REVISION')
    if revision and os.getenv('AFRI_MODEL_REPO'):
        from huggingface_hub import snapshot_download
        if not re.fullmatch('[0-9a-f]{40}',revision):raise ValueError('Pinned artifact revision required')
        root=Path(snapshot_download(os.environ['AFRI_MODEL_REPO'],revision=revision,
             token=os.environ['AFRI_MODEL_TOKEN'],allow_patterns=['model_manifest.json','deployment/model.pt',
                 'deployment/tokenizer.json','deployment/routing.json','deployment/decoding.json']))
    raw=(root/'model_manifest.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=os.environ.get('AFRI_MANIFEST_SHA256'):
        raise ValueError('Manifest mismatch')
    hashes=json.loads(raw)
    if set(hashes)!={'model.pt','tokenizer.json','routing.json','decoding.json'} or hashes['model.pt']!=MODEL or hashes['tokenizer.json']!=TOKENIZER:
        raise ValueError('Model identity mismatch')
    env=native.restore(root,hashes,os.getenv('AFRI_CPU_ONLY')=='1')
    if set(env.mapping)!=DIRECT:raise ValueError('Route table mismatch')
    return env.translate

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
            return fail('QA_HOLD',qa=summary14(q)) if q['hard_holds'] else (200,dict(ok=True,qa=summary14(q)))
        if not self.lock.acquire(blocking=False):return fail('INFERENCE_BUSY',429)
        try:
            if not self.ensure():return fail('MODEL_UNAVAILABLE',503)
            def translate(text,src,tgt):
                current=text
                for x,y in zip(route,route[1:]):
                    result,_=self.native(current,x,y)
                    if len(route)>2:
                        q=doc.stage13_review(current,result,src=x,tgt=y,model_id=MODEL)
                        if q['hard_holds']:raise ValueError('Intermediate QA')
                    current=result
                return current,{'route':route}
            service=Service14(translate,doc.stage13_process_file,doc.stage13_review,DIRECT|{a+'-'+b},MODEL)
            service.processor=adapted_processor(service,{})
            status,res=service.call('/v1/'+action,p)
            if status==200:
                res.update(route=route,experimental=len(route)>2)
                if 'document' in res:
                    file=res['document']
                    res['translation']=doc._qa13_office(base64.b64decode(file['content_base64']),'.'+file['format'])[0]
            return status,res
        except Exception:return fail('PROCESSING_UNAVAILABLE',503)
        finally:self.lock.release()

engine=Engine()
