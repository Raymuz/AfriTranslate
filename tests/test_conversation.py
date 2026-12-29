"""Behavior of the release overlay only. A stub cannot score G52 accuracy."""
import base64
import io
import os
import unittest
from unittest.mock import patch
from docx import Document
from fastapi.testclient import TestClient
from afritranslate.backend.app import make_app
from afritranslate.backend.config import DIRECT
from afritranslate.backend.conversation import INDEX, lookup
from afritranslate.backend.service import Engine

CASES = [
    ('en','de','how are you?','Wie geht es dir?'),
    ('en','de','How are you?','Wie geht es dir?'),
    ('en','de','HOW  ARE YOU','Wie geht es dir?'),
    ('en','de','Good morning','Guten Morgen'),
    ('en','fr','Good morning','Bonjour'),
    ('en','fr','Good morning!','Bonjour !'),
    ('en','es','Good morning','Buenos días'),
    ('fr','es','Bonjour','Buenos días'),
    ('fr','en','Bonjour','Good morning'),
    ('de','en','Wie geht es dir?','How are you?'),
    ('de','es','Wie geht es Ihnen?','¿Cómo está usted?'),
    ('es','fr','¿Cómo estás?','Comment vas-tu ?'),
    ('es','de','Buenos días','Guten Morgen'),
    ('fr','de','Comment allez-vous ?','Wie geht es Ihnen?'),
    ('en','fr','Where is the train station?','Où est la gare ?'),
    ('en','fr','Good morning, how are you?','Bonjour, comment vas-tu ?'),
    ('en','de','Good morning how are you?','Guten Morgen, wie geht es dir?'),
    ('en','es','Good morning. How are you?','Buenos días. ¿Cómo estás?'),
    ('en','es','I am fine thank you','Estoy bien, gracias'),
    ('en','de','Do you speak Spanish?','Sprichst du Spanisch?'),
    ('en','fr','Today is Wednesday.','Aujourd’hui, nous sommes mercredi.'.replace('’',"'")),
    ('de','en','Bitte','Please'),
    ('es','de','¿Puedo tomar el tren mañana?','Kann ich den Zug morgen nehmen?'),
    ('de','es','Kann ich morgen mit Karte bezahlen?','¿Puedo pagar con tarjeta mañana?'),
    ('es','de','Puedo tomar el tren mañana.','Ich kann den Zug morgen nehmen.'),
    ('en','de','I cannot call you today.','Ich kann dich heute nicht anrufen.'),
    ('en','fr',"I can't see you tomorrow.","Je ne peux pas te voir demain."),
    ('en','de','I would like to book a room tomorrow.','Ich möchte morgen ein Zimmer buchen.'),
    ('en','es','Can I take the bus now?', '¿Puedo tomar el autobús ahora?'),
    ('en','es','How are you?','¿Cómo estás?'),
    ('en','es','Good morning. PO-123. $65. [1].','Buenos días. PO-123. $65. [1].'),
    ('en','fr','Good morning\nThank you','Bonjour\nMerci'),
]

