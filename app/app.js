// Passkeys, and the page of a sitting that follows what the others do. Everything else works with plain forms.
'use strict';
const b64=b=>btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
const octets=t=>Uint8Array.from(atob(t.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0));
const envoyer=async(url,corps)=>{
  const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams(corps)});
  const j=await r.json();if(!r.ok)throw new Error(j.erreur);return j;
};
const dire=t=>{const m=document.getElementById('message-cle');m.textContent=t;m.hidden=!t};
const expliquer=e=>e.name==='NotAllowedError'?"L'appareil n'a pas confirmé. Réessayez, et validez avec votre empreinte, votre visage ou votre code."
  :e.name==='InvalidStateError'?'Cet appareil a déjà une clé pour ce compte.':e.message;
const pret=()=>{if(!window.PublicKeyCredential)throw new Error("Ce navigateur ne sait pas utiliser de clé d'accès.")};

// The secret of a link stays after the #: the browser never sends it with the address.
const secret=document.querySelector('form[data-cle] input[name=lien]');
if(secret){secret.value=location.hash.slice(1);if(!secret.value)dire('Ce lien est incomplet. Copiez-le en entier.')}

document.querySelectorAll('form[data-cle]').forEach(f=>f.addEventListener('submit',async ev=>{
  ev.preventDefault();dire('');const bouton=f.querySelector('button');bouton.disabled=true;
  try{
    pret();
    const {defi,nom}=await envoyer('/cles/defi',{usage:'creation'}),affiche=f.elements.nom?.value.trim()||nom||'Membre';
    const c=await navigator.credentials.create({publicKey:{
      challenge:octets(defi),rp:{id:location.hostname,name:document.body.dataset.groupe||'Groupe'},
      user:{id:crypto.getRandomValues(new Uint8Array(16)),name:affiche,displayName:affiche},
      pubKeyCredParams:[{type:'public-key',alg:-7},{type:'public-key',alg:-257}],
      authenticatorSelection:{residentKey:'required',userVerification:'required'},attestation:'none'}});
    const r=c.response,publique=r.getPublicKey();
    if(!publique)throw new Error("Ce type de clé n'est pas pris en charge.");
    const champs={defi,client:b64(r.clientDataJSON),donnees:b64(r.getAuthenticatorData()),publique:b64(publique)};
    const suite=await envoyer(f.getAttribute('action'),[...new FormData(f),...Object.entries(champs)]);
    location.assign(suite.vers);
  }catch(e){dire(expliquer(e));bouton.disabled=false}
}));

document.getElementById('entrer')?.addEventListener('click',async ev=>{
  dire('');ev.target.disabled=true;
  try{
    pret();
    const {defi}=await envoyer('/cles/defi',{usage:'connexion'});
    const c=await navigator.credentials.get({publicKey:{challenge:octets(defi),rpId:location.hostname,userVerification:'required'}});
    const r=c.response;
    const suite=await envoyer('/entree',{defi,cle:b64(c.rawId),client:b64(r.clientDataJSON),donnees:b64(r.authenticatorData),signature:b64(r.signature)});
    location.assign(suite.vers);
  }catch(e){dire(expliquer(e));ev.target.disabled=false}
});

// A sitting is reloaded when something happened, unless the reader is filling something in.
const vive=document.querySelector('[data-suivre]');
if(vive){
  let rang=vive.dataset.rang,arret=false;
  setInterval(async()=>{
    if(arret||document.hidden||document.querySelector('details[open]')||['SELECT','INPUT','TEXTAREA'].includes(document.activeElement?.tagName))return;
    try{const r=await fetch(vive.dataset.suivre);if(!r.ok)return;const {rang:n}=await r.json();if(String(n)!==rang){arret=true;location.reload()}}catch{}
  },2500);
}
document.getElementById('copier')?.addEventListener('click',async ev=>{
  const x=document.getElementById('a-copier');
  try{await navigator.clipboard.writeText(x.value);ev.target.textContent='Copié'}catch{x.select()}
});
