"""Stage 12: document structure, image OCR, protected content and resumable translation.
Execute in the notebook namespace containing translate(text, src, tgt).
No training or deployment. Customer document caching is opt-in.
"""
import io, os, re, csv, json, hashlib, shutil, subprocess
from pathlib import Path
from collections import OrderedDict
from PIL import Image, ImageOps, ImageEnhance, ImageFilter
from docx import Document
from pptx import Presentation
import pymupdf as fitz  # PyMuPDF

STAGE12_VERSION = "STAGE12_R2"
SUPPORTED = {'.txt','.docx','.pptx','.pdf','.png','.jpg','.jpeg','.webp','.tif','.tiff','.bmp'}
MAX_INPUT_BYTES = 100 * 1024 * 1024
MAX_PAGES = 300
MAX_PIXELS = 20_000_000
# Conservative character segments; actual native token limits remain the backend's responsibility.
MAX_CHARS = 160
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
XML_SPACE = '{http://www.w3.org/XML/1998/namespace}space'
PROTECTED = re.compile(
    r'\$\$[^$\n]+\$\$|\\\([^\n]*?\\\)|\\\[[\s\S]*?\\\]|'
    r'\$(?!\s*\d)[^$\n]+\$|https?://[^\s<>]+|www\.[^\s<>]+|'
    r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|'
    r'\{\{[^{}\n]+\}\}|\[\[[^\[\]\n]+\]\]|<[^<>\n]+>|'
    r'\b(?:[A-Za-z]+[-_]){1,4}\d[\w-]*\b|'
    r'(?<!\w)[A-Za-z](?:\s*[_^]\s*\w+)?\s*=[^\n;,.!?]+|'
    r'(?<!\w)(?:[$€£¥]\s*)?[+−-]?\d+(?:[.,:/-]\d+)*(?:\s?(?:%|[A-Z]{3}\b))?(?!\w)'
)
# Tesseract language codes are distinct from AfriTranslate route codes.
OCR_LANGS = {'en':'eng','es':'spa','fr':'fra','de':'deu','pt':'por','it':'ita','ar':'ara','am':'amh',
             'hi':'hin','ja':'jpn','ko':'kor','zh':'chi_sim','ru':'rus','sw':'swa','ha':'hau',
             'yo':'yor','ig':'ibo','so':'som','zu':'zul','ace':'ace','bjn':'bjn','bug':'bug'}

def _hash(data): return hashlib.sha256(data).hexdigest()

