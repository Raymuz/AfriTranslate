from .direct import MODEL
LANGS={'ace':'Acehnese','am':'Amharic','ar':'Arabic','bjn':'Banjar','bug':'Buginese','zh':'Chinese','en':'English','fr':'French','de':'German','ha':'Hausa','hi':'Hindi','ig':'Igbo','it':'Italian','ja':'Japanese','ko':'Korean','pt':'Portuguese','ru':'Russian','so':'Somali','es':'Spanish','sw':'Swahili','yo':'Yoruba','zu':'Zulu'}
DIRECT={f'{a}-{b}' for a in LANGS for b in LANGS if a!=b and 'en' in (a,b)}
TOKENIZER='7bc7efde634935c89542f4a7b6a1466d66a9e76770a846497c97fc61669c8fc2'
def plan(a,b):
    if not all(isinstance(x,str) and x in LANGS for x in (a,b)) or a==b:return []
    return [a,b] if 'en' in (a,b) else [a,'en',b]