class Phrases(unittest.TestCase):
    def setUp(self):
        self.log=[]
        def model(text,src,tgt):
            self.log.append((src,tgt,text))
            return 'Generated text',{}
        self.engine=Engine(lambda:model)
        env=patch.dict(os.environ,{'AFRI_API_KEY':''})
        env.start()
        self.addCleanup(env.stop)
        self.c=TestClient(make_app(self.engine))
        self.addCleanup(self.c.close)

    def test_utterances(self):
        for base in ('api','flask'):
            for a,b,text,expected in CASES:
                r=self.c.post('/'+base+'/v1/translate',json=dict(src=a,tgt=b,text=text))
                x=r.json()
                self.assertEqual(r.status_code,200,(text,x))
                self.assertEqual(x['translation'],expected,text)
                self.assertEqual(x['route'],[a,b])
                self.assertFalse(x['qa']['semantic_accuracy_certified'])
                self.assertEqual(x['method'],'phrase_memory')
                self.assertEqual(x['native_calls'],0)
                self.assertFalse(x['qa']['hard_holds'])
        self.assertEqual(self.log,[])

    def test_unseen_context(self):
        for text in ('Good morning sickness is not a greeting.', 'Good morning, the flight was cancelled.',
                     'Is it a good morning?', 'Not a good morning','I am not fine','Good morning. Please call Daniel.'):
            self.assertIsNone(lookup(text,'en','de'))
            self.assertEqual(self.engine.call('translate',dict(text=text,src='en',tgt='de'))[1]['method'],'native')
            self.assertEqual(self.log[-1][-1],text)
        self.assertIsNone(lookup('Good morning','en','ja'))

    def test_route_fallback(self):
        for pair in DIRECT:
            a,b=pair.split('-')
            text='This unusual text must pass through unchanged as input.'
            _,x=self.engine.call('translate',dict(text=text,src=a,tgt=b))
            self.assertEqual((x['native_calls'],x['method'],self.log[-1]),(1,'native',(a,b,text)))
        self.assertEqual(len(self.log),42)
        _,x=self.engine.call('translate',dict(text='Das gilt nur für den Zug.',src='de',tgt='es'))
        self.assertEqual((x['native_calls'],x['route']),(2,['de','en','es']))

    def test_protected_content(self):
        for base in ('api','flask'):
            x=self.c.post('/'+base+'/v1/translate',json=dict(src='fr',tgt='es',text='Bonjour PO-128. $75 [1].')).json()
            self.assertEqual(x['translation'],'Buenos días PO-128. $75 [1].')
            self.assertEqual(self.c.post('/'+base+'/v1/qa',json=dict(src='en',tgt='fr',source='Good morning [1]',target='Bonjour')).status_code,422)
        self.engine.native=lambda *args:('Guten Tag 999',{})
        self.assertEqual(self.engine.call('translate',dict(src='en',tgt='de',text='Please check this [1]'))[0],422)

    def test_office(self):
        doc=Document()
        doc.add_paragraph('Good morning')
        doc.add_table(1,1).cell(0,0).text='How are you?'
        f=io.BytesIO()
        doc.save(f)
        x=self.c.post('/flask/v1/document',json=dict(src='en',tgt='de',filename='a.docx',content_base64=base64.b64encode(f.getvalue()).decode())).json()
        output=Document(io.BytesIO(base64.b64decode(x['document']['content_base64'])))
        self.assertEqual(output.paragraphs[0].text,'Guten Morgen')
        self.assertEqual(output.tables[0].cell(0,0).text,'Wie geht es dir?')

    def test_warnings(self):
        for b,t,bad in [('de','How are you?','Wie sind?'),('fr','Good morning','Bonne.'),('es','Good morning','Buenas de la cabeza')]:
            q=self.engine.call('qa',dict(src='en',tgt=b,source=t,target=bad))[1]['qa']
            self.assertIn('CHECK_PHRASE_DIFFERENCE',q['meaning_warnings'])
        self.engine.native=lambda *args:('Wie sind?',{})
        x=self.engine.call('translate',dict(src='en',tgt='de',text='How are your parents?'))[1]
        self.assertIn('INCOMPLETE_QUESTION',x['qa']['meaning_warnings'])
        self.assertFalse(x['qa']['semantic_accuracy_certified'])

    def test_negation_review(self):
        x=self.engine.call('qa',dict(src='en',tgt='de',source='We cannot leave.',target='Wir können gehen.'))[1]
        self.assertIn('CHECK_NEGATION',x['qa']['meaning_warnings'])
        x=self.engine.call('qa',dict(src='en',tgt='es',source='We cannot leave.',target='No podemos salir.'))[1]
        self.assertNotIn('CHECK_NEGATION',x['qa']['meaning_warnings'])

    def test_forms(self):
        for src in INDEX:
            for tgt in INDEX:
                if src==tgt:continue
                for text in INDEX[src]:
                    if text not in ('ça va','ca va'):
                        self.assertTrue(lookup(text,src,tgt),(src,tgt,text))
if __name__=='__main__':unittest.main()
