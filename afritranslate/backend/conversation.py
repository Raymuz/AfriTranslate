"""Local conversational translation memory. Use complete units only.
The first rendering in each column is the target form. Other forms are input
variants. The conversational default is informal singular. No external services.
"""
import re
import unicodedata

LANGS = ('en', 'fr', 'de', 'es')
VERSION = 'conversation-1'
INDEX = {lang: {} for lang in LANGS}

def key(text):
    text = unicodedata.normalize('NFC', text).lower().replace('’', "'")
    return ' '.join(text.split())

def add(cells, question=False, kind='statement'):
    forms = [cell.split('|') for cell in cells]
    if len(forms) != len(LANGS):
        raise ValueError('Incomplete language row')
    outputs = dict(zip(LANGS, (x[0] for x in forms)))
    for lang, variants in zip(LANGS, forms):
        for form in variants:
            k = key(form)
            if not k or k in INDEX[lang]:
                raise ValueError('Ambiguous input ' + lang + ' ' + k)
            INDEX[lang][k] = (outputs, question, kind)

# A standalone "Bonjour" can mean "Hello" or "Good morning". Use the morning
# sense as requested. Don't infer an afternoon or a time from the user's clock.
_ROWS = """
g;Good morning;Bonjour;Guten Morgen;Buenos días|Buenos dias|Buen día|Buen dia
g;Hello|Hi;Salut;Hallo;Hola
g;Good evening;Bonsoir;Guten Abend;Muy buenas noches
g;Good afternoon;Bon après-midi;Guten Tag;Buenas tardes
s;Good night;Bonne nuit;Gute Nacht;Buenas noches
s;Goodbye|Good bye|Bye;Au revoir;Auf Wiedersehen|Tschüss;Adiós|Adios
s;See you soon;À bientôt;Bis bald;Hasta pronto
s;See you tomorrow;À demain;Bis morgen;Hasta mañana
s;See you later;À plus tard;Bis später;Hasta luego
s;Have a nice day|Have a good day;Bonne journée;Einen schönen Tag noch;Que tengas un buen día
s;Have a nice evening;Bonne soirée;Schönen Abend noch;Que tengas una buena noche
s;Have a good trip|Safe travels;Bon voyage;Gute Reise;Buen viaje
s;Have a good weekend;Bon week-end;Schönes Wochenende;Buen fin de semana
s;Happy birthday;Joyeux anniversaire;Alles Gute zum Geburtstag;Feliz cumpleaños
s;Happy new year;Bonne année;Frohes neues Jahr;Feliz año nuevo
s;Congratulations;Félicitations;Herzlichen Glückwunsch;Felicidades
s;Good luck;Bonne chance;Viel Glück;Buena suerte
s;Welcome;Bienvenue;Willkommen;Bienvenido|Bienvenida
q;How are you|How are you doing|How's it going|How is it going;Comment vas-tu|Comment ça va|Ça va|Comment ca va|Ca va;Wie geht es dir|Wie geht's dir|Wie geht's|Wie gehts;Cómo estás|Como estas|Qué tal|Que tal
q;How are you today|How are you doing today;Comment vas-tu aujourd'hui;Wie geht es dir heute;Cómo estás hoy|Como estas hoy
q;How are you this morning;Comment vas-tu ce matin;Wie geht es dir heute Morgen;Cómo estás esta mañana
q;How are you this evening;Comment vas-tu ce soir;Wie geht es dir heute Abend;Cómo estás esta noche
q;How is your family;Comment va ta famille;Wie geht es deiner Familie;Cómo está tu familia
q;How was your day;Comment s'est passée ta journée;Wie war dein Tag;Cómo te fue hoy
q;How did you sleep;Comment as-tu dormi;Wie hast du geschlafen;Cómo dormiste
q;And you;Et toi;Und dir;Y tú
q;What is your name|What's your name;Comment t'appelles-tu;Wie heißt du|Wie heisst du;Cómo te llamas|Como te llamas
q;Where are you from;D'où viens-tu;Woher kommst du;De dónde eres
q;Where do you live;Où habites-tu;Wo wohnst du;Dónde vives
q;Where are you;Où es-tu;Wo bist du;Dónde estás
q;Where are you going;Où vas-tu;Wohin gehst du;Adónde vas
q;What are you doing;Que fais-tu;Was machst du;Qué haces
q;What is this|What's this;Qu'est-ce que c'est;Was ist das;Qué es esto
q;What does that mean;Qu'est-ce que ça veut dire;Was bedeutet das;Qué significa eso
q;How much is it|How much does it cost;Combien ça coûte;Wie viel kostet das;Cuánto cuesta
q;What time is it|What is the time;Quelle heure est-il;Wie spät ist es;Qué hora es
q;What day is it today|What day is today;Quel jour sommes-nous;Welcher Tag ist heute;Qué día es hoy
q;Are you okay|Are you ok;Est-ce que tu vas bien;Geht es dir gut;Estás bien
q;Can you help me|Could you help me;Peux-tu m'aider;Kannst du mir helfen;Puedes ayudarme
q;Can you repeat that|Could you repeat that;Peux-tu répéter;Kannst du das wiederholen;Puedes repetirlo
q;Do you understand;Est-ce que tu comprends;Verstehst du;Entiendes
q;Are you ready;Es-tu prêt;Bist du bereit;Estás listo
s;I am fine|I'm fine|I am well|I'm well|I am doing well|I'm doing well;Je vais bien;Mir geht es gut|Mir geht's gut;Estoy bien
s;I'm fine, thank you|I am fine thank you|I'm fine thank you|I am fine, thank you;Je vais bien, merci|Je vais bien merci;Mir geht es gut, danke|Mir geht es gut danke;Estoy bien, gracias|Estoy bien gracias
s;I am very well|I'm very well;Je vais très bien;Mir geht es sehr gut;Estoy muy bien
s;I am not feeling well|I'm not feeling well;Je ne me sens pas bien;Ich fühle mich nicht wohl;No me siento bien
s;I need help;J'ai besoin d'aide;Ich brauche Hilfe;Necesito ayuda
s;I understand;Je comprends;Ich verstehe;Entiendo
s;I do not understand|I don't understand;Je ne comprends pas;Ich verstehe nicht;No entiendo
s;I don't know|I do not know;Je ne sais pas;Ich weiß es nicht;No lo sé
s;I agree;Je suis d'accord;Ich stimme zu;Estoy de acuerdo
s;I disagree|I do not agree|I don't agree;Je ne suis pas d'accord;Ich stimme nicht zu;No estoy de acuerdo
s;I love you;Je t'aime;Ich liebe dich;Te quiero|Te amo
s;I miss you;Tu me manques;Ich vermisse dich;Te extraño
s;I am hungry|I'm hungry;J'ai faim;Ich habe Hunger;Tengo hambre
s;I am thirsty|I'm thirsty;J'ai soif;Ich habe Durst;Tengo sed
s;Nice to meet you|Pleased to meet you;Enchanté|Enchantée;Freut mich, dich kennenzulernen;Mucho gusto
s;Thank you|Thanks;Merci;Danke;Gracias
s;Thank you very much|Thanks a lot|Many thanks;Merci beaucoup;Vielen Dank;Muchas gracias
s;Thank you for your help;Merci pour ton aide;Danke für deine Hilfe;Gracias por tu ayuda
s;You're welcome|You are welcome;De rien;Gern geschehen;De nada
s;Please;S'il te plaît|S'il te plait;Bitte;Por favor
s;Excuse me;Excuse-moi;Entschuldigung;Disculpa
s;I'm sorry|I am sorry|Sorry;Désolé|Désolée;Es tut mir leid;Lo siento
s;No problem;Pas de problème;Kein Problem;No hay problema
s;Yes;Oui;Ja;Sí
s;No;Non;Nein;No
s;Of course;Bien sûr;Natürlich;Por supuesto
s;Please speak slowly;Parle lentement, s'il te plaît;Sprich bitte langsam;Habla despacio, por favor
s;Please wait;Attends, s'il te plaît;Warte bitte;Espera, por favor
"""
for line in _ROWS.strip().splitlines():
    label, *forms = line.split(';')
    add(forms, label == 'q', 'greeting' if label == 'g' else 'statement')

