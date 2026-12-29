import base64
import binascii
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import threading
import zipfile
from pathlib import Path
from importlib import metadata

MODEL = '168ecb2e989c31c450c063088cd81898ee06b9578ab19b444ca7ff2e224b20ef'
LIMIT_FILE = 2 * 1024 * 1024
LIMIT_BODY = 3 * 1024 * 1024
LIMIT_TEXT = 8000
EXTENSIONS = {'.txt','.docx','.pptx','.pdf','.png','.jpg','.jpeg','.webp','.tif','.tiff','.bmp'}
SCHEMA14 = 'AFRITRANSLATE_STAGE14_R1'
PATHS = ('/health','/ready','/v1/languages','/v1/translate','/v1/document','/v1/qa')

class Reject14(Exception):
    def __init__(self, status, code, qa=None):
        self.status,self.code,self.qa=status,code,qa
        super().__init__(code)

def error14(exc):
    body={'ok':False,'error':{'code':exc.code},'production_approved':False}
    if exc.qa is not None: body['qa']=exc.qa
    return exc.status, body

def summary14(qa):
    # Never expose reference text, exception details or internal paths.
    return {'status':qa['status'],'hard_holds':qa['hard_holds'],
            'manual_review_gates':qa['manual_review_gates'],
            'document_approved':False,'production_approved':False,
            'semantic_accuracy_certified':False}

def validate_file14(name,data):
    ext=Path(name).suffix.lower()
    if ext not in EXTENSIONS: raise Reject14(415,'UNSUPPORTED_FILE_FORMAT')
    if not data or len(data)>LIMIT_FILE: raise Reject14(413,'DOCUMENT_SIZE_LIMIT')
    if ext=='.txt':
        try: data.decode('utf-8-sig')
        except UnicodeDecodeError: raise Reject14(422,'INVALID_UTF8')
    elif ext in ('.docx','.pptx'):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                entries=z.infolist()
                if len(entries)>2000 or sum(x.file_size for x in entries)>32*1024*1024:
                    raise Reject14(413,'OFFICE_EXPANSION_LIMIT')
                names=set(z.namelist())
                required='word/document.xml' if ext=='.docx' else 'ppt/presentation.xml'
                if required not in names or '[Content_Types].xml' not in names: raise Reject14(422,'INVALID_OFFICE_PACKAGE')
                if any(x.flag_bits & 1 for x in entries): raise Reject14(422,'ENCRYPTED_OFFICE_PACKAGE')
        except Reject14: raise
        except (zipfile.BadZipFile, OSError): raise Reject14(422,'INVALID_OFFICE_PACKAGE')
    elif ext=='.pdf':
        try:
            import pymupdf as fitz
            with fitz.open(stream=data,filetype='pdf') as pdf:
                if pdf.needs_pass: raise Reject14(422,'ENCRYPTED_PDF')
                if len(pdf)>10: raise Reject14(413,'PDF_PAGE_LIMIT')
        except Reject14: raise
        except Exception: raise Reject14(422,'INVALID_PDF')
    else:
        try:
            from PIL import Image
            with Image.open(io.BytesIO(data)) as im:
                if im.width*im.height>20_000_000 or getattr(im,'n_frames',1)>10:
                    raise Reject14(413,'IMAGE_LIMIT')
                im.verify()
        except Reject14: raise
        except Exception: raise Reject14(422,'INVALID_IMAGE')
    return ext

