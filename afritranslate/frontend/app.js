'use strict';
const $=id=>document.getElementById(id), paths={
type:'M4 6V4h16v2M12 4v16m-4 0h8',file:'M6 3h8l5 5v13H6zM14 3v6h5M9 13h7M9 17h5',clear:'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
swap:'M3 7h17l-4-4m5 14H4l4 4',down:'M5 9l7 7 7-7',paste:'M9 5H5v16h14V5h-4M9 3h6v5H9zM9 12h6m-6 4h4',next:'M4 12h16m-6-6 6 6-6 6',speaker:'M3 9h4l5-5v16l-5-5H3zM16 9q3 3 0 6m3-9q6 6 0 12',copy:'M9 8h11v13H9zM15 8V3H4v13h5',
download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',share:'M4 3l17 9-17 9 3-9zM7 12h14',shield:'M12 2l9 4v6q-1 7-9 10-8-3-9-10V6zM8 12l3 3 5-6',check:'M3 5h7M3 12h7M3 19h7m4-7 3 3 5-6',x:'M5 5l14 14M5 19L19 5',upload:'M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5'};
function icon(k){const s=document.createElementNS('http://www.w3.org/2000/svg','svg');s.setAttribute('viewBox','0 0 24 24');s.setAttribute('aria-hidden','true');const p=document.createElementNS(s.namespaceURI,'path');p.setAttribute('d',paths[k]);s.append(p);return s}
document.querySelectorAll('[data-icon]').forEach(e=>e.prepend(icon(e.dataset.icon)));
const preview=location.protocol==='file:'||!!window.AF_PREVIEW, box=$('contents'),source=$('source'),out=$('output'),key='afri.transfer.v1';
let a='en',b='es',langs={},catalog=[],documentMode=false,file=null,result=null,busy=false,speaking=false,access='';
function feedback(r){
 const flags=r.qa?.meaning_warnings||[];
 const prefix=({phrase_memory:'Matched local phrases.',mixed:'Local phrases and G52.',native:r.experimental?'G52 via English.':'G52 translation.',protected_only:'Protected content retained.'})[r.method]||'';
 if(flags.includes('CHECK_NEGATION'))return 'A negative may have been added or lost. Check the meaning carefully.';
 if(flags.length)return 'Possible omission, repetition or copied text. Check the meaning before use.';
 if(r.method==='native'||r.method==='mixed')return prefix+' Draft only. The meaning may be wrong.';
 return prefix+' '+(r.method==='phrase_memory'?'Check context and formality.':'Meaning has not been verified. Please review.');
}
const tip='Numbers, citations and identifiers are checked during translation.';
function note(txt=tip,bad=false){$('note').replaceChildren(icon('shield'),txt);$('note').classList.toggle('error',bad)}
function show(title){$('heading').textContent=title;box.replaceChildren();$('modal').showModal()}
$('close').onclick=()=>$('modal').close();
function option(text,fn){const el=document.createElement('button');el.textContent=text;el.onclick=async()=>{$('modal').close();try{await fn()}catch(e){note(e.message,true)}};box.append(el)}
function stop(){if(speaking)window.speechSynthesis?.cancel();speaking=false;$('listen').replaceChildren(icon('speaker'),'Listen')}
function render(){
 for(const [id,n,c] of [['src','From',a],['tgt','To',b]]){
 const t=document.createElement('small');t.textContent=n;$(id).replaceChildren(t,langs[c]||c,icon('down'));$(id).setAttribute('aria-label',n+' '+langs[c])}
 const pivot=result?result.experimental:(a!=='en'&&b!=='en');
 $('route').textContent=result?.method==='phrase_memory'?'Local phrases':result?.method==='native'&&!pivot?'G52 draft':pivot?'Via English · Experimental':'Direct translation';$('route').className=pivot?'warn':'';
 $('count').textContent=documentMode?(file?Math.ceil(file.size/1024)+' KB':'No file'):source.value.length.toLocaleString('en-US')+' / 8,000';
 source.hidden=documentMode;$('drop').hidden=!documentMode;$('paste').hidden=documentMode;
 $('text').setAttribute('aria-pressed',!documentMode);$('doc').setAttribute('aria-pressed',documentMode);
 $('filename').textContent=file?file.name:'or drop a document or image here';
 for(const id of ['listen','copy','send','review','export'])$(id).disabled=!result||busy;
 for(const id of ['go','swap','src','tgt','text','doc','reset','upload','paste'])$(id).disabled=busy;
 source.readOnly=busy;$('go').replaceChildren(icon('next'),busy?'Translating…':'Translate');
}
function invalidate(){stop();result=null;out.value='';out.parentElement.dataset.print='';note();render()}
source.oninput=invalidate;
$('reset').onclick=()=>{source.value='';file=null;$('file').value='';invalidate()};
$('text').onclick=()=>{if(documentMode){documentMode=false;invalidate()}};
$('doc').onclick=()=>{if(!documentMode){documentMode=true;invalidate()}};
$('swap').onclick=()=>{if(result&&!documentMode){if(out.value.length>8000)return note('The result is too long to swap into the text field.',true);source.value=out.value} [a,b]=[b,a];invalidate()};
function picker(side){
 show(side==='src'?'Translate from':'Translate to');
 const q=document.createElement('input'),list=document.createElement('div');
 q.type='search';q.placeholder='Search by name or language code';q.setAttribute('aria-label',q.placeholder);list.id='list';box.append(q,list);
 function filter(){
  list.replaceChildren();const search=q.value.trim().toLowerCase();
  const options=Object.entries(langs).map(([c,n])=>[n,c,true]).sort();
  const entries=options.concat(search?catalog.filter(([n,c])=>!langs[c]&&!Object.values(langs).includes(n)):[]);
  const found=entries.filter(([n,c])=>n.toLowerCase().includes(search)||c.includes(search));
  for(const [n,c,ready] of found.slice(0,70)){
   const btn=document.createElement('button'),tag=document.createElement('small');tag.textContent=ready?c.toUpperCase():'Catalog only · '+c;btn.append(n,tag);btn.disabled=!ready;
   btn.onclick=()=>{if(side==='src'){if(c===b)b=a;a=c}else{if(c===a)a=b;b=c}$('modal').close();invalidate()};list.append(btn)
  }
  if(!found.length)list.textContent='No match. Try a different language name.';
 }
 q.oninput=filter;q.onkeydown=e=>{if(e.key==='Enter')list.querySelector('button:enabled')?.click()};filter();q.focus()
}
$('src').onclick=()=>picker('src');$('tgt').onclick=()=>picker('tgt');
$('paste').onclick=async()=>{try{const t=await navigator.clipboard.readText();if(t.length>8000)throw Error('Use a TXT file for longer text.');source.value=t;invalidate()}catch(e){source.focus();note('Paste into the source box or upload a TXT file.')}};
function load(f){if(!f||busy)return;if(f.size>2097152||!f.size||!/[.](txt|docx|pptx|pdf|png|jpe?g|bmp|webp|tiff?)$/i.test(f.name)){file=null;invalidate();return note('Choose a supported, nonempty file up to 2 MB.',true)}file=f;documentMode=true;invalidate()}
$('upload').onclick=()=>$('file').click();$('file').onchange=e=>load(e.target.files[0]);
$('drop').ondragover=e=>e.preventDefault();$('drop').ondrop=e=>{e.preventDefault();load(e.dataTransfer.files[0])};
function encode(f){return new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=reject;r.readAsDataURL(f)})}
function binary(s){return Uint8Array.from(atob(s),x=>x.charCodeAt(0))}
async function post(path,p){
 if(preview)throw Error('This design preview is offline. Use the connected app for translation.');
 const r=await fetch('api/v1/'+path,{method:'POST',headers:{'Content-Type':'application/json',...(access?{Authorization:'Bearer '+access}:{})},body:JSON.stringify(p)});
 if(r.status===401){access=prompt('Enter your workspace access key')||'';throw Error('Retry the action with your workspace key.')}
 const x=await r.json();
 if(!r.ok){const c=x.error?.code;throw Error(({MODEL_UNAVAILABLE:'The verified model bundle is unavailable.',PROCESSING_HOLD:'The document or translation could not be verified. Check text, scans and protected values.',QA_HOLD:'Check the protected content. '+(x.qa?.hard_holds||[]).join(', '),INFERENCE_BUSY:'A translation is running. Please retry shortly.'})[c]||c?.replaceAll('_',' ')||'Translation failed.')}
 return x
}
$('go').onclick=async()=>{
 if(documentMode?!file:!source.value.trim())return note(documentMode?'Choose a file first.':'Enter text to translate.',true);
 if(source.value.length>8000&&!documentMode)return note('Upload longer text as a TXT file.',true);
 busy=true;invalidate();note('Translating and checking protected content…');
 try{
  result=await post(documentMode?'document':'translate',{src:a,tgt:b,...(documentMode?{filename:file.name,content_base64:await encode(file)}:{text:source.value})});
  out.value=result.translation||'';out.parentElement.dataset.print=out.value;
  note(feedback(result),!!result.qa?.meaning_warnings?.length)
 }catch(e){note(e.message,true)}finally{busy=false;render()}
};
source.onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter')$('go').click()};
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(out.value);note('Copied translation.')}catch(e){out.select();note('Use your device’s copy command.')}};
$('listen').onclick=()=>{
 if(speaking)return stop();const synth=window.speechSynthesis,v=synth?.getVoices().find(v=>v.localService&&v.lang.toLowerCase().split(/[-_]/)[0]===b);
 if(!v)return note('No matching on-device voice installed for '+langs[b]+'.');
 const u=new SpeechSynthesisUtterance(out.value);u.voice=v;u.lang=v.lang;u.onend=u.onerror=stop;speaking=true;$('listen').replaceChildren(icon('speaker'),'Stop');synth.speak(u)
};
function download(blob,suffix){const el=document.createElement('a');el.href=URL.createObjectURL(blob);el.download='AfriTranslate-'+b+'.'+suffix;el.click();setTimeout(()=>URL.revokeObjectURL(el.href),15000)}
async function word(){if(result.document?.format==='docx')return result.document.content_base64;return (await post('export',{text:out.value})).content_base64}
$('export').onclick=()=>{show('Export translation');
 if(result.document)option('Translated '+result.document.format.toUpperCase(),()=>download(new Blob([binary(result.document.content_base64)]),result.document.format));
 option('Plain text · TXT',()=>download(new Blob([out.value],{type:'text/plain;charset=utf-8'}),'txt'));
 if(result.document?.format!=='docx')option('Word document · DOCX',async()=>download(new Blob([binary(await word())]),'docx'));
 option('Print or save as PDF',()=>window.print())};