# Distinguish formal input in languages that mark it. English has no distinction.
for phrases in [('How are you','Comment allez-vous','Wie geht es Ihnen','Cómo está usted'),
                ('What is your name','Comment vous appelez-vous','Wie heißen Sie','Cómo se llama usted')]:
    for lang, form in zip(LANGS[1:], phrases[1:]):
        INDEX[lang][key(form)] = (dict(zip(LANGS, phrases)), True, 'statement')

def template(patterns, words, question=False):
    add([pattern.format(word) for pattern,word in zip(patterns,words)],question)

for row in """
the train station;la gare;der Bahnhof;la estación de tren
the airport;l'aéroport;der Flughafen;el aeropuerto
the hospital;l'hôpital;das Krankenhaus;el hospital
the bank;la banque;die Bank;el banco
the hotel;l'hôtel;das Hotel;el hotel
the nearest pharmacy;la pharmacie la plus proche;die nächste Apotheke;la farmacia más cercana
the pharmacy;la pharmacie;die Apotheke;la farmacia
the school;l'école;die Schule;la escuela
the supermarket;le supermarché;der Supermarkt;el supermercado
the bus stop;l'arrêt de bus;die Bushaltestelle;la parada de autobús
the library;la bibliothèque;die Bibliothek;la biblioteca
the exit;la sortie;der Ausgang;la salida
the entrance;l'entrée;der Eingang;la entrada
the restaurant;le restaurant;das Restaurant;el restaurante
the police station;le commissariat;die Polizeistation;la comisaría
the bathroom;la salle de bains;das Badezimmer;el baño
the post office;la poste;die Post;la oficina de correos
""".strip().splitlines():
    template(('Where is {}','Où est {}','Wo ist {}','Dónde está {}'),row.split(';'),True)