class Service14:
    def __init__(self,backend,processor,review,routes,model_id):
        self.backend,self.processor,self.review=backend,processor,review
        self.routes=tuple(sorted(routes));self.model_id=model_id
        self.lock=threading.Lock()

    def direction(self,p):
        a,b=p.get('src'),p.get('tgt')
        if not isinstance(a,str) or not isinstance(b,str) or f'{a}-{b}' not in self.routes:
            raise Reject14(422,'UNSUPPORTED_DIRECT_DIRECTION')
        return a,b

    def call(self,path,p=None):
        try:
            if path=='/health': return 200,{'ok':True,'service':'AfriTranslate','stage':SCHEMA14,'development_only':True}
            if path=='/ready': return 200,{'ok':True,'model_id':self.model_id,'direct_directions':len(self.routes),'development_only':True,'production_approved':False}
            if path=='/v1/languages':
                return 200,{'ok':True,'model_id':self.model_id,'languages':sorted({x for r in self.routes for x in r.split('-')}),
                            'directions':list(self.routes),'pivot_enabled':False}
            if not isinstance(p,dict): raise Reject14(422,'JSON_OBJECT_REQUIRED')
            src,tgt=self.direction(p)
            allowed={'src','tgt'}
            if path=='/v1/qa':
                if set(p)-allowed-{'source','target'}: raise Reject14(422,'UNKNOWN_FIELD')
                a,b=p.get('source'),p.get('target')
                if not all(isinstance(x,str) and x.strip() and len(x)<=LIMIT_TEXT for x in (a,b)):
                    raise Reject14(422,'INVALID_TEXT')
                q=summary14(self.review(a,b,src=src,tgt=tgt,model_id=self.model_id))
                if q['hard_holds']: raise Reject14(422,'QA_HOLD',q)
                return 200,{'ok':True,'qa':q,'source_evidence':'caller_supplied_text'}
            if path=='/v1/translate':
                if set(p)-allowed-{'text'}: raise Reject14(422,'UNKNOWN_FIELD')
                t=p.get('text')
                if not isinstance(t,str) or not t.strip() or len(t)>LIMIT_TEXT:
                    raise Reject14(422,'INVALID_TEXT')
                filename,data='input.txt',t.encode('utf8')
            elif path=='/v1/document':
                if set(p)-allowed-{'filename','content_base64'}: raise Reject14(422,'UNKNOWN_FIELD')
                filename,encoded=p.get('filename'),p.get('content_base64')
                if (not isinstance(filename,str) or not filename or len(filename)>180
                   or Path(filename).name!=filename or '\\' in filename or '\x00' in filename):
                    raise Reject14(422,'INVALID_FILENAME')
                if not isinstance(encoded,str) or len(encoded)>4*((LIMIT_FILE+2)//3):
                    raise Reject14(413,'DOCUMENT_SIZE_LIMIT')
                try: data=base64.b64decode(encoded,validate=True)
                except (ValueError,binascii.Error): raise Reject14(422,'INVALID_BASE64')
            else: raise Reject14(404,'NOT_FOUND')
            ext=validate_file14(filename,data)
            # Serialize native model access. No customer caching/Drive writes.
            if not self.lock.acquire(blocking=False): raise Reject14(429,'INFERENCE_BUSY')
            try:
                try:
                    out,meta,qa=self.processor(filename,data,src,tgt,backend=self.backend,model_id=self.model_id)
                except ValueError: raise Reject14(422,'PROCESSING_HOLD')
                except Exception: raise Reject14(503,'NATIVE_PROCESSING_UNAVAILABLE')
            finally: self.lock.release()
            q=summary14(qa)
            if q['hard_holds']: raise Reject14(422,'QA_HOLD',q)
            result={'ok':True,'model_id':self.model_id,'src':src,'tgt':tgt,'qa':q,
                    'native_calls':meta.get('native_calls',0),'review_required':True,'production_approved':False}
            if isinstance(out,bytes):
                result['document']={'format':ext[1:],'content_base64':base64.b64encode(out).decode('ascii')}
            elif isinstance(out,dict):
                result['translation']=out.get('translation');result['ocr']=out.get('ocr')
            else:
                result['translation']=out
            return 200,result
        except Reject14 as exc: return error14(exc)
        except Exception: return error14(Reject14(503,'SERVICE_UNAVAILABLE'))

