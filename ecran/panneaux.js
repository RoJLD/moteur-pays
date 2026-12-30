// The tables under a level, built by `ecran/panneaux.py`: tax breaks, grants, fraud, gaps between two sources.

const LIGNES_VUES=60;

// The rows that hold every word asked for, whatever the accents and the case.
function filtrerPanneau(lignes,question,plat){
  const mots=plat(question.trim()).split(/\s+/).filter(Boolean),dit=c=>c&&c.t||(typeof c==='string'?c:'');
  return mots.length?lignes.filter(l=>{const t=plat(l.map(dit).join(' '));return mots.every(m=>t.includes(m))}):lignes;
}

function tableauPanneau(p,annee,question,{esc,montant,plat,n}){
  const x=p.par_annee?p.par_annee[annee]:p,l=filtrerPanneau(x.lignes,question,plat),nombre=v=>typeof v==='number'||Array.isArray(v);
  const chiffres=p.colonnes.map((_,i)=>x.lignes.some(y=>nombre(y[i])));
  const cellule=v=>typeof v==='number'?esc(montant(v)):Array.isArray(v)?`${esc(montant(v[0]))} à ${esc(montant(v[1]))}`:v.n?`<button type="button" class="lien" data-n="${esc(v.n)}">${esc(v.t)}</button>`:esc(v);
  const style=i=>`style="text-align:${chiffres[i]?'right':'left'}${chiffres[i]?';white-space:nowrap':''}"`;
  return`<div class="haut"${l.length>20?'':' style="max-height:none"'}><table><thead><tr>${p.colonnes.map((c,i)=>`<th ${style(i)}>${esc(c)}</th>`).join('')}</tr></thead><tbody>${l.slice(0,LIGNES_VUES).map(y=>`<tr>${y.map((v,i)=>`<td ${style(i)}>${cellule(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
    +(l.length>LIGNES_VUES?`<p class="mute"><small>${n(l.length)} lignes, les ${LIGNES_VUES} premières sont affichées. Cherchez un nom pour voir les autres.</small></p>`:l.length?'':'<p>Aucune ligne ne porte ce nom.</p>');
}

function panneaux(V,annee,outils){
  const{esc,barres}=outils;
  return Object.entries(V.panneaux||{}).filter(([,p])=>!p.par_annee||p.par_annee[annee]).map(([c,p],i)=>{
    const r=p.resume,src=p.source.split('+').map(s=>V.sources[s]);
    return`<section class="${i%2?'':'wash'}" id="p-${esc(c)}"><h2>${esc((p.par_annee?p.par_annee[annee]:p).titre)}</h2><p><span>${esc(p.texte)}</span></p>`
      +(r?`<h4>${esc(r[0])}</h4><div class="pair">${[r[1].slice(0,Math.ceil(r[1].length/2)),r[1].slice(Math.ceil(r[1].length/2))].map(l=>`<div>${barres(l,Math.max(...r[1].map(x=>x[1])))}</div>`).join('')}</div>`:'')
      +(p.chercher?`<div class="filtres" style="margin-top:20px"><label>${esc(p.chercher)}<input type="search" data-panneau="${esc(c)}" autocomplete="off"></label></div>`:'')
      +`<div id="t-${esc(c)}">${tableauPanneau(p,annee,'',outils)}</div><p class="mute" style="margin-top:14px"><span>${esc(p.note)}</span><small>Source : ${src.map(s=>esc(s.producteur+', '+s.titre)).join(' ; ')}</small></p></section>`;
  }).join('');
}
