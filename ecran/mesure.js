// How far the amounts on the screen can be trusted: how much is published, planned, computed, estimated or unknown.
// The statuses, their names and their order come from `packs/cartes/statuts.toml`.

// {status: amount} over what comes in and what goes out of the middle, under one reading. What the middle nodes hand to each
// other is left out, as in the drawing.
function parStatut(niveau,annee,lecture){
  const N=niveau.noeuds,t={};
  for(const[de,vers,,v,statut]of niveau.flux[annee]||[]){
    const a=N[de],b=N[vers];if((a.colonne===1&&b.colonne===1)||[a,b].some(x=>x.lecture&&x.lecture!==lecture))continue;
    t[statut]=(t[statut]||0)+v;
  }
  return t;
}

// The largest flows whose status better sources should replace: [node, amount, status].
function aEclaircir(niveau,annee,lecture,statuts,max=8){
  const N=niveau.noeuds,m=new Map();
  for(const[de,vers,,v,statut]of niveau.flux[annee]||[]){
    if(!statuts[statut].a_reduire||[N[de],N[vers]].some(x=>x.lecture&&x.lecture!==lecture))continue;
    const c=N[de].colonne===1?vers:de,k=c+' '+statut,x=m.get(k);if(x)x[1]+=v;else m.set(k,[c,v,statut]);
  }
  return[...m.values()].sort((a,b)=>b[1]-a[1]).slice(0,max);
}

function panneauMesure(D,V,L,code,annee,lecture,{n,esc,montant,barres,jour}){
  const S=D.statuts,total=o=>Object.values(o).reduce((s,x)=>s+x,0),part=(o,s)=>100*(o[s]||0)/(total(o)||1);
  const pc=x=>x>0&&x<.05?'moins de 0,1\u00a0%':n(x,x<10?1:0)+'\u00a0%',t=parStatut(V,annee,lecture),i=part(t,'inconnu');
  const lignes=Object.entries(S).filter(([s])=>t[s]).map(([s,x])=>`<tr><td><b>${esc(x.nom)}</b><br><small>${esc(x.sens)}</small></td><td style="white-space:nowrap">${montant(t[s])}</td><td style="width:30%">${pc(part(t,s))}<i class="r" style="width:${part(t,s)}%"></i></td></tr>`).join('');
  let h=`<h2>${i?`En ${annee}, ${pc(i)} de cet argent reste inexpliqué`:'Aucun montant de cette page ne reste inexpliqué'}</h2><p><span>Chaque flux dit d'où vient son montant. Ce qui entre et ce qui sort sont comptés tous les deux.</span></p><div class="pair"><div class="scroll"><table><thead><tr><th>Ce qu'on sait du montant</th><th>${annee}</th><th>Part</th></tr></thead><tbody>${lignes}</tbody></table></div><div>`;
  // The same goods are sold and bought: a flow is named with its group.
  const nom=c=>{const x=V.noeuds[c];return x.parent?`${V.noeuds[x.parent].nom}\u00a0: ${x.nom}`:x.nom};
  const l=aEclaircir(V,annee,lecture,S),annees=(V.lectures?V.lectures[lecture].annees:V.annees).map(a=>[a,part(parStatut(V,a,lecture),'inconnu')]);
  if(l.length)h+=`<h4>Les plus gros montants à éclaircir</h4>${barres(l.map(([c,v,s])=>[`${nom(c)} (${S[s].nom.toLowerCase()})`,v,V.noeuds[c].colonne===1?'':c,true]),l[0][1])}`;
  if(annees.length>1&&annees.some(x=>x[1])){const max=Math.max(...annees.map(x=>x[1]));h+=`<h4>La part inconnue, année par année</h4><div class="annees" role="img" aria-label="Part inconnue par année">${annees.map(([a,v])=>`<i class="${a===annee?'vu':''}" style="height:${100*v/max}%" data-t="${a}\n${pc(v)}"></i>`).join('')}</div><div class="axe"><span>${annees[0][0]}</span><span>${annees.at(-1)[0]}</span></div>`}
  h+='</div></div>';
  const N=D.niveaux[code];
  if(N.familles)h+=`<h4>Toutes les familles de services</h4><p><span>Les familles ne s'additionnent pas : l'argent que l'une verse à l'autre est compté dans les deux.</span></p><div class="scroll"><table><thead><tr><th>Famille</th><th>Année</th>${Object.values(S).map(x=>`<th>${esc(x.nom)}</th>`).join('')}</tr></thead><tbody>${Object.entries(N.familles).map(([c,f])=>`<tr><td><button type="button" class="lien" data-niveau="service" data-noeud="${esc(c)}">${esc(f.nom)}</button></td><td>${f.annee}</td>${Object.keys(S).map(s=>`<td>${f.parts[s]?pc(part(f.parts,s)):''}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const m=N.fraicheur.mesures;
  if(m.length>1)h+=`<p class="mute"><small>Sur tout ce niveau, la part inconnue de la dernière année est passée de ${pc(100*(m[0][1].inconnu||0))} le ${jour(m[0][0])} à ${pc(100*(m.at(-1)[1].inconnu||0))} le ${jour(m.at(-1)[0])}.</small></p>`;
  return h;
}