for row in """
Monday;lundi;Montag;lunes
Tuesday;mardi;Dienstag;martes
Wednesday;mercredi;Mittwoch;miércoles
Thursday;jeudi;Donnerstag;jueves
Friday;vendredi;Freitag;viernes
Saturday;samedi;Samstag;sábado
Sunday;dimanche;Sonntag;domingo
""".strip().splitlines():
    words=row.split(';')
    add(words)
    for patterns in [('Today is {}',"Aujourd'hui, nous sommes {}",'Heute ist {}','Hoy es {}'),
                     ('Tomorrow is {}','Demain, nous serons {}','Morgen ist {}','Mañana es {}'),
                     ('Yesterday was {}','Hier, nous étions {}','Gestern war {}','Ayer fue {}'),
                     ('See you on {}','À {}','Bis {}','Hasta el {}')]:
        template(patterns,words)
for row in """
English;anglais;Englisch;inglés
French;français;Französisch;francés
German;allemand;Deutsch;alemán
Spanish;espagnol;Spanisch;español
Italian;italien;Italienisch;italiano
Portuguese;portugais;Portugiesisch;portugués
Arabic;arabe;Arabisch;árabe
Swahili;swahili;Suaheli;suajili
Chinese;chinois;Chinesisch;chino
Japanese;japonais;Japanisch;japonés
""".strip().splitlines():
    words=row.split(';')
    template(('Do you speak {}','Parles-tu {}','Sprichst du {}','Hablas {}'),words,True)
    template(('I speak {}','Je parle {}','Ich spreche {}','Hablo {}'),words)
    template(("I don't speak {}",'Je ne parle pas {}','Ich spreche kein {}','No hablo {}'),words)
    article = "l'" if words[1][0] in 'aeiou' else 'le '
    template(('I am learning {}',"J'apprends "+article+'{}','Ich lerne {}','Estoy aprendiendo {}'),words)

