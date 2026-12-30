// One service of the map: turns a family's lines and one member's amounts into a level that the rest of the page can draw.
// A family's members come as one text, a member a line: code|name|place|inhabitants|link|amounts, thousands of euros, zeros left out.

const membresLus=new Map();
function membres(famille){
  let l=membresLus.get(famille);
  if(!l){l=famille.membres.split('\n').map(x=>{const[code,nom,lieu,habitants,lien,...m]=x.split('|');return{code,nom,lieu,habitants:+habitants||0,lien,montants:m.map(Number)}});membresLus.set(famille,l)}
  return l;
}

const sansAccent=s=>s.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
// The members whose name holds every word asked for. Exact names come first, then those that begin with it, then the largest.
function chercher(service,mots,famille='',max=30){
  const q=sansAccent(mots),l=[],taille=m=>m.montants.reduce((s,v)=>s+v,0);
  for(const[f,x]of Object.entries(service.familles)){
    if(famille&&f!==famille)continue;
    for(const m of membres(x)){
      const n=m.cle??=sansAccent(m.nom);
      if(!q||q.split(' ').every(w=>(' '+n).includes(' '+w)||m.code===w||m.lieu===w))l.push({famille:f,m,rang:!q?2:n===q?0:n.startsWith(q)?1:2,taille:taille(m)});
    }
  }
  l.sort((a,b)=>a.rang-b.rang||b.taille-a.taille);
  return{total:l.length,trouves:l.slice(0,max)};
}

// The other accounts to read with a member's own: the one it names, and its annex budgets, which name it.
const liens=(service,famille,m)=>[...m.lien?[m.lien]:[],...Object.entries(service.familles).filter(([c,x])=>x.annexe&&c!==famille&&membres(x).some(y=>y.lien===famille+':'+m.code)).map(([c])=>c+':'+m.code)];

// A `net` family gives as its size what comes in less what runs the other way: for a branch, its published output.
// The level of one service, in millions of euros: its receipts, itself in the middle, its uses, and what makes both sides meet.
function niveauService(service,famille,code){
  const f=service.familles[famille],tous=code==='ensemble'&&f.ensemble,m=tous?{code,nom:tous.nom,montants:tous.lignes.map(x=>x.montant),lien:''}:membres(f).find(x=>x.code===code),de=tous||f;
  if(!m)return null;
  const noeuds={service:{nom:m.nom,colonne:1,note:de.note,source:de.source}},flux=[],annee=de.annee,vus={},solde={};
  const lectures=Object.fromEntries(Object.entries(service.lectures).filter(([c])=>de.lignes.some(x=>x.lecture===c)).map(([c,x])=>[c,{...x,annees:[annee]}]));
  const lire=Object.keys(lectures),ajouter=(c,x,entre,v,statut)=>{noeuds[c]=x;flux.push(entre?[c,'service','',v/1e3,statut,de.source]:['service',c,'',v/1e3,statut,de.source])};
  de.lignes.forEach((x,i)=>{
    const v=m.montants[i]||0;if(!v)return;
    // A negative amount is money that runs the other way: a commune that hands back more than it is given.
    const envers=v<0,entre=(x.cote==='entre')!==envers,n={nom:envers?x.envers||x.nom+' (solde négatif)':x.nom,colonne:entre?0:2,source:de.source};
    if(x.note)n.note=x.note;if(x.lecture)n.lecture=x.lecture;
    if(x.ouvre==='lien'){if(m.lien)n.ouvre=['service',m.lien]}else if(x.ouvre)n.ouvre=x.ouvre;
    if(x.groupe&&!envers){const g=x.cote+' '+x.groupe;(vus[g]??=[]).push(n);n.g=[g,x.groupe,x.lecture]}
    ajouter('l'+i,n,entre,Math.abs(v),x.statut||'publie');
    for(const l of n.lecture?[n.lecture]:lire.length?lire:[''])solde[l]=(solde[l]||0)+(entre?v:-v)*(envers?-1:1);
  });
  // A group of one line says nothing more than the line.
  for(const n of Object.values(noeuds))if(n.g){const[g,nom,lecture]=n.g;delete n.g;if(vus[g].length>1){n.parent=g;noeuds[g]??={nom:service.groupes[nom]||nom,colonne:n.colonne,...lecture?{lecture}:{}}}}
  const reste=solde[lire[0]||'']||0;
  if(Math.abs(reste)>=1)ajouter('solde',reste>0
    ?{nom:'Non dépensé dans l\'année',colonne:2,note:'La différence entre ce qui entre et ce qui sort dans ces comptes : calculée, pas publiée.'}
    :{nom:'Pris sur l\'argent d\'avance',colonne:0,note:'La différence entre ce qui sort et ce qui entre dans ces comptes : calculée, pas publiée.'},reste<0,Math.abs(reste),'calcule');
  return{titre:service.titre,unite:'M€',annees:[annee],...lire.length?{lectures}:{},noeuds,flux:{[annee]:flux},sources:{[de.source]:service.sources[de.source]},absents:service.absents,service:{famille,code,m,liens:liens(service,famille,m),note:de.note,prevu:!!de.prevu,...de.net?{total:de.lignes.reduce((s,x,i)=>s+(x.cote==='entre'?m.montants[i]||0:0),0)/1e3}:{}}};
}
