// Explicit, tab-local transfers only. No automatic analysis, edits or submission.
(()=>{
 const key='afri.transfer.v1',studio=location.pathname.startsWith('/raymuz'),here=studio?'studio':'editor';
 let pending=null,lastFile=null;
 try{pending=JSON.parse(sessionStorage.getItem(key));if(pending)sessionStorage.removeItem(key)}catch{}
 if(!pending||pending.expires<Date.now()||pending.to!==here)pending=null;
 const field=()=>[...document.querySelectorAll('textarea')].find(t=>t.placeholder?.includes('Paste your paragraph')||t.getAttribute('aria-label')==='Original text'||t.closest('label')?.innerText?.includes('Original text'));
 const input=()=>[...document.querySelectorAll('input[type=file]')].find(t=>!t.accept||t.accept.includes('docx'));
 const as64=f=>new Promise((ok,fail)=>{const s=new FileReader();s.onload=()=>ok(s.result.split(',')[1]);s.onerror=fail;s.readAsDataURL(f)});
 document.addEventListener('change',e=>{if(e.target===input())lastFile=e.target.files?.[0]||null},true);
 const button=(label,fn)=>{let b=document.createElement('button');b.type='button';b.textContent=label;b.style.cssText='border:1px solid #bacde0;border-radius:9px;background:#eef6fc;color:#173b63;font:600 14px Arial;padding:10px 13px;cursor:pointer';b.onclick=async()=>{try{await fn(b)}catch{alert('Transfer unavailable. Please download and import your file manually.')}};return b};
 const send=async(other=false)=>{
  const item={to:'translate',from:studio?'Raymuz Academic Studio':'NLL Editor',expires:Date.now()+120000};
  const selection=window.getSelection()?.toString()||'';
  if(selection.trim())item.text=selection;
  else if(!studio&&field()?.value)item.text=field().value;
  else{
   const file=lastFile||input()?.files?.[0];
   if(!file)return alert('Select visible text or choose a source file first.');
   if(file.size>2097152)return alert('Transfer a file up to 2 MB, or select an excerpt.');
   if(!confirm('Transfer '+file.name+' to AfriTranslate?'))return;
   item.data=await as64(file);item.name=file.name
  }
  if(other){
   item.to=studio?'editor':'studio';
   if(item.text&&item.to==='studio'){
    const r=await fetch('/afritranslate/api/v1/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:item.text})});
    if(!r.ok)throw Error('Export failed');
    item.data=(await r.json()).content_base64;item.name='Source.docx';delete item.text
   }
   if(item.data&&!/\.(docx|pdf)$/i.test(item.name))return alert('Use PDF or DOCX for this transfer.');
  }
  sessionStorage.setItem(key,JSON.stringify(item));location.assign(other?(studio?'/':'/raymuz/'):'/afritranslate/')
 };
 function receive(btn){
  if(!pending||pending.expires<Date.now()){pending=null;btn.remove();return alert('This transfer has expired.')}
  if(!studio&&!pending.data){
   const t=field();if(!t)return alert('Open Writing studio first.');
   if(t.value&&!confirm('Replace the current source text?'))return;
   Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,pending.text);
   t.dispatchEvent(new Event('input',{bubbles:true,composed:true}));t.dispatchEvent(new Event('change',{bubbles:true}));t.focus()
  }else{
   const el=input();if(!el)return alert('Open the source upload and clear any existing file first.');
   if(!confirm('Import the transferred file into the source upload?'))return;
   const dt=new DataTransfer();dt.items.add(new File([Uint8Array.from(atob(pending.data),c=>c.charCodeAt(0))],pending.name||'AfriTranslate.docx',{type:/\.pdf$/i.test(pending.name||'')?'application/pdf':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}));
   el.files=dt.files;el.dispatchEvent(new Event('change',{bubbles:true,composed:true}))
  }
  pending=null;btn.remove()
 }
 function wire(){
  const nav=document.querySelector('nav[aria-label="Application workspaces"]');
  if(!nav||nav.querySelector('[data-afri]'))return;
  const link=document.createElement('a');link.dataset.afri='1';link.textContent='AfriTranslate';link.href='/afritranslate/';
  link.style.cssText='padding:11px 17px;border-radius:9px;background:white;color:#173b63;border:1px solid #bacde0;font:600 14px/1.4 Arial;text-decoration:none';
  nav.style.flexWrap='wrap';nav.append(link,button('Send to translator',()=>send(false)),button(studio?'Send to editor':'Send to Studio',()=>send(true)));
  if(pending)nav.append(button(pending.from?'Import source':'Import translation',receive))
 }
 wire();new MutationObserver(wire).observe(document.body,{subtree:true,childList:true})
})();