# Compose full clauses with language-specific negation, word order and time
# placement. Keep the German infinitive at the end and retain lexical accents.
_ACTIONS = """
leave;partir;gehen;salir
come;venir;kommen;venir
come back;revenir;zurückkommen;volver
stay;rester;bleiben;quedarme
go home;rentrer chez moi;nach Hause gehen;volver a casa
go to school;aller à l'école;zur Schule gehen;ir a la escuela
go to work;aller au travail;zur Arbeit gehen;ir al trabajo
go to the hospital;aller à l'hôpital;ins Krankenhaus gehen;ir al hospital
go to the airport;aller à l'aéroport;zum Flughafen fahren;ir al aeropuerto
go to the train station;aller à la gare;zum Bahnhof gehen;ir a la estación de tren
take the train;prendre le train;den Zug nehmen;tomar el tren
take the bus;prendre le bus;den Bus nehmen;tomar el autobús
take a taxi;prendre un taxi;ein Taxi nehmen;tomar un taxi
buy a ticket;acheter un billet;eine Fahrkarte kaufen;comprar un billete
book a room;réserver une chambre;ein Zimmer buchen;reservar una habitación
pay;payer;bezahlen;pagar
pay by card;payer par carte;mit Karte bezahlen;pagar con tarjeta
pay in cash;payer en espèces;bar bezahlen;pagar en efectivo
call you;t'appeler;dich anrufen;llamarte
help you;t'aider;dir helfen;ayudarte
see you;te voir;dich sehen;verte
speak to you;te parler;mit dir sprechen;hablar contigo
send the document;envoyer le document;das Dokument schicken;enviar el documento
read the letter;lire la lettre;den Brief lesen;leer la carta
translate the document;traduire le document;das Dokument übersetzen;traducir el documento
work;travailler;arbeiten;trabajar
eat;manger;essen;comer
drink water;boire de l'eau;Wasser trinken;beber agua
sleep;dormir;schlafen;dormir
make an appointment;prendre rendez-vous;einen Termin vereinbaren;pedir una cita
"""
_TIMES = (('', '', '', ''),
          (' today'," aujourd'hui",'heute ',' hoy'),
          (' tomorrow',' demain','morgen ',' mañana'),
          (' now',' maintenant','jetzt ',' ahora'),
          (' later',' plus tard','später ',' más tarde'),
          (' this morning',' ce matin','heute Morgen ',' esta mañana'),
          (' tonight',' ce soir','heute Abend ',' esta noche'),
          (' tomorrow morning',' demain matin','morgen früh ',' mañana por la mañana'))
def german_clause(modal,time,action,negative):
    obj=''
    for start in ('dich ', 'dir ', 'den Zug ', 'den Bus ', 'das Dokument ', 'den Brief '):
        if action.startswith(start):
            obj,action=start,action[len(start):]
            break
    if negative:
        if action.startswith(('ein ', 'eine ', 'einen ')):
            action='k'+action
        elif action=='Wasser trinken':
            action='kein Wasser trinken'
        else:
            action='nicht '+action
    return modal+' '+obj+time+action