def _atomic_json(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.partial')
    with temp.open('w',encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.flush();os.fsync(f.fileno())
    os.replace(temp,path)

def _backend(backend):
    fn=backend if backend is not None else globals().get('translate')
    if not callable(fn): raise RuntimeError('Run the native AfriTranslate model/translate() cell first.')
    return fn

class Stage12Session:
    def __init__(self, src, tgt, backend=None, checkpoint_dir=None, model_id=None, protected_terms=()):
        self.src=src; self.tgt=tgt; self.backend=_backend(backend)
        self.cache=Path(checkpoint_dir) if checkpoint_dir is not None else None
        if self.cache is not None and not model_id:
            raise ValueError('Provide the exact checkpoint SHA/revision as model_id when enabling private translation caching.')
        self.model_id=model_id
        terms=[re.escape(x) for x in protected_terms if isinstance(x,str) and x]
        self.pattern=re.compile('|'.join(sorted(terms,key=len,reverse=True)+[PROTECTED.pattern])) if terms else PROTECTED
        self.report={'version':STAGE12_VERSION,'native_calls':0,'cached_segments':0,'protected_spans':0,
                     'translated_groups':0,'skipped_complex_paragraphs':0,'warnings':[],
                     'exact_layout_guaranteed':False,'translation_cache_enabled':self.cache is not None}
    def warn(self, msg):
        if msg not in self.report['warnings']:self.report['warnings'].append(msg)
    def call(self, text):
        if not text.strip():return text
        key=_hash(json.dumps([STAGE12_VERSION,self.model_id,self.src,self.tgt,text],ensure_ascii=False).encode('utf8'))
        path=self.cache/(key+'.json') if self.cache is not None else None
        if path is not None and path.is_file():
            obj=json.loads(path.read_text(encoding='utf8'))
            if obj.get('key')==key and isinstance(obj.get('translation'),str) and obj['translation'].strip():
                self.report['cached_segments']+=1;return obj['translation']
            raise ValueError('Invalid saved translation segment: '+str(path))
        result=self.backend(text,self.src,self.tgt)
        output=result[0] if isinstance(result,(tuple,list)) else result
        if not isinstance(output,str) or not output.strip():
            raise ValueError('Native translator returned no text for a nonempty segment.')
        self.report['native_calls']+=1
        if path is not None:_atomic_json(path,{'key':key,'translation':output})
        return output
    def text(self, text):
        # Preserve newlines, designated immutable spans and boundary whitespace.
        def ordinary(chunk):
            out=[]
            while chunk:
                if len(chunk)>MAX_CHARS:
                    cut=max(chunk.rfind(' ',0,MAX_CHARS+1),chunk.rfind('\t',0,MAX_CHARS+1))
                    if cut<=0:cut=MAX_CHARS
                else:cut=len(chunk)
                part=chunk[:cut];chunk=chunk[cut:]
                if not part.strip() or not any(c.isalpha() for c in part):out.append(part);continue
                a=len(part)-len(part.lstrip());b=len(part.rstrip())
                out.append(part[:a]+self.call(part[a:b]).strip()+part[b:])
            return ''.join(out)
        result=[]
        for line in re.split(r'(\r\n|\r|\n)',text):
            if line in ('\r\n','\r','\n'):result.append(line);continue
            pos=0
            for match in self.pattern.finditer(line):
                result.append(ordinary(line[pos:match.start()]));result.append(match.group())
                self.report['protected_spans']+=1;pos=match.end()
            result.append(ordinary(line[pos:]))
        return ''.join(result)

def enhance(im):
    """Low-light variant; never overwrites the original image."""
    im=ImageOps.exif_transpose(im).convert('L')
    im=ImageOps.autocontrast(im,cutoff=1)
    return ImageEnhance.Contrast(im).enhance(1.6).filter(ImageFilter.SHARPEN)

def _bounded_image(im):
    im=ImageOps.exif_transpose(im).convert('RGB')
    if im.width*im.height>MAX_PIXELS:
        scale=(MAX_PIXELS/(im.width*im.height))**0.5
        im.thumbnail((max(1,int(im.width*scale)),max(1,int(im.height*scale))))
    return im

def _ocr_language(src, explicit=None, allow_fallback=True):
    exe=shutil.which('tesseract')
    if not exe:raise RuntimeError('Install Tesseract in Colab: !apt-get -qq install tesseract-ocr')
    listing=subprocess.run([exe,'--list-langs'],capture_output=True,text=True,check=True,timeout=30).stdout.splitlines()
    available={x.strip() for x in listing if x.strip() and not x.startswith('List of')}
    base=src.lower().split('_')[0].split('-')[0]
    codes=explicit or OCR_LANGS.get(base,base)
    if all(c in available for c in codes.split('+')):return exe,codes,None
    if not allow_fallback or 'eng' not in available:raise RuntimeError(f'OCR language {codes} is not installed; available: {sorted(available)}')
    return exe,'eng',f'OCR language {codes} unavailable; English fallback is not equivalent and requires review.'

def _ocr_variant(im,exe,lang):
    b=io.BytesIO();im.save(b,format='PNG')
    proc=subprocess.run([exe,'stdin','stdout','-l',lang,'--psm','3','tsv'],input=b.getvalue(),
                        capture_output=True,timeout=180)
    if proc.returncode:raise RuntimeError('Tesseract OCR failed: '+proc.stderr.decode('utf8','replace')[:500])
    lines=OrderedDict(); confidences=[]
    for row in csv.DictReader(io.StringIO(proc.stdout.decode('utf8','replace')),delimiter='\t'):
        word=(row.get('text') or '').strip()
        try: conf=float(row.get('conf','-1'))
        except ValueError:continue
        if not word or conf<0:continue
        k=tuple(row.get(x) for x in ('block_num','par_num','line_num'))
        lines.setdefault(k,[]).append(word);confidences.append(conf)
    return {'text':'\n'.join(' '.join(v) for v in lines.values()),'mean_confidence':round(sum(confidences)/max(1,len(confidences)),2),'words':len(confidences)}

def _ocr_image(im,src,ocr_lang=None,allow_fallback=True):
    exe,lang,warning=_ocr_language(src,ocr_lang,allow_fallback)
    base=_bounded_image(im)
    variants=[]
    for name,variant in [('original',base),('low_light_enhanced',enhance(base))]:
        result=_ocr_variant(variant,exe,lang);result['variant']=name;variants.append(result)
    # Confidence is not calibrated probability; weight it by evidence coverage.
    best=max(variants,key=lambda x:x['mean_confidence']*min(1,x['words']/8) if x['words'] else -1)
    return {'text':best['text'],'ocr_language':lang,'selected_variant':best['variant'],
            'mean_confidence':best['mean_confidence'],'words':best['words'],
            'review_required':bool(warning or best['words']==0 or best['mean_confidence']<60),
            'warning':warning,'candidates':[{k:v for k,v in x.items() if k!='text'} for x in variants]}

def ocr_bytes(data,src='en',ocr_lang=None):
    """Compat helper: return recognized text, including all TIFF frames."""
    with Image.open(io.BytesIO(data)) as im:
        n=getattr(im,'n_frames',1)
        if n>MAX_PAGES:raise ValueError('Image frame limit exceeded.')
        texts=[]
        for i in range(n):
            im.seek(i);texts.append(_ocr_image(im,src,ocr_lang)['text'])
        return '\n\n'.join(texts)

def _style_key(run,ns):
    rp=run.find(ns+'rPr')
    if rp is None:return None
    from lxml import etree
    return etree.tostring(rp,method='c14n')

def _translate_xml_paragraph(p,ns,session):
    # Word complex fields and their result text are not safe to modify blindly.
    if ns==W and any(e.tag in (W+'fldChar',W+'instrText',W+'fldSimple') for e in p.iter()):
        session.report['skipped_complex_paragraphs']+=1
        session.warn('Word complex field paragraphs were preserved, not translated.')
        return
    # Translate adjacent same-format text runs together, without replacing run XML.
    group=[];style=None
    def flush():
        nonlocal group
        if not group:return
        text=''.join(t.text or '' for t in group)
        if text.strip():
            result=session.text(text)
            group[0].text=result
            if result!=result.strip():group[0].set(XML_SPACE,'preserve')
            for t in group[1:]:t.text=''
            session.report['translated_groups']+=1
        group=[]
    for run in p:
        if run.tag!=ns+'r':
            flush()
            # Paragraph properties are not omitted content; non-run inline constructs remain unchanged.
            if run.tag not in (ns+'pPr',ns+'endParaRPr'):
                session.warn('Embedded equations, links, fields or other non-text inline XML were preserved; their text may remain untranslated.')
            continue
        allowed={ns+'rPr',ns+'t'}
        if any(child.tag not in allowed for child in run):
            flush()
            session.warn('Complex text runs (drawings, breaks, tabs, symbols or fields) were preserved.')
            continue
        txt=run.findall(ns+'t')
        if not txt:flush();continue
        key=_style_key(run,ns)
        if group and key!=style:flush()
        style=key;group.extend(txt)
    flush()

def _word_document(data,session):
    doc=Document(io.BytesIO(data))
    # Enumerate real unique package parts, so linked headers and merged cells are not translated twice.
    parts=[]
    for part in doc.part.package.parts:
        name=str(part.partname)
        if name=='/word/document.xml' or re.fullmatch(r'/word/(?:header|footer)\d+\.xml',name):
            parts.append(part)
    for part in parts:
        root=part.element
        for p in list(root.iter(W+'p')):_translate_xml_paragraph(p,W,session)
    out=io.BytesIO();doc.save(out)
    session.report.update({'output_format':'docx','images_retained':'original OOXML design; verify rendered output',
                           'tables_retained':'original OOXML grid','equations_retained':'native equation XML left unchanged',
                           'translated_runs':session.report['translated_groups'],'word_parts':len(parts)})
    session.warn('Mixed-format spans are translated separately; line breaks, pagination and visual fit can change.')
    return out.getvalue(),session.report

def translate_docx(data,src,tgt,backend=None,checkpoint_dir=None,model_id=None,protected_terms=()):
    return _word_document(data,Stage12Session(src,tgt,backend,checkpoint_dir,model_id,protected_terms))

def _ppt_document(data,session):
    deck=Presentation(io.BytesIO(data))
    for slide in deck.slides:
        for p in list(slide.element.iter(A+'p')):_translate_xml_paragraph(p,A,session)
    out=io.BytesIO();deck.save(out)
    session.report.update({'output_format':'pptx','slides':len(deck.slides),'images_retained':'original slide OOXML design',
                           'tables_retained':'original editable table grid','equations_retained':'native non-text XML left unchanged'})
    session.warn('Slide masters, speaker notes and embedded objects are not translated; translated text may overflow.')
    return out.getvalue(),session.report

def _pdf(data,session,ocr_lang,allow_ocr_fallback):
    pages=[];output=[]
    with fitz.open(stream=data,filetype='pdf') as doc:
        if doc.needs_pass:raise ValueError('Encrypted PDF must be unlocked first.')
        if len(doc)>MAX_PAGES:raise ValueError('PDF page limit exceeded; split the document.')
        for i,page in enumerate(doc):
            text=page.get_text('text',sort=True) or ''
            item={'page':i+1,'method':'native_text','characters':len(text),'review_required':False,'tables':[]}
            if len(text.strip())<40:
                # Render scanned and low-text pages at bounded pixel count.
                scale=min(200/72,(MAX_PIXELS/max(1,page.rect.width*page.rect.height))**0.5)
                pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
                with Image.open(io.BytesIO(pix.tobytes('png'))) as im:
                    q=_ocr_image(im,session.src,ocr_lang,allow_ocr_fallback)
                if q['text'].strip() and len(q['text'].strip())>=len(text.strip()):
                    text=q['text'];item['method']='raster_ocr'
                item['ocr']={k:v for k,v in q.items() if k!='text'}
                item['review_required']=q['review_required'] or not text.strip()
            elif page.get_images(full=True):
                item['review_required']=True
                session.warn('Mixed PDF pages have a text layer and images; image-only text may require a separate OCR review.')
            if hasattr(page,'find_tables') and item['method']=='native_text':
                try:
                    raw_tables=[tab.extract() for tab in page.find_tables().tables]
                except Exception as exc:
                    raw_tables=[]
                    item['review_required']=True;session.warn(f'Page {i+1}: automatic table detection failed ({type(exc).__name__}).')
                for cells in raw_tables:
                    item['tables'].append({'rows':len(cells),'cells':[[session.text(str(c)) if c is not None else None for c in row] for row in cells]})
            elif item['method']=='raster_ocr':
                session.warn('OCR pages return extracted text; scanned table cell boundaries and image equations are not certified.')
            item['characters']=len(text)
            if not text.strip():item['review_required']=True;session.warn(f'Page {i+1}: no reliable text recovered.')
            output.append(session.text(text) if text.strip() else f'[PAGE {i+1}: OCR/TEXT REVIEW REQUIRED]')
            pages.append(item)
    session.report.update({'output_format':'text','pages':pages,'review_required':any(p['review_required'] for p in pages),
                           'original_pdf_unchanged':True,'layout_preserved':False,'table_metadata':'Best-effort native PDF table extraction; scanned grids unverified.'})
    session.warn('PDF output is translated extracted text, not a reconstructed layout-preserving PDF. Native PDF math extraction is not guaranteed.')
    return '\n\n'.join(output),session.report

def process_file(name,data,src,tgt,*,backend=None,checkpoint_dir=None,model_id=None,protected_terms=(),ocr_lang=None,allow_ocr_fallback=True):
    """Compatible (result, metadata) contract. DOCX/PPTX bytes, PDF/TXT text,
    image dictionary. checkpoint_dir is opt-in and contains translated text.
    """
    ext=Path(name).suffix.lower()
    if ext not in SUPPORTED:raise ValueError('Unsupported file type: '+ext)
    if not isinstance(data,(bytes,bytearray)) or not data:raise ValueError('Provide nonempty file bytes.')
    if len(data)>MAX_INPUT_BYTES:raise ValueError('Input exceeds 100 MiB; split the document.')
    digest_before=_hash(data)
    session=Stage12Session(src,tgt,backend,checkpoint_dir,model_id,protected_terms)
    session.report.update({'source_sha256':digest_before,'input_format':ext,'source_bytes':len(data)})
    if ext=='.docx': result,meta=_word_document(data,session)
    elif ext=='.pptx':result,meta=_ppt_document(data,session)
    elif ext=='.txt':
        result=session.text(data.decode('utf-8-sig'));session.report['output_format']='text';meta=session.report
    elif ext=='.pdf':result,meta=_pdf(data,session,ocr_lang,allow_ocr_fallback)
    else:
        frames=[]
        with Image.open(io.BytesIO(data)) as im:
            if getattr(im,'n_frames',1)>MAX_PAGES:raise ValueError('Image frame limit exceeded.')
            for i in range(getattr(im,'n_frames',1)):
                im.seek(i);frames.append(_ocr_image(im,src,ocr_lang,allow_ocr_fallback))
        text='\n\n'.join(x['text'] for x in frames)
        result={'ocr':text,'translation':session.text(text) if text.strip() else '',
                'original_image_bytes':len(data),'original_image_sha256':digest_before}
        session.report.update({'output_format':'image_ocr_text','low_light_enhancement':True,
            'original_image_preserved_in_memory':True,'frames':[{k:v for k,v in x.items() if k!='text'} for x in frames],
            'review_required':any(x['review_required'] for x in frames)})
        meta=session.report
    if _hash(data)!=digest_before:raise IOError('Source bytes unexpectedly modified.')
    meta['review_required']=bool(meta.get('review_required') or meta['warnings'])
    meta['original_input_unchanged']=True
    return result,meta

"""AfriTranslate Stage 13: document QA, evidence audit, source-overlap
screening, reference boundaries and independent-review workflow.
No model changes. No online plagiarism search. Not ISO certification.
Execute in notebook namespace with Stage 12 process_file and native translate.
"""
import io, re, json, hashlib, os, unicodedata
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

STAGE13_VERSION='STAGE13_R1'
W13='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
A13='{http://schemas.openxmlformats.org/drawingml/2006/main}'
M13='{http://schemas.openxmlformats.org/officeDocument/2006/math}'
R13='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
NUM13=re.compile(r'(?<!\w)(?:[$€£¥]\s*)?[+−-]?\d+(?:[.,:/-]\d+)*(?:\s?(?:%|[A-Z]{3}\b))?(?!\w)')
LINK13=re.compile(r'https?://[^\s<>]+|www\.[^\s<>]+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}',re.I)
CITE13=re.compile(r'\[\d+(?:\s*[,;–-]\s*\d+)*\]|\b[A-ZÀ-ÖØ-Þ][\w’\'-]+(?:\s+et al\.)?\s*\(\d{4}[a-z]?\)|\([^()\n]{1,75},\s*\d{4}[a-z]?\)|\b10\.\d{4,9}/[^\s<>]+',re.UNICODE)
MARK13=re.compile(r'\{\{[^{}\n]+\}\}|\[\[[^\[\]\n]+\]\]|\b(?:[A-Za-z]+[-_]){1,4}\d[\w-]*\b|<[^<>\n]+>')
EQ13=re.compile(r'\$\$[^$]+\$\$|\\\([^\n]*?\\\)|\\\[[\s\S]*?\\\]|\$(?!\s*\d)[^$\n]+\$|(?<!\w)[A-Za-z](?:\s*[_^]\s*\w+)?\s*=\s*[^\n;,.!?]+')
REF13=re.compile(r'^\s*(?:(?:\d+[.)]?|[IVX]+[.)])\s+)?(?:references|bibliography|works cited|références|bibliographie|referencias|bibliografía|literaturverzeichnis|referências|bibliografia|参考文献|参考資料)\s*[:.]?\s*$',re.I)
CHECKLIST13=('semantic_adequacy','target_language_fluency','completeness','terminology','numbers_and_equations','citations_and_reference_boundaries','layout_and_ocr_uncertainty','overlap_flags_and_source_permissions')

def _qa13_now():return datetime.now(timezone.utc).isoformat()
def _qa13_hash(x):
    if not isinstance(x,bytes):x=str(x).encode('utf-8')
    return hashlib.sha256(x).hexdigest()
def _qa13_json(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def _qa13_atomic(p, obj):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    q=p.with_name(p.name+'.partial')
    with q.open('w',encoding='utf8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
    os.replace(q,p)
def _qa13_norm(t):return ' '.join(unicodedata.normalize('NFC',t).split())
def _qa13_counts(regex,t):return Counter(_qa13_norm(x.group().rstrip('.,;:')) for x in regex.finditer(t))
def _qa13_diff(a,b):
    # Persist hashes and counts only; no raw source values.
    return {'missing_count':sum((a-b).values()),'added_count':sum((b-a).values()),
            'missing_token_hashes':[{'sha256':_qa13_hash(k),'count':n} for k,n in sorted((a-b).items())],
            'added_token_hashes':[{'sha256':_qa13_hash(k),'count':n} for k,n in sorted((b-a).items())]}

def _qa13_bibliography(text):
    lines=text.splitlines()
    hits=[i for i,line in enumerate(lines) if REF13.fullmatch(line)]
    if not hits:return {'detected':False,'body':text,'entries':[]}
    i=hits[-1]
    return {'detected':True,'body':'\n'.join(lines[:i]),'entries':[_qa13_norm(x) for x in lines[i+1:] if x.strip()]}

def _qa13_shingles(text,n=5):
    # Simple same-language lexical evidence, not translated plagiarism detection.
    tokens=re.findall(r'\w+',unicodedata.normalize('NFKC',text).casefold(),re.UNICODE)
    return {tuple(tokens[i:i+n]) for i in range(max(0,len(tokens)-n+1))}

def stage13_overlap_screen(text,references=None):
    """Compare body against only the explicitly supplied same-language text corpus.
    No external search, attribution judgment or plagiarism certification.
    """
    if references is None:references={}
    if not isinstance(references,dict):raise TypeError('references must be {source_id: text}')
    body=_qa13_bibliography(text)['body'];a=_qa13_shingles(body)
    hits=[]
    for name,ref in references.items():
        if not isinstance(ref,str):raise TypeError('reference must contain text')
        b=_qa13_shingles(_qa13_bibliography(ref)['body']);n=len(a&b)
        hits.append({'reference_id_sha256':_qa13_hash(name),'reference_text_sha256':_qa13_hash(ref),
                     'shared_5grams':n,'output_5gram_overlap':round(n/max(1,len(a)),4),
                     'review_flag':n>=3 and n/max(1,len(a))>=0.20})
    return {'status':'SCREENED_SUPPLIED_CORPUS' if references else 'NOT_SCREENED_NO_REFERENCE_CORPUS',
            'reference_count':len(references),'output_unique_5grams':len(a),'matches':hits,
            'scope':'Supplied same-language references only; bibliography excluded where recognized; no cross-language plagiarism detection or originality certification.'}

def stage13_review(source,target,*,src,tgt,model_id=None,stage12_metadata=None,
                   source_units=None,target_units=None,references=None,protected_terms=(),
                   source_traceable=True,structure_evidence=None):
    """Returns a redacted QA report. Never auto-approves a document."""
    if not isinstance(source,str) or not isinstance(target,str):raise TypeError('source and target must be strings')
    meta=stage12_metadata or {};gates={};flags=[]
    def gate(name,status,details):gates[name]={'status':status,'details':details}
    for name,regex in [('NUMERIC_CONTENT',NUM13),('URL_EMAIL',LINK13),('CITATION_MARKERS',CITE13),('PLACEHOLDERS_AND_IDS',MARK13),('TEXT_EQUATIONS',EQ13)]:
        a=_qa13_counts(regex,source);b=_qa13_counts(regex,target);diff=_qa13_diff(a,b)
        gate(name,'HOLD' if diff['missing_count'] or diff['added_count'] else 'PASS',diff)
    terms=Counter()
    for term in protected_terms:
        if not isinstance(term,str) or not term:raise ValueError('Protected terms must be nonempty strings')
        terms[term]+=1
    a=Counter({k:source.count(k) for k in terms});b=Counter({k:target.count(k) for k in terms})
    d=_qa13_diff(a,b);gate('CUSTOM_PROTECTED_TERMS','HOLD' if d['missing_count'] or d['added_count'] else 'PASS',d)
    sb=_qa13_bibliography(source);tb=_qa13_bibliography(target)
    if sb['detected']:
        same=tb['detected'] and sb['entries']==tb['entries']
        gate('REFERENCE_BOUNDARIES','PASS' if same else 'HOLD',{'source_boundary_detected':True,'target_boundary_detected':tb['detected'],
            'source_entries':len(sb['entries']),'target_entries':len(tb['entries']),'exact_normalized_bibliography_preserved':same})
    else:gate('REFERENCE_BOUNDARIES','REVIEW',{'source_boundary_detected':False,'target_boundary_detected':tb['detected'],'note':'Heading detection is limited; reviewer must confirm reference boundaries if applicable.'})
    if source_units is not None or target_units is not None:
        if source_units is None or target_units is None:raise ValueError('Both unit lists are required')
        missing=sum(bool(s.strip()) and (i>=len(target_units) or not target_units[i].strip()) for i,s in enumerate(source_units))
        mismatch=len(source_units)!=len(target_units)
        gate('UNIT_COMPLETENESS','HOLD' if missing or mismatch else 'PASS',{'source_units':len(source_units),'target_units':len(target_units),'blank_target_units':missing,'unit_count_mismatch':mismatch})
    else:gate('UNIT_COMPLETENESS','REVIEW',{'note':'No exact unit mapping available; inspect source-to-target completeness.'})
    ratio=len(target.strip())/max(1,len(source.strip()))
    if not source.strip() or not target.strip():gate('TEXT_COMPLETENESS','HOLD',{'source_chars':len(source),'target_chars':len(target)})
    else:gate('TEXT_COMPLETENESS','REVIEW' if ratio<0.35 or ratio>3.0 else 'PASS',{'source_chars':len(source),'target_chars':len(target),'character_ratio':round(ratio,3),'note':'Length ratio is an omission/addition heuristic, not semantic adequacy.'})
    source_overlap=_qa13_shingles(source);target_overlap=_qa13_shingles(target)
    copy_ratio=len(source_overlap&target_overlap)/max(1,len(target_overlap))
    copied=(src!=tgt and _qa13_norm(source)==_qa13_norm(target) and any(c.isalpha() for c in source))
    gate('SOURCE_COPY_SIGNAL','REVIEW' if copied or (src!=tgt and len(target_overlap)>=3 and copy_ratio>=.5) else 'PASS',
         {'identical_source_target':copied,'shared_source_5gram_ratio':round(copy_ratio,4),'note':'Shared names, formulae and citations can be legitimate.'})
    overlap=stage13_overlap_screen(target,references)
    gate('OVERLAP_SCREEN','REVIEW' if not references or any(x['review_flag'] for x in overlap['matches']) else 'PASS',overlap)
    gate('SOURCE_TRACEABILITY','PASS' if source_traceable is True else ('REVIEW' if source_traceable=='manual' else 'HOLD'),{'exact_extracted_source_available':source_traceable is True,'caller_transcript_requires_manual_validation':source_traceable=='manual'})
    if structure_evidence is None:gate('DOCUMENT_STRUCTURE','REVIEW',{'note':'No editable package structure comparison supplied.'})
    else:
        same=structure_evidence['source']==structure_evidence['target']
        gate('DOCUMENT_STRUCTURE','PASS' if same else 'HOLD',{'structure_match':same,**structure_evidence})
    ocr_review=any(p.get('review_required') for p in meta.get('pages',[])) or any(f.get('review_required') for f in meta.get('frames',[]))
    gate('OCR_AND_LAYOUT','REVIEW' if ocr_review or meta.get('review_required') or not meta.get('exact_layout_guaranteed',False) else 'PASS',
        {'ocr_review_flag':bool(ocr_review),'layout_exact_guaranteed':bool(meta.get('exact_layout_guaranteed',False)),
         'stage12_warn_count':len(meta.get('warnings',[]))})
    gate('SEMANTIC_AND_LANGUAGE_REVIEW','REVIEW',{'note':'Human bilingual review required; no invented semantic score or language-ID result.'})
    hard=[k for k,v in gates.items() if v['status']=='HOLD']
    review=[k for k,v in gates.items() if v['status']=='REVIEW']
    return {'stage':STAGE13_VERSION,'review_id':uuid4().hex,'created_at':_qa13_now(),'model_id':model_id,
            'source_language':src,'target_language':tgt,'source_sha256':_qa13_hash(source),'target_sha256':_qa13_hash(target),
            'gates':gates,'hard_holds':hard,'manual_review_gates':review,'status':'HOLD_CORRECTION_REQUIRED' if hard else 'HUMAN_REVIEW_REQUIRED',
            'document_approved':False,'production_approved':False,
            'limitations':'Automated checks are evidence only; no plagiarism finding, semantic certification, legal/ISO certification or production approval.'}

def _qa13_office(data,ext):
    from zipfile import ZipFile
    from lxml import etree
    units=[];structure={'parts':[],'paragraphs':0,'tables':0,'cells':0,'images':0,'equation_hashes':[],'hyperlink_hashes':[]}
    with ZipFile(io.BytesIO(data)) as z:
        names=z.namelist()
        if ext=='.docx':
            parts=sorted(x for x in names if x=='word/document.xml' or re.fullmatch(r'word/(?:header|footer)\d+\.xml',x))
            ptag=W13+'p';ttag=W13+'t';table=W13+'tbl';cell=W13+'tc';image=W13+'drawing'
        else:
            parts=sorted((x for x in names if re.fullmatch(r'ppt/slides/slide\d+\.xml',x)),key=lambda x:int(re.search(r'(\d+)\.xml$',x).group(1)))
            ptag=A13+'p';ttag=A13+'t';table=A13+'tbl';cell=A13+'tc';image='{http://schemas.openxmlformats.org/presentationml/2006/main}pic'
        for part in parts:
            root=etree.fromstring(z.read(part),parser=etree.XMLParser(resolve_entities=False,no_network=True))
            ps=list(root.iter(ptag));structure['paragraphs']+=len(ps);structure['parts'].append(part)
            structure['tables']+=len(list(root.iter(table)));structure['cells']+=len(list(root.iter(cell)));structure['images']+=len(list(root.iter(image)))
            for p in ps:units.append(''.join(x.text or '' for x in p.iter(ttag)))
            for ele in root.iter(M13+'oMath'):
                structure['equation_hashes'].append(_qa13_hash(etree.tostring(ele,method='c14n')))
        media_prefix='word/media/' if ext=='.docx' else 'ppt/media/'
        structure['media_hashes']=sorted(_qa13_hash(z.read(x)) for x in names if x.startswith(media_prefix) and not x.endswith('/'))
        for part in names:
            if not part.endswith('.rels'):continue
            relroot=etree.fromstring(z.read(part),parser=etree.XMLParser(resolve_entities=False,no_network=True))
            for r in relroot:
                if (r.get('Type') or '').endswith('/hyperlink'):
                    structure['hyperlink_hashes'].append(_qa13_hash(r.get('Target','')))
        structure['hyperlink_hashes'].sort()
    return '\n'.join(units),units,structure

def stage13_process_file(name,data,src,tgt,*,backend=None,model_id=None,references=None,
                         protected_terms=(),source_transcript=None,audit_path=None,**stage12_options):
    """Uses Stage12's process_file unchanged. Returns (output, Stage12 metadata, QA report).
    No customer text or output persisted here unless caller explicitly sets Stage12 checkpoint_dir.
    """
    processor=globals().get('process_file')
    if not callable(processor):raise RuntimeError('Load Stage 12 process_file in the same notebook first.')
    ext=Path(name).suffix.lower();source_units=target_units=None;structure=None;traceable=True
    # Derive conservative reference entry protection from original textual input.
    if ext in ('.docx','.pptx'):
        source,source_units,before=_qa13_office(data,ext)
    elif ext=='.txt':source=data.decode('utf-8-sig');source_units=source.splitlines()
    else:source=None
    ref=_qa13_bibliography(source or '')
    terms=list(protected_terms)
    if ref['detected']:
        # Exact entry-level protection is attempted, but formatting fragmentation can
        # prevent it; independent boundary comparison below is mandatory.
        terms.extend(ref['entries'])
    out,meta=processor(name,data,src,tgt,backend=backend,model_id=model_id,protected_terms=terms,**stage12_options)
    if ext in ('.docx','.pptx'):
        target,target_units,after=_qa13_office(out,ext);structure={'source':before,'target':after}
    elif ext=='.txt':target=out;target_units=target.splitlines()
    elif ext=='.pdf':
        target=out
        if source_transcript is not None:
            if not isinstance(source_transcript,str):raise TypeError('source_transcript must be text')
            source=source_transcript
            # Caller transcript is supplied evidence, not proof of Stage12's exact OCR path.
            traceable='manual'
        elif all(p.get('method')=='native_text' for p in meta.get('pages',[])) and meta.get('pages'):
            import pymupdf as fitz
            with fitz.open(stream=data,filetype='pdf') as doc:source='\n\n'.join(p.get_text('text',sort=True) or '' for p in doc)
        else:source='';traceable=False
    else:
        source=out.get('ocr','');target=out.get('translation','')
        # OCR transcript is available, but source image/OCR fidelity still requires manual review.
    qa=stage13_review(source or '',target,src=src,tgt=tgt,model_id=model_id,stage12_metadata=meta,
        source_units=source_units,target_units=target_units,references=references,protected_terms=protected_terms,
        source_traceable=traceable,structure_evidence=structure)
    qa['input_file_sha256']=_qa13_hash(bytes(data));qa['input_extension']=ext
    qa['output_file_or_record_sha256']=_qa13_hash(out if isinstance(out,(bytes,str)) else _qa13_json(out))
    if audit_path is not None:
        stage13_append_event(audit_path,'QA_REPORT',{'review_id':qa['review_id'],'report_sha256':_qa13_hash(_qa13_json(qa)),'status':qa['status']})
    return out,meta,qa

import re, unicodedata as _p13_unicode, re as _p13_re
from pathlib import Path as _P13Path
def install_stage13_protected_patch():
    """Replace only Stage12's session behavior; leave all QA gates untouched."""
    base = globals()['Stage12Session']
    if getattr(base, '_p13_boundary_fix', False):
        return base
    original = globals()['PROTECTED']
    citation = globals()['CITE13']
    max_chars = globals()['MAX_CHARS']

    def edge_atom(c):
        # Keep punctuation, symbols and spacing out of the decoder at span boundaries.
        return not (c.isalnum() or _p13_unicode.category(c).startswith('M'))

    class ProtectedBoundarySession(base):
        _p13_boundary_fix = True

        def __init__(self, src, tgt, backend=None, checkpoint_dir=None, model_id=None, protected_terms=()):
            # Old cached translations must not be mistaken for corrected segments.
            cache = _P13Path(checkpoint_dir) / 'STAGE13_R2_BOUNDARIES' if checkpoint_dir is not None else None
            terms = tuple(protected_terms)
            super().__init__(src, tgt, backend, cache, model_id, terms)
            custom = sorted((_p13_re.escape(x) for x in terms if isinstance(x, str) and x), key=len, reverse=True)
            # Exact caller-protected entries first, then whole citation markers, then R2 patterns.
            self.pattern = _p13_re.compile('|'.join(custom + [citation.pattern, original.pattern]), original.flags)
            self.report['protected_boundary_patch'] = 'STAGE13_R2'
            self.report['version'] = 'STAGE12_R2_PLUS_STAGE13_R2_BOUNDARIES'

        def text(self, text):
            def ordinary(chunk, left=False, right=False):
                out = []
                while chunk:
                    if len(chunk) > max_chars:
                        cut = max(chunk.rfind(' ', 0, max_chars + 1), chunk.rfind('\t', 0, max_chars + 1))
                        if cut <= 0:
                            cut = max_chars
                    else:
                        cut = len(chunk)
                    part, chunk = chunk[:cut], chunk[cut:]
                    if not any(c.isalpha() for c in part):
                        out.append(part); left = False; continue
                    a = 0
                    b = len(part)
                    while a < b and (part[a].isspace() or (left and edge_atom(part[a]))):
                        a += 1
                    end_protected = right and not chunk
                    while b > a and (part[b-1].isspace() or (end_protected and edge_atom(part[b-1]))):
                        b -= 1
                    core = part[a:b]
                    result = self.call(core).strip()
                    # At protected-span boundaries, source punctuation is authoritative.
                    # Do not trim internal punctuation or numbers from native output.
                    if left:
                        while result and edge_atom(result[0]):
                            result = result[1:]
                    if end_protected:
                        while result and edge_atom(result[-1]):
                            result = result[:-1]
                    if not result or not any(c.isalpha() for c in result):
                        raise ValueError('Native lexical segment omitted or punctuation-only; human review required.')
                    out.append(part[:a] + result + part[b:])
                    left = False
                return ''.join(out)

            result = []
            for line in _p13_re.split(r'(\r\n|\r|\n)', text):
                if line in ('\r\n', '\r', '\n'):
                    result.append(line); continue
                matches = list(self.pattern.finditer(line))
                if not matches:
                    # Keep behavior unchanged for text with no protected spans.
                    result.append(super().text(line)); continue
                pos = 0
                for index, match in enumerate(matches):
                    result.append(ordinary(line[pos:match.start()], left=index > 0, right=True))
                    result.append(match.group())
                    self.report['protected_spans'] += 1
                    pos = match.end()
                result.append(ordinary(line[pos:], left=True))
            final = ''.join(result)
            # Never silently accept a lost, merged, added or reordered protected span.
            before = [m.group() for m in self.pattern.finditer(text)]
            after = [m.group() for m in self.pattern.finditer(final)]
            if before != after:
                raise ValueError('Exact protected-span sequence mismatch; QA HOLD (no automatic rewriting).')
            return final

    globals()['Stage12Session'] = ProtectedBoundarySession
    return ProtectedBoundarySession

BoundarySession=install_stage13_protected_patch()

def stage13_verify_audit(path):
    p=Path(path)
    if not p.exists():return {'status':'PASS','events':0,'head':'0'*64}
    obj=json.loads(p.read_text(encoding='utf8'));prev='0'*64
    for i,event in enumerate(obj['events']):
        body={k:v for k,v in event.items() if k!='event_hash'}
        if event.get('seq')!=i+1 or event.get('previous_hash')!=prev or event.get('event_hash')!=_qa13_hash(_qa13_json(body)):
            raise ValueError(f'Audit integrity failure at event {i+1}')
        prev=event['event_hash']
    if obj.get('head')!=prev or obj.get('count')!=len(obj['events']):raise ValueError('Audit head or count mismatch')
    return {'status':'PASS','events':len(obj['events']),'head':prev}

def stage13_append_event(path,event_type,payload):
    """Single-writer local/Drive audit chain. Not signed or independently anchored."""
    p=Path(path);verified=stage13_verify_audit(p)
    obj=json.loads(p.read_text(encoding='utf8')) if p.exists() else {'events':[]}
    event={'seq':verified['events']+1,'timestamp':_qa13_now(),'type':event_type,'payload':payload,'previous_hash':verified['head']}
    event['event_hash']=_qa13_hash(_qa13_json(event));obj['events'].append(event);obj['head']=event['event_hash'];obj['count']=len(obj['events'])
    _qa13_atomic(p,obj);stage13_verify_audit(p);return event

