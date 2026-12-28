from pathlib import Path
import json,os,hmac
from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse,FileResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.wsgi import WSGIMiddleware
from .direct import LIMIT_BODY
from .service import engine,fail
UI=Path(__file__).resolve().parents[1]/'frontend'
GET=('health','ready','v1/languages')
POST=('v1/translate','v1/document','v1/qa','v1/export')
def check(path,method,headers):
    wanted='GET' if path in GET else 'POST' if path in POST else ''
    if not wanted:return fail('NOT_FOUND',404)
    if method!=wanted:return fail('METHOD_NOT_ALLOWED',405)
    secret=os.environ.get('AFRI_API_KEY')
    if path not in GET and secret and not hmac.compare_digest(headers.get('Authorization','').encode(),('Bearer '+secret).encode()):
        return fail('ACCESS_REQUIRED',401)
    if method=='POST' and headers.get('Content-Type','').split(';')[0].strip().lower()!='application/json':
        return fail('JSON_REQUIRED',415)

def parse(body):
    if len(body)>LIMIT_BODY:raise OverflowError
    value=json.loads(body)
    if not isinstance(value,dict):raise ValueError
    return value

def make_flask(svc=engine):
    from flask import Flask,request,jsonify
    api=Flask(__name__,static_folder=None)
    api.config['MAX_CONTENT_LENGTH']=LIMIT_BODY
    @api.errorhandler(413)
    def too_large(_):return jsonify(fail('BODY_LIMIT',413)[1]),413
    @api.route('/<path:path>',methods=['GET','POST'])
    def call(path):
        err=check(path,request.method,request.headers)
        try:
            status,obj=err or svc.call(path.split('/')[-1],parse(request.get_data()) if request.method=='POST' else None)
        except (ValueError,RecursionError):status,obj=fail('INVALID_JSON',400)
        return jsonify(obj),status,{'Cache-Control':'no-store'}
    return api

def make_app(svc=engine):
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    app.mount('/flask',WSGIMiddleware(make_flask(svc)))
    @app.api_route('/api/{path:path}',methods=['GET','POST'])
    async def call(path:str,request:Request):
        err=check(path,request.method,request.headers)
        try:
            payload=None
            if not err and request.method=='POST':
                data=bytearray()
                async for chunk in request.stream():
                    if len(data)+len(chunk)>LIMIT_BODY:raise OverflowError
                    data.extend(chunk)
                payload=parse(data)
            status,obj=err or await run_in_threadpool(svc.call,path.split('/')[-1],payload)
        except OverflowError:status,obj=fail('BODY_LIMIT',413)
        except (ValueError,RecursionError):status,obj=fail('INVALID_JSON',400)
        return JSONResponse(obj,status_code=status,headers={'Cache-Control':'no-store'})
    @app.get('/')
    async def home():return FileResponse(UI/'index.html',headers={'Cache-Control':'no-cache'})
    @app.get('/{name}')
    async def asset(name:str):
        if name not in ('app.css','app.js','bridge.js','world.svg','catalog.json','languages.json'):
            return JSONResponse({'error':'Not found'},status_code=404)
        return FileResponse(UI/name)
    return app

def mount(app):
    from .handoff import WorkspaceBridge
    app.mount('/afritranslate',make_app(),name='afritranslate')
    app.add_middleware(WorkspaceBridge)
    return app
