"""Only check new interfaces. A test double establishes wiring, never linguistic quality."""
import unittest,os,base64,io
from unittest.mock import patch
from fastapi.testclient import TestClient
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from afritranslate.backend.app import make_app,mount
from afritranslate.backend.config import LANGS,plan
from afritranslate.backend.service import Engine
from docx import Document

class Wiring(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{'AFRI_API_KEY':''})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.calls=[]
        def translate(s,a,b):
            self.calls.append((a,b))
            return ('Hello' if b=='en' else 'Hola'),{}
        self.e=Engine(lambda:translate)
        self.c=TestClient(make_app(self.e))
        self.addCleanup(self.c.close)

    def test_pairs(self):
        self.assertEqual(sum(len(plan(a,b))==2 for a in LANGS for b in LANGS),42)
        self.assertEqual(sum(len(plan(a,b))==3 for a in LANGS for b in LANGS),420)
        for a in LANGS:
            for b in LANGS:
                if a!=b:self.assertEqual(plan(a,b),plan(b,a)[::-1])

    def test_routes(self):
        for base in ['/api/','/flask/']:
            for key in ['health','ready','v1/languages']:
                self.assertEqual(self.c.get(base+key).status_code,200)
            url=base+'v1/translate'
            self.calls.clear()
            r=self.c.post(url,json=dict(src='fr',tgt='es',text='Le dossier est prêt PO-128. $75 [1].'))
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(self.calls,[('fr','en'),('en','es')])
            self.assertIn('$75 [1]',r.json()['translation'])
            self.assertTrue(r.json()['experimental'])
            self.assertEqual(self.c.post(url,json=dict(src='xx',tgt='es',text='Bonjour')).status_code,422)
            self.assertEqual(self.c.post(base+'v1/qa',json=dict(src='en',tgt='fr',source='See [1]',target='Voir')).status_code,422)
            self.assertEqual(self.c.post(url,content='bad').status_code,415)
            self.assertEqual(self.c.post(url,json=[]).status_code,400)
            with patch.dict(os.environ,{'AFRI_API_KEY':'secret'}):
                self.assertEqual(self.c.post(url,json={}).status_code,401)

    def test_document_handoff(self):
        payload=self.c.post('/api/v1/export',json={'text':'Hello PO-128. $75 [1].'}).json()
        r=self.c.post('/flask/v1/document',json=dict(src='en',tgt='es',filename='file.docx',content_base64=payload['content_base64']))
        self.assertEqual(r.status_code,200,r.text)
        file=Document(io.BytesIO(base64.b64decode(r.json()['document']['content_base64'])))
        self.assertIn('Hola PO-128',file.paragraphs[0].text)
        self.assertIn('[1]',r.json()['translation'])

    def test_existing_host(self):
        host=FastAPI()
        @host.get('/api/health')
        def existing():return {'untouched':True}
        mount(host)
        @host.get('/{path:path}')
        def page(path:str):return HTMLResponse('<html><body>Host</body></html>')
        with TestClient(host) as c:
            self.assertTrue(c.get('/api/health').json()['untouched'])
            self.assertEqual(c.get('/afritranslate/api/health').status_code,200)
            for p in ['/','/raymuz/']:self.assertIn('/afritranslate/bridge.js',c.get(p).text)
            self.assertNotIn('bridge.js',c.get('/english').text)
            self.assertIn('AfriTranslate',c.get('/afritranslate/').text)

if __name__=='__main__':unittest.main()