# Each action is an infinitive phrase in the first person. Only this subject
# is licensed, since reflexives and object pronouns can change with the subject.
for row in _ACTIONS.strip().splitlines():
    en,fr,de,es=row.split(';')
    for te,tf,td,ts in _TIMES:
        for english,french,german,spanish,is_q in (
            ('I can','Je peux','Ich kann','Puedo',False),
            ("I can't|I cannot|I can not",'Je ne peux pas','Ich kann','No puedo',False),
            ('I must','Je dois','Ich muss','Debo',False),
            ('I would like to|I\'d like to','Je voudrais','Ich möchte','Me gustaría',False),
            ('I want to','Je veux','Ich will','Quiero',False),
            ('Can I','Est-ce que je peux','Kann ich','Puedo',True),
        ):
            # A Spanish statement and question share word order. The question
            # is keyed separately below to avoid guessing when punctuation is absent.
            forms=['|'.join(v+' '+en+te for v in english.split('|')),
                   french+' '+fr+tf,
                   german_clause(german,td,de,spanish=='No puedo'),
                   spanish+' '+es+ts]
            if is_q:
                forms[-1]='¿'+forms[-1]+'?'
            add(forms,is_q)

# Natural variants whose reverse mapping needs context.
for lang,variant,base in [
    ('en','Where is the station','Where is the train station'),
    ('en',"Where's the train station",'Where is the train station'),
    ('fr','Ça va bien','Je vais bien'),
    ('de','Wie gehts dir','Wie geht es dir'),
    ('es','Cómo está','Cómo está usted'),
]:
    INDEX[lang][key(variant)] = INDEX[lang][key(base)]

def render(text, src, tgt, *, after_comma=False):
    bare = text.strip()
    opening = bare[:1] in ('¿', '¡')
    end = re.search(r'[.!?]+$', bare)
    mark = end.group() if end else ''
    core = bare[int(opening):end.start() if end else None].strip()
    special = src=='es' and (bare.startswith('¿') or '?' in mark)
    item = INDEX[src].get('¿'+key(core)+'?') if special else None
    if not item:
        item = INDEX[src].get(key(core))
    if item is None:
        return None
    variants, question, _ = item
    out = variants[tgt]
    if tgt=='es' and out.startswith('¿') and out.endswith('?'):
        out = out[1:-1]
    if variants['en']=='Hello' and tgt=='fr' and key(core)!='hi':
        out='Bonjour'
    if variants['en'] == 'Good evening' and tgt == 'es':
        out='Buenas noches'
    if after_comma and (tgt != 'de' or question) and not (tgt == 'en' and out.startswith(('I ', "I'"))):
        out = out[0].lower()+out[1:]
    if variants['en']=='How are you' and src=='fr' and key(core) in ('ça va','ca va') and mark!='?':
        return None
    if question and mark in ('','.'):
        mark = '?'
    if tgt == 'es' and mark and mark[-1] in '?!':
        out = ('¿' if mark[-1]=='?' else '¡') + out
    if tgt == 'fr' and mark and mark[0] in '?!':
        out += ' '
    return out + mark

def sentence(text,src,tgt):
    hit=render(text,src,tgt)
    if hit is not None:
        return hit
    # Join only complete recognized clauses. Never substitute a matching prefix.
    parts = re.split(r'\s*,\s*',text)
    if 1 < len(parts) <= 4:
        out = [render(s,src,tgt,after_comma=(i>0)) for i,s in enumerate(parts)]
        if all(out):
            return ', '.join(out)
    # A greeting followed by a question is often typed without the comma.
    for match in re.finditer(r'\s+',text):
        before=INDEX[src].get(key(text[:match.start()]))
        if before and before[2]=='greeting':
            rest=render(text[match.end():],src,tgt,after_comma=True)
            if rest and '?' in rest:
                return render(text[:match.start()],src,tgt)+', '+rest
    return None

def lookup(text,src,tgt):
    if src not in INDEX or tgt not in INDEX or src==tgt or len(text)>512:
        return None
    chunks=re.split(r'(?<=[.!?])(\s+)(?=\S)',text.strip())
    for i in range(0,len(chunks),2):
        out=sentence(chunks[i],src,tgt)
        if not out:
            return None
        chunks[i]=out
    return ''.join(chunks)
