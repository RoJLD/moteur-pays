// The panels only the level "France and the world" has. `o` lends the page's own helpers: n, esc and bars.
// Amounts are in billions of euros; `V.details` holds one table per panel.

const mondeMd=(n,x)=>Math.abs(x)<1?n(x*1e3)+' M€':n(x,Math.abs(x)<10?1:0)+' Md€';

function titreMonde(V,annee,{n}){
  const c=V.details.courant[annee],s=V.details.soldes[annee].courant;
  return[`En ${annee}, la France a reçu ${n(c[0])} milliards d'euros du monde et lui en a versé ${n(c[1])}`,
    `Ventes, achats, revenus et transferts, publics et privés : il ${s<0?'manque':'reste'} ${mondeMd(n,Math.abs(s))}. Les placements sont l'argent prêté ou investi d'un pays à l'autre. Une fois comptés, entrées et sorties s'égalent.`];
}

function panneauxMonde(V,annee,quoi,{n,esc}){
  const X=V.details,md=x=>mondeMd(n,x),signe=x=>(x>0?'+':'')+md(x),somme=(l,f)=>l.reduce((s,x)=>s+f(x),0);
  const barres=(l,max)=>l.map(([a,v])=>`<div class="barre"><span>${esc(a)}</span><b>${md(v)}</b><i style="width:${100*Math.abs(v)/max}%"></i></div>`).join('');
  const section=(titre,texte,corps,fond)=>`<section${fond?' class="wash"':''}><h2>${titre}</h2>${texte?`<p><span>${texte}</span></p>`:''}${corps}</section>`;
  const paire=(a,b)=>`<div class="pair"><div>${a}</div><div>${b}</div></div>`;

  function soldes(){
    const P=[['biens','Biens'],['services','Services'],['revenus','Salaires et revenus de placements'],['transferts','Transferts']],s=X.soldes[annee],max=Math.max(...V.annees.flatMap(a=>P.map(([k])=>Math.abs(X.soldes[a][k]))));
    const un=([k,nom])=>{
      const L=220,H=170,bas=k==='biens'||k==='transferts',z=bas?26:H-26,b=L/V.annees.length,e=(H-52)/max,y=bas?16:H-8;
      const traits=V.annees.map((a,i)=>{const v=X.soldes[a][k],h=Math.max(1,Math.abs(v)*e);return`<rect data-t="${a}\n${signe(v)}" x="${i*b+1}" y="${v<0?z:z-h}" width="${b-2}" height="${h}" rx="2" fill="var(--${v<0?'neutre':'teal'})" opacity="${a===annee?1:.45}"/>`}).join('');
      return`<div><h4>${nom}</h4><svg viewBox="0 0 ${L} ${H}" role="img" aria-label="${nom} : ${V.annees.map(a=>a+' '+signe(X.soldes[a][k])).join(', ')}">${traits}<line x1="0" x2="${L}" y1="${z}" y2="${z}" stroke="var(--mute)"/><text class="m" x="0" y="${y}">${V.annees[0]}</text><text class="m" x="${L}" y="${y}" text-anchor="end">${V.annees.at(-1)}</text></svg><b>${signe(s[k])}</b> <small>en ${annee}</small></div>`};
    return section(`Les biens ${s.biens<0?'coûtent':'rapportent'} ${md(Math.abs(s.biens))} net, les services et les revenus en rapportent ${md(s.services+s.revenus)}`,"Ce qui est entré moins ce qui est sorti, chaque année. La même échelle pour les quatre.",`<div class="quatre">${P.map(un).join('')}</div>`,true);
  }

  function pays(){
    const an=quoi==='biens'?annee:Math.max(...Object.keys(X.partenaires).map(Number).filter(a=>a<=annee&&X.partenaires[a].some(x=>x[3]!==null)));
    const L=X.partenaires[an].map(([nom,bv,ba,sv,sa])=>({nom,v:(quoi!=='services'?bv:0)+(quoi!=='biens'?sv||0:0),a:(quoi!=='services'?ba:0)+(quoi!=='biens'?sa||0:0)}));
    const reste=L.pop(),tri=L.sort((x,y)=>y.v+y.a-x.v-x.a),haut=tri.slice(0,15),queue=tri.slice(15),deficit=[...haut].sort((x,y)=>x.v-x.a-y.v+y.a)[0];
    const lignes=[...haut,{nom:'Tous les autres pays',v:reste.v+somme(queue,x=>x.v),a:reste.a+somme(queue,x=>x.a)}],max=Math.max(...lignes.flatMap(x=>[x.v,x.a]));
    const mot={tout:'commerce',biens:'commerce de biens',services:'commerce de services'}[quoi];
    const boutons=Object.entries({tout:'Biens et services',biens:'Biens',services:'Services'}).map(([q,t])=>`<button type="button" data-q="${q}" aria-pressed="${q===quoi}">${t}</button>`).join('');
    const table=lignes.map(x=>`<tr><td>${esc(x.nom)}</td><td>${n(x.v,1)}<span class="r" style="width:${100*x.v/max}%"></span></td><td>${n(x.a,1)}<span class="r neg" style="width:${100*x.a/max}%"></span></td><td>${x.v>x.a?'+':''}${n(x.v-x.a,1)}</td></tr>`).join('');
    return section(`Premier partenaire pour le ${mot} : ${esc(haut[0].nom)}. Plus gros déficit : ${esc(deficit.nom)}`,`Année ${an}${an<annee?', la dernière où les services sont publiés par pays':''}. Commerce équilibré de l'OCDE, où une vente est comptée une seule fois : les totaux diffèrent un peu de ceux de la carte.`,`<div class="boutons">${boutons}</div><div class="scroll"><table><thead><tr><th>Pays</th><th>La France vend, Md€</th><th>La France achète, Md€</th><th>Solde, Md€</th></tr></thead><tbody>${table}</tbody></table></div>`);
  }

  function dette(){
    const d=X.dette_publique,x=d[annee],A=Object.keys(d).map(Number),part=a=>100*d[a].etranger/d[a].total,ap=Math.max(...A.filter(a=>a<=annee&&d[a].pays.length)),p=d[ap].pays,connu=somme(p,y=>y[1]);
    const L=460,H=210,px=a=>34+(a-A[0])*(L-60)/(A.at(-1)-A[0]),py=v=>H-24-(v/70)*(H-40);
    const grille=[0,20,40,60].map(v=>`<line x1="34" x2="${L-26}" y1="${py(v)}" y2="${py(v)}" stroke="var(--rule)"/><text class="m" x="26" y="${py(v)+4}" text-anchor="end">${v}</text>`).join('');
    const points=A.map(a=>`<circle cx="${px(a)}" cy="${py(part(a))}" r="${a===annee?5:3}" fill="var(--teal)"/><rect data-t="${a}\n${n(part(a),1)} %, ${md(d[a].etranger)}" x="${px(a)-18}" y="0" width="36" height="${H-20}" fill="transparent"/>`).join('');
    const courbe=`<h4>Part de la dette publique détenue à l'étranger, en %</h4><svg viewBox="0 0 ${L} ${H}" role="img" aria-label="${A.map(a=>`${a} : ${n(part(a),1)} %`).join(', ')}">${grille}<path d="M${A.map(a=>px(a)+' '+py(part(a))).join('L')}" fill="none" stroke="var(--teal)" stroke-width="2"/>${points}<text x="${px(annee)}" y="${py(part(annee))-12}" text-anchor="middle" style="font-weight:600">${n(part(annee),1)} %</text><text class="m" x="${px(A[0])}" y="${H-4}">${A[0]}</text><text class="m" x="${px(A.at(-1))}" y="${H-4}" text-anchor="end">${A.at(-1)}</text></svg>`;
    const qui=`<h4>Où sont les créanciers connus, fin ${ap}</h4>${barres(p.slice(0,8),p[0][1])}<p class="mute"><small>Ces pays et ${p.length-8} autres font ${md(connu)} sur ${md(d[ap].etranger)} détenus à l'étranger. Le reste, ${md(d[ap].etranger-connu)}, n'est pas publié par pays : le Luxembourg, le Japon et le Royaume-Uni, par exemple, ne le disent pas, ni les banques centrales.</small></p>`;
    return section(`${n(part(annee))} % de la dette publique est détenue à l'étranger, qui a reçu ${md(x.interets_etranger)} d'intérêts en ${annee}`,`Soit ${md(x.etranger)} sur ${md(x.total)} de dette, et ${n(100*x.interets_etranger/x.interets)} % des ${md(x.interets)} d'intérêts publics.`,paire(courbe+trimestres(),qui),true);
  }

  // The same question every quarter, on securities alone and at their market price: closer to today, and a little higher.
  function trimestres(){
    const T=X.titres_publics,L=460,H=150,v=T.map(t=>t[1]),bas=Math.floor(Math.min(...v)/5)*5,haut=Math.ceil(Math.max(...v)/5)*5,px=i=>34+i*(L-60)/(T.length-1),py=y=>H-24-(y-bas)/(haut-bas)*(H-44),d=T.at(-1),nom=t=>{const[a,q]=t.split('-Q');return`${q==='1'?'1er':q+'e'} trimestre ${a}`};
    const grille=[bas,haut].map(y=>`<line x1="34" x2="${L-26}" y1="${py(y)}" y2="${py(y)}" stroke="var(--rule)"/><text class="m" x="26" y="${py(y)+4}" text-anchor="end">${y}</text>`).join('');
    const zones=T.map((t,i)=>`<rect data-t="${nom(t[0])}\n${n(t[1],1)} %, ${md(t[2])}" x="${px(i)-5}" y="0" width="10" height="${H-20}" fill="transparent"/>`).join('');
    return`<h4>Trimestre par trimestre, les titres de dette détenus à l'étranger, en %</h4><svg viewBox="0 0 ${L} ${H}" role="img" aria-label="De ${n(v[0],1)} % au ${nom(T[0][0])} à ${n(d[1],1)} % au ${nom(d[0])}">${grille}<path d="M${T.map((t,i)=>px(i)+' '+py(t[1])).join('L')}" fill="none" stroke="var(--teal)" stroke-width="2"/><circle cx="${px(T.length-1)}" cy="${py(d[1])}" r="4" fill="var(--teal)"/><text x="${L-26}" y="${py(d[1])-10}" text-anchor="end" style="font-weight:600">${n(d[1],1)} %</text><text class="m" x="34" y="${H-4}">${nom(T[0][0])}</text><text class="m" x="${L-26}" y="${H-4}" text-anchor="end">${nom(d[0])}</text>${zones}</svg><p class="mute"><small>Au ${nom(d[0])}, l'étranger détient ${md(d[2])} de titres publics sur ${md(d[3])}. Ces titres sont comptés à leur prix du moment, et sans les emprunts bancaires : la part diffère donc un peu de celle de toute la dette.</small></p>`;
  }

  function union(){
    const u=X.union[annee];if(!u)return'';
    const paye=u.contribution+u.douane,recu=u.depenses+u.relance,max=Math.max(paye,recu);
    return section(`Union européenne : la France a versé ${md(paye)} et reçu ${md(recu)} en ${annee}`,"Ce compte ne mesure pas ce que rapporte le marché commun. Les droits de douane sont perçus en France pour l'Union, et une partie des dépenses de l'Union, comme son administration, n'est rattachée à aucun pays.",
      paire(`<h4>La France verse</h4>${barres([['Contribution au budget',u.contribution],["Droits de douane et taxes perçus pour l'Union",u.douane]],max)}`,`<h4>L'Union dépense en France</h4>${barres([['Budget ordinaire, aides agricoles comprises',u.depenses],...(u.relance?[['Plan de relance',u.relance]]:[])],max)}`));
  }

  function position(){
    const p=X.position[annee],noms={D:'Filiales, usines, immobilier',P:'Actions et obligations',O:'Prêts, dépôts, crédits',R:'Réserves de la Banque de France'},l=o=>Object.keys(noms).filter(k=>o[k]).map(k=>[noms[k],o[k]]),max=Math.max(...Object.values(p.avoirs),...Object.values(p.dettes));
    return section(p.net<0?`Fin ${annee}, la France doit au monde ${md(-p.net)} de plus qu'elle n'y possède`:`Fin ${annee}, la France possède dans le monde ${md(p.net)} de plus qu'elle ne lui doit`,`Tout ce que l'État, les entreprises, les banques et les ménages possèdent à l'étranger, et tout ce que l'étranger possède en France. Produits dérivés à part, en net : ${md(p.derives)}.`,
      paire(`<h4>La France possède à l'étranger ${md(somme(l(p.avoirs),x=>x[1]))}</h4>${barres(l(p.avoirs),max)}`,`<h4>L'étranger possède en France ${md(somme(l(p.dettes),x=>x[1]))}</h4>${barres(l(p.dettes),max)}`),true);
  }

  function investissements(){
    const an=Math.max(...Object.keys(X.investissements).map(Number).filter(a=>a<=annee)),x=X.investissements[an],max=Math.max(x.en_france[0][1],x.a_l_etranger[0][1]);
    return section(`Entreprises : la France détient ${md(x.total.a_l_etranger)} à l'étranger, l'étranger ${md(x.total.en_france)} en France`,`Fin ${an}. En France, l'argent est rattaché au pays de l'investisseur final. À l'étranger, au premier pays où il arrive : les Pays-Bas ou le Luxembourg ne sont souvent qu'une étape.`,
      paire(`<h4>Qui investit en France</h4>${barres(x.en_france.slice(0,8),max)}`,`<h4>Où la France investit</h4>${barres(x.a_l_etranger.slice(0,8),max)}`));
  }
  return soldes()+pays()+dette()+union()+position()+investissements();
}
