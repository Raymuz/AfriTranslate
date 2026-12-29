from pathlib import Path
import base64, hashlib, io, json, os, re, secrets, subprocess, types, unicodedata
from datetime import datetime, timezone
from importlib import metadata

def sha(x):return hashlib.sha256(x).hexdigest()
def shatext(s):return sha(s.encode('utf8'))
def digest(o):return shatext(json.dumps(o,sort_keys=True,ensure_ascii=False,allow_nan=False))
def read(p):return json.loads(p.read_text(encoding='utf8'))
def need(ok,msg):
    if not ok:raise ValueError(msg)
def clone(fn,ns):
    # Change only the isolated OCR invocation, leaving the accepted R1 globals intact.
    out=types.FunctionType(fn.__code__,ns,fn.__name__,fn.__defaults__,fn.__closure__)
    out.__kwdefaults__=fn.__kwdefaults__
    return out

def numeric(text):
    return re.findall(r'\d+(?:[.,:/-]\d+)*',text)
def normal(text):
    return ' '.join(unicodedata.normalize('NFC',text).split())

def corroborate(ns,im,src,lang,fallback,trace):
    """Check existing OCR against a second page segmentation mode. Refuse ambiguous numbers."""
    from PIL import ImageOps
    original=ns['_ocr_image'](im,src,lang,fallback)
    exe,code,warning=ns['_ocr_language'](src,lang,fallback)
    frame=ns['_bounded_image'](im)
    prepared=ImageOps.autocontrast(frame.convert('L'),cutoff=1)
    if prepared.width<1400 and prepared.width*prepared.height<4000000:
        prepared=prepared.resize((2*prepared.width,2*prepared.height))
    def block(image):
        buf=io.BytesIO()
        image.save(buf,format='PNG')
        res=subprocess.run([exe,'stdin','stdout','-l',code,'--psm','6','tsv'],
                           input=buf.getvalue(),capture_output=True,timeout=180,check=True)
        lines={}
        conf=[]
        for raw in res.stdout.decode('utf8','replace').splitlines()[1:]:
            row=raw.split('\t',11)
            if len(row)!=12 or not row[-1].strip():continue
            try:c=float(row[-2])
            except ValueError:continue
            if c<0:continue
            lines.setdefault(tuple(row[1:5]),[]).append(row[-1].strip())
            conf.append(c)
        return {'text':'\n'.join(' '.join(ws) for ws in lines.values()),
                'mean_confidence':round(sum(conf)/max(len(conf),1),2),'words':len(conf)}
    alt=block(prepared)
    candidates=[original,alt]
    if any(not x['text'].strip() or x['mean_confidence']<60 for x in candidates):
        candidates.append(block(frame))
    trace['ocr_passes'].append([{'characters':len(x['text']),'words':x['words'],
        'confidence':x['mean_confidence'],'numbers':len(numeric(x['text'])),
        'transcript_sha256':shatext(x['text'])} for x in candidates])
    readable=[x for x in candidates if x['words'] and x['mean_confidence']>=60 and x['text'].strip()]
    need(len(readable)>=2,'OCR_INSUFFICIENT_CORROBORATION')
    need(all(numeric(x['text'])==numeric(readable[0]['text']) for x in readable),'OCR_NUMBER_DISAGREEMENT')
    need(all('\ufffd' not in x['text'] for x in readable),'OCR_INVALID_UNICODE')
    # Prefer the original text when read successfully. Keep real line breaks in the transcript.
    selected=readable[0]
    result=dict(original)
    result.update(text=selected['text'],words=selected['words'],mean_confidence=selected['mean_confidence'],
                  selected_variant=original['selected_variant'] if selected is original else 'block_ocr',
                  review_required=True,warning=warning or 'Check recognized text against the original image.')
    return result

