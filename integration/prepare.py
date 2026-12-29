"""Local packaging only. Reads exact upstream text files. No uploads or remote mutations."""
import ast, json, zipfile, hashlib, os, re, urllib.request, pathlib
from pathlib import Path
HF='raymuz/NLLUniversalProfessionalEditor'
GH='Raymuz/AfriTranslate'
HF_PIN='f15d866625d645997b869913a5b7e3863bd57c35'
GH_PIN='820f2e15565ee78ba1c4bce98887fdb036efe1d0'
FILES=['app.py','requirements.txt','Dockerfile','raymuz_studio/corporate_theme.py','runtime/cell9_v7_2.py','raymuz_studio/ui.py','.dockerignore']
def verify(ok,why):
    if not ok:raise ValueError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def put(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        verify(path.read_bytes()==data,'Preserved conflicting file '+str(path))
        return
    tmp=path.with_name(path.name+'.partial')
    tmp.write_bytes(data)
    os.replace(tmp,path)
    verify(path.read_bytes()==data,'Readback failed '+path.name)
def pack(dst,items):
    tmp=dst.with_suffix('.partial')
    dst.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(tmp,'w') as z:
        for name,data in sorted(items.items()):
            verify(not name.startswith('/') and '..' not in name.split('/') and not name.endswith(('.pt','.env','.bin')),'Unsafe entry')
            z.writestr(zipfile.ZipInfo(name),data,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(tmp) as z:verify(z.testzip() is None,'ZIP integrity')
    if dst.exists():
        verify(tmp.read_bytes()==dst.read_bytes(),'Package differs, prior file retained')
        tmp.unlink()
    else:os.replace(tmp,dst)
def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'AfriTranslate-preparation','Cache-Control':'no-cache'})
    with urllib.request.urlopen(req,timeout=30) as response:
        data=response.read(4_000_001)
        verify(len(data)<4_000_001,'Unexpected source size')
        return data
def audit(destination,read=fetch):
    status={}
    snapshot={}
    try:
        obj=json.loads(read('https://huggingface.co/api/spaces/'+HF))
        runtime=obj.get('runtime') or {}
        status['hf_head']=obj['sha']
        status['runtime_revision']=runtime.get('sha') or runtime.get('revision')
        status['runtime_state']=runtime.get('stage')
        verify(obj['sha']==HF_PIN,'Space changed since inspected revision')
        for name in FILES:
            p=destination/'private'/'rollback'/HF_PIN/name
            if not p.is_file():put(p,read('https://huggingface.co/spaces/'+HF+'/resolve/'+HF_PIN+'/'+name))
            snapshot[name]=p.read_bytes()
        status['upstream_sha256']={k:sha(v) for k,v in snapshot.items()}
    except Exception as ex:
        status['space_read_error']=str(ex)[:170]
    try:
        status['github_head']=json.loads(read('https://api.github.com/repos/'+GH+'/commits/main'))['sha']
    except Exception as ex:status['github_read_error']=str(ex)[:170]
    return status,snapshot
def patch(snapshot):
    src=snapshot['app.py'].decode()
    docker=snapshot['Dockerfile'].decode()
    req=snapshot['requirements.txt'].decode()
    verify('path="/raymuz"' in src and 'path="/english"' in src and 'app.mount("/api"' in src,
           'Unexpected existing mounts')
    anchor='app = gr.mount_gradio_app(app, nll.NLL_APP, path="/", css=nll.CELL9_CSS)'
    verify(src.count(anchor)==1 and 'afritranslate' not in src.lower(),'Unexpected host or translator already present')
    code='from afritranslate.backend.app import mount as mount_afritranslate\napp = mount_afritranslate(app)\n'
    src=src.replace(anchor,code+anchor)
    ast.parse(src)
    verify('python:3.11' in docker and docker.count('COPY . .')==1 and 'app:app' in docker,'Docker baseline changed')
    docker=docker.replace('COPY . .','RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-all && rm -rf /var/lib/apt/lists/*\nCOPY . .')
    verify(all(x in req for x in ('torch','PyMuPDF','Flask','fastapi','python-docx','python-pptx','transformers')),'Dependency drift')
    req+='\n# AfriTranslate native checkpoint reader\ntokenizers>=0.22,<0.23\nhuggingface-hub>=0.34,<1\ntorch>=2.6,<3\n'
    return {'app.py':src.encode(),'Dockerfile':docker.encode(),'requirements.txt':req.encode()}
def prepare(source,destination,read=fetch):
    status,snapshot=audit(destination,read)
    package={p.relative_to(source).as_posix():p.read_bytes() for p in source.rglob('*') if p.is_file() and
        '__pycache__' not in p.parts and (p.relative_to(source).parts[0] in ['afritranslate','tests','integration'] or
        p.name in ['README.md','Dockerfile','requirements.txt','LICENSE','COUNTRYINFO_LICENSE','.dockerignore','.gitignore','ROLLBACK.md','NOTICES.md'])}
    verify('afritranslate/frontend/index.html' in package and 'afritranslate/backend/service.py' in package,'Incomplete source')
    status.update(github=GH,space=HF,published=False,release_approved=False,base_space=HF_PIN,base_github=GH_PIN)
    builds={'GitHub_candidate.zip':package}
    addon={k:v for k,v in package.items() if k.startswith('afritranslate/')}
    for name in ['LICENSE','COUNTRYINFO_LICENSE','NOTICES.md','ROLLBACK.md']:
        addon['afritranslate/'+name]=package[name]
    if 'space_read_error' not in status:
        try:
            addon.update(patch(snapshot))
            builds['Space_overlay.zip']=addon
            status['space_overlay']='PREPARED_FOR_REVIEW'
        except Exception as ex:status['space_read_error']=str(ex)[:170]
    if 'space_read_error' in status:
        builds['Space_addon_only.zip']=addon
        status['space_overlay']='AWAITING_VERIFIED_HOST'
    status['github_matches']=status.get('github_head')==GH_PIN
    status['packages']={}
    for name,files in builds.items():
        path=destination/name
        pack(path,files)
        status['packages'][name]=sha(path.read_bytes())
    status['remaining']=['Verify live runtime revision, unmodified editor and studio, and real handoffs',
        'Independent quality improvement, full language regression, pivot and protected-content evidence',
        'Private model access, redistribution rights and target resource review',
        'Build and smoke test exact candidate in staging before any authorized publication']
    return status
