from pathlib import Path
from types import SimpleNamespace
import torch, json, hashlib
from torch.nn import functional as F
from tokenizers import Tokenizer
from .config import MODEL

def filehash(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def check(ok,reason):
    if not ok:raise ValueError(reason)
def read(p):return json.loads(p.read_bytes())

def build_model(settings,vocab,pad):
    import torch
    from torch import nn
    class Transformer(nn.Module):
        def __init__(self):
            super().__init__();d=settings['d_model'];self.max_len=settings['max_len']
            self.embed_tokens=nn.Embedding(vocab,d,padding_idx=pad)
            self.positions=nn.Embedding(self.max_len,d)
            self.transformer=nn.Transformer(d_model=d,nhead=settings['heads'],
                num_encoder_layers=settings['layers'],num_decoder_layers=settings['layers'],
                dim_feedforward=settings['ff'],dropout=.1,batch_first=True)
            self.projection=nn.Linear(d,vocab)
        def embed(self,x):
            return self.embed_tokens(x)+self.positions(torch.arange(x.size(1),device=x.device)[None,:])
        def project(self,h,route):
            if hasattr(self,'adapters'):
                h=self.adapters(h,route)
            return self.projection(h)
        def forward(self,s,t,route):
            mask=torch.triu(torch.ones(t.size(1),t.size(1),device=t.device,dtype=torch.bool),diagonal=1)
            return self.project(self.transformer(self.embed(s),self.embed(t),tgt_mask=mask,
                src_key_padding_mask=s.eq(pad),tgt_key_padding_mask=t.eq(pad),memory_key_padding_mask=s.eq(pad)),route)
    return Transformer()


def restore(archive,hashes,force_cpu=False):
    for name,h in hashes.items():
        check(filehash(archive/'deployment'/name)==h,'Archive checksum mismatch '+name)
    model_id=MODEL
    device=torch.device('cuda' if not force_cpu and torch.cuda.is_available() else 'cpu')
    cp=torch.load(archive/'deployment/model.pt',map_location='cpu',weights_only=True)
    settings=cp['settings'];tags=cp['language_tags'];mapping=cp['adapter_config']['directions']
    tok=Tokenizer.from_file(str(archive/'deployment/tokenizer.json'))
    pad,bos,eos=(tok.token_to_id(x) for x in ('[PAD]','[BOS]','[EOS]'))
    if None in (pad,bos,eos) or len({pad,bos,eos})!=3:raise ValueError('Invalid special tokens')
    prefix={k:tok.encode(f'<{v}>').ids for k,v in tags.items()}
    dec=read(archive/'deployment/decoding.json');routing=read(archive/'deployment/routing.json')
    expected={k:i for i,k in enumerate(sorted(f'{a}-{b}' for k in tags if k!='en' for a,b in [('en',k),(k,'en')]))}
    if mapping!=expected or prefix!=dec['prefixes'] or len(mapping)!=42:raise ValueError('Direction/tokenizer contract mismatch')
    class Adapters(torch.nn.Module):
        def __init__(self,d,rank):
            super().__init__();self.down=torch.nn.Parameter(torch.zeros(len(mapping),d,rank));self.up=torch.nn.Parameter(torch.zeros(len(mapping),rank,d))
        def forward(self,x,route):
            return x+torch.bmm(F.gelu(torch.bmm(x,self.down.index_select(0,route))),self.up.index_select(0,route))
    model=build_model(settings,tok.get_vocab_size(),pad)
    model.adapters=Adapters(settings['d_model'],cp['adapter_config']['rank'])
    model.load_state_dict(cp['weights'],strict=True);del cp
    try:model=model.to(device).eval()
    except (RuntimeError,MemoryError):
        if device.type!='cuda':raise
        device=torch.device('cpu');model=model.to(device).eval()
    model.requires_grad_(False)
    trans=torch.tensor(dec['transitions'],device=device,dtype=torch.long)
    needs=dec['needs'];max_finish=dec['max_finish']
    dist=torch.tensor([v if v is not None else max_finish+1 for v in needs],device=device)
    if tuple(trans.shape)!=(len(needs),tok.get_vocab_size()):raise ValueError('UTF-8 transitions mismatch')
    def tensor(ids):return torch.tensor([ids],device=device,dtype=torch.long)
    @torch.inference_mode()
    def native_translate(text,src,tgt):
        if not isinstance(text,str):raise TypeError('Expected text')
        if not text.strip():return text,{'model_id':model_id,'device':str(device),'empty_input':True}
        direction=src+'-'+tgt
        if direction not in mapping:raise ValueError('Unsupported direct direction: '+direction)
        source_ids=[bos]+tok.encode(f'<{tags[src]}> {text}').ids+[eos]
        if len(source_ids)>settings['max_len']:raise ValueError('Source exceeds native token limit; split text first.')
        s=tensor(source_ids);mask=s.eq(pad)
        memory=model.transformer.encoder(model.embed(s),src_key_padding_mask=mask)
        seq=[bos]+prefix[tgt];initial=len(seq);state=0;stopped=False
        route=tensor([mapping[direction]])[0]
        for step in range(settings['max_len']-initial):
            t=tensor(seq);width=len(seq)
            causal=torch.ones(width,width,device=device,dtype=torch.bool).triu(1)
            h=model.transformer.decoder(model.embed(t),memory,tgt_mask=causal,memory_key_padding_mask=mask)
            logits=model.project(h[:,-1:,:],route)[0,0].clone()
            if direction.startswith('en-') and direction in routing['active'] and step>=3:
                for j in range(initial,width-2):
                    if seq[j:j+2]==seq[-2:]:logits[seq[j+2]]-=1.5
                logits[eos]+=min(4.,max(0.,(step-64)/32))
            row=trans[state]
            valid=(row>=0)&(dist[row.clamp_min(0)]<=min(max_finish,settings['max_len']-width-1))
            logits.masked_fill_(~valid,float('-inf'));nxt=int(logits.argmax())
            if not bool(torch.isfinite(logits[nxt])):raise RuntimeError('No legal next token')
            state=int(row[nxt]);seq.append(nxt)
            if nxt==eos:stopped=True;break
        if state!=0:raise RuntimeError('Incomplete UTF-8 output')
        if not stopped:raise RuntimeError('Native generation reached the token limit without EOS; review required.')
        output=tok.decode([i for i in seq[initial:] if i not in (pad,bos,eos)]).strip()
        if not output:raise RuntimeError('Native generation returned empty text.')
        return output,{'model_id':model_id,'device':str(device),'direction':direction,'eos':True,'tokens':len(seq)-initial}

    return SimpleNamespace(model=model,tok=tok,tags=tags,mapping=mapping,pad=pad,bos=bos,eos=eos,
                           prefix=prefix,maximum=settings['max_len'],device=device,translate=native_translate)