def adapted_processor(service,tracebox):
    original=service.processor
    ns=original.__globals__
    base=ns['Stage12Session']
    need(getattr(base,'_p13_boundary_fix',False),'Stage 13 protected boundaries unavailable.')
    def processor(name,data,src,tgt,*,backend,model_id,**options):
        ext=Path(name).suffix.lower()
        if ext not in ('.png','.pdf'):
            return original(name,data,src,tgt,backend=backend,model_id=model_id,**options)
        if ext=='.pdf':
            import pymupdf as fitz
            with fitz.open(stream=data,filetype='pdf') as doc:
                if any((p.get_text('text',sort=True) or '').strip() for p in doc):
                    return original(name,data,src,tgt,backend=backend,model_id=model_id,**options)
        need(not options,'OCR adapter only accepts the standard Stage 14 parameters.')
        trace={'step':'start','ocr_passes':[],'native_attempts':[],'source_units':[]}
        tracebox.clear()
        tracebox.update(trace)
        trace=tracebox
        captured=[]
        transcripts=[]
        def ocr(im,language,lang=None,fallback=True):
            trace['step']='ocr'
            q=corroborate(ns,im,language,lang,fallback,trace)
            captured.append(q['text'])
            return q
        class Session(base):
            def call(self,text):
                # R2 sessions only receive lexical text here. Never strip generated numbers
                # or insert an expected answer. A malformed candidate is rejected in full.
                trace['step']='native_generation'
                def candidate(phrase):
                    ev={'input_sha256':shatext(phrase),'length':len(phrase)}
                    trace['native_attempts'].append(ev)
                    try:
                        out=super(Session,self).call(phrase).strip()
                    except Exception as exc:
                        ev['error_class']=type(exc).__name__
                        if 'returned empty text' in str(exc) or 'returned no text' in str(exc):
                            ev['rejected']='EMPTY'
                            return None
                        raise
                    ev['output_sha256']=shatext(out)
                    if not any(c.isalpha() for c in out) or '\ufffd' in out or '\n' in out or '\r' in out:
                        ev['rejected']='INVALID_LEXICAL_OUTPUT'
                    elif numeric(phrase)!=numeric(out) or [m.group() for m in self.pattern.finditer(phrase)]!=[m.group() for m in self.pattern.finditer(out)]:
                        ev['rejected']='PROTECTED_CONTENT_CHANGED'
                    else:
                        ev['accepted']=True
                        return out
                    return None
                preferred=candidate(text)
                if preferred is not None:return preferred
                # Retry a lexical phrase once with sentence punctuation. Any second
                # candidate must pass the same checks and the full Stage 13 comparison.
                if not re.search(r'[.!?。！？]$',text):
                    alt=candidate(text+'.')
                    if alt is not None:
                        return alt[:-1] if alt.endswith('.') else alt
                words=re.findall(r'\S+',text)
                if 1<len(words)<=5 and all(w.isalpha() for w in words):
                    translated=[]
                    for word in words:
                        out=candidate(word)
                        need(out is not None,'INVALID_LEXICAL_RETRY')
                        translated.append(out)
                    self.warn('Phrase segmentation changed. Bilingual review required.')
                    return ' '.join(translated)
                raise ValueError('NO_VALID_NATIVE_CANDIDATE')
            def text(self,text):
                trace['step']='protected_translation'
                translated=super().text(text)
                need(numeric(text)==numeric(translated),'ORDERED_NUMBER_MISMATCH')
                transcripts.append((text,translated))
                trace['source_units'].append({'source_sha256':shatext(text),'target_sha256':shatext(translated),
                                              'numeric_sequence_preserved':True})
                return translated
        local=dict(ns,Stage12Session=Session,_ocr_image=ocr)
        local['_pdf']=clone(ns['_pdf'],local)
        process=clone(ns['process_file'],local)
        try:
            output,meta=process(name,data,src,tgt,backend=backend,model_id=model_id,allow_ocr_fallback=False)
            trace['step']='source_traceability'
            need(captured and all(x.strip() for x in captured),'EMPTY_OCR_UNIT')
            source='\n\n'.join(captured)
            if ext=='.pdf':
                need(len(meta['pages'])==len(captured)==len(transcripts)
                     and all(p.get('method')=='raster_ocr' for p in meta['pages']),'PDF_OCR_PAGE_MAPPING')
                need(captured==[s for s,t in transcripts],'PDF_TRANSCRIPT_MISMATCH')
                target=output
            else:
                need(output['ocr']==source and len(transcripts)==1 and transcripts[0][0]==source,'PNG_TRANSCRIPT_MISMATCH')
                target=output['translation']
            need(target=='\n\n'.join(t for s,t in transcripts),'TRANSLATION_UNIT_MISMATCH')
            need(numeric(source)==numeric(target),'FINAL_NUMERIC_SEQUENCE_MISMATCH')
            trace['step']='stage13_qa'
            q=service.review(source,target,src=src,tgt=tgt,model_id=model_id,stage12_metadata=meta,
                             source_units=source.splitlines(),target_units=target.splitlines(),source_traceable=True)
            need(q['source_sha256']==shatext(source) and q['target_sha256']==shatext(target),'SOURCE_TARGET_HASH_MISMATCH')
            trace.update(source_sha256=q['source_sha256'],target_sha256=q['target_sha256'],
                         source_traceability=q['gates']['SOURCE_TRACEABILITY']['status'],hard_holds=q['hard_holds'],
                         step='qa_complete',input_sha256=sha(data),pages=len(captured))
            return output,meta,q
        except Exception as exc:
            msg=str(exc)
            trace['exception']=type(exc).__name__
            trace['diagnostic']=msg if re.fullmatch('[A-Z_]{3,100}',msg) else type(exc).__name__
            if isinstance(exc,subprocess.CalledProcessError):trace['exit_code']=exc.returncode
            raise
    return processor