$('review').onclick=()=>{show('Translation review');const q=result.qa;
 box.innerText=(result.route||[]).map(c=>langs[c]).join(' → ')+'\n\n'+(q.hard_holds.length?'Check '+q.hard_holds.join(', '):feedback(result))+(q.meaning_warnings?.length?'\n\n'+q.meaning_warnings.map(t=>t.toLowerCase().replaceAll('_',' ')).join(' · '):'')+'\n\nReview meaning, fluency, omissions and names.'+(documentMode?' Check OCR and layout against the original.':'')+'\n\n'+q.manual_review_gates.map(t=>t.toLowerCase().replaceAll('_',' ')).join(' · ')+(result.ocr?'\n\nOCR source\n'+result.ocr:'')};
function move(obj,url){if(preview)return note('Workspace transfers are available in the integrated Space.');
 sessionStorage.setItem(key,JSON.stringify({...obj,expires:Date.now()+120000}));location.assign(url)}
$('send').onclick=()=>{show('Send translation to');box.append('Transfer this result in the current tab. You can review it before submitting.');
 option('NLL Editor',()=>move({to:'editor',text:out.value},'/'));
 option('Raymuz Academic Studio',async()=>move({to:'studio',data:await word()},'/raymuz/'))};
async function init(){
 langs=window.AF_LANGS||await (await fetch('languages.json')).json();render();
 if(preview){$('mode').textContent='Offline design preview · No model connected';note('Preview only. Explore the language and document controls.')}
 else{
  const route=await (await fetch('api/v1/languages')).json();langs=route.languages;render();
  try{const payload=JSON.parse(sessionStorage.getItem(key));if(payload?.to==='translate'){
   sessionStorage.removeItem(key);
   if(payload.expires>Date.now()){
    if(payload.data)load(new File([binary(payload.data)],payload.name));
    else if(payload.text.length>8000)load(new File([payload.text],'source.txt'));
    else{source.value=payload.text;invalidate()}
    note('Received from '+payload.from+'. Check the languages before translating.')
   }
  }}catch(e){note('Transfer unavailable. Paste or upload a copy instead.')}
 }
 catalog=window.AF_CATALOG||await (await fetch('catalog.json')).json()
}
init().catch(()=>note('Workspace unavailable. Check the server connection.',true));
