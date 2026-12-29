// The map's arithmetic, apart from its drawing so that it can be tested alone.
// A flow is [de, vers, operation, montant, statut, source].

// One year of one level under one reading: who gives what to each middle node, what they pass on, and what they spend.
function lireCarte(niveau,annee,lecture){
  const N=niveau.noeuds,entre={},entrees={},sorties={},transferts=[];
  const plus=(o,a,b,v)=>{(o[a]??={})[b]=(o[a][b]||0)+v};
  for(const f of niveau.flux[annee]||[]){
    const[de,vers,,v]=f,a=N[de],b=N[vers];
    if((a.lecture&&a.lecture!==lecture)||(b.lecture&&b.lecture!==lecture))continue;
    if(a.colonne===1&&b.colonne===1){plus(entre,de,vers,v);transferts.push(f)}
    else if(a.colonne===0)plus(entrees,de,vers,v);
    else if(b.colonne===0)plus(entrees,vers,de,-v);  // a correction, written as a flow the other way
    else if(b.colonne===2)plus(sorties,de,vers,v);
    else plus(sorties,vers,de,-v);
  }
  return{N,entrees,sorties,entre,transferts,lecture};
}

const dansGroupe=(N,c,g)=>{for(;c;c=N[c]?.parent)if(c===g)return true;return false};
const feuilles=(N,g)=>Object.keys(N).filter(c=>dansGroupe(N,c,g)&&!Object.values(N).some(n=>n.parent===c));

// Reserved taxes first go to what the law reserves them for, never beyond what is spent on it. The rest is the common pot.
function reserver(L){
  const{N,entrees,sorties}=L,direct={},reste=Object.fromEntries(Object.entries(sorties).map(([c,o])=>[c,{...o}]));
  for(const[t,o]of Object.entries(entrees)){
    if(!N[t].pour)continue;
    for(const[c,v]of Object.entries(o)){
      const buts=N[t].pour.flatMap(g=>Object.keys(reste[c]||{}).filter(f=>dansGroupe(N,f,g)&&reste[c][f]>0)),libre=buts.reduce((s,f)=>s+reste[c][f],0),pris=Math.min(v,libre);
      if(!(pris>0))continue;
      for(const f of buts){const x=pris*reste[c][f]/libre;((direct[t]??={})[c]??={})[f]=x}
      for(const f of buts)reste[c][f]-=direct[t][c][f];
    }
  }
  return{direct,reste};
}

// Where the money of these sources goes: `suivi` is followed, `prorata` is only shared out like the rest of the pot. Both give
// amounts by middle node, then by use. What a middle node hands to another is spent there, in the proportions of the other.
// `porte` keeps only what comes in through one middle node.
function suivre(L,sources,R=reserver(L),porte=''){
  const suivi={},prorata={},plus=(o,a,b,v)=>{(o[a]??={})[b]=(o[a][b]||0)+v};let y={},sansBut=0;
  for(const s of sources)for(const[c,v]of Object.entries(L.entrees[s]||{})){
    if(porte&&c!==porte)continue;
    const d=Object.entries(R.direct[s]?.[c]||{});
    for(const[f,x]of d)plus(suivi,c,f,x);
    if(L.N[s].pour)sansBut+=v-d.reduce((t,x)=>t+x[1],0);else y[c]=(y[c]||0)+v;
  }
  for(let i=0;i<60;i++){
    const suite={};let mouvement=0;
    for(const[c,v]of Object.entries(y)){
      const buts=Object.entries(R.reste[c]||{}),autres=Object.entries(L.entre[c]||{}),total=[...buts,...autres].reduce((t,x)=>t+x[1],0);
      if(!total)continue;
      for(const[f,x]of buts)plus(prorata,c,f,v*x/total);
      for(const[d,x]of autres){suite[d]=(suite[d]||0)+v*x/total;mouvement+=Math.abs(v*x/total)}
    }
    y=suite;if(mouvement<1e-9)break;
  }
  return{suivi,prorata,sansBut};
}

// Those amounts for every middle node together.
function parUsage(o){const t={};for(const x of Object.values(o))for(const[f,v]of Object.entries(x))t[f]=(t[f]||0)+v;return t}

// The other way round: what each source brings to these uses, by the middle node it comes in through.
function remonter(L,buts,R=reserver(L)){
  const vus=new Set(buts),l=[],a=o=>Object.entries(parUsage(o)).reduce((t,[f,v])=>t+(vus.has(f)?v:0),0);
  for(const s of Object.keys(L.entrees))for(const c of Object.keys(L.entrees[s])){const x=suivre(L,[s],R,c),suivi=a(x.suivi),prorata=a(x.prorata);if(Math.abs(suivi)+Math.abs(prorata)>1e-6)l.push([s,c,suivi,prorata])}
  return l;
}


// The year asked for, with some taxes changed by so many percent. What the change brings or costs goes to the loan of each
// middle node that gets the tax (`vers` is "emprunt") or to all its spending in proportion ("depenses"). Nobody reacts: that is
// the simulator's part. A middle node that cannot borrow, the European Union here, always changes its spending.
function changer(niveau,annee,taxes,vers){
  const N=niveau.noeuds,ecarts={},flux=[];
  for(const f of niveau.flux[annee]){
    const[de,a,op,v,...fin]=f,p=taxes[de]??taxes[a];
    if(!p||(N[de].colonne!==0&&N[a].colonne!==0)){flux.push(f);continue}
    const x=v*p/100,c=N[de].colonne===0?a:de;
    ecarts[c]=(ecarts[c]||0)+(c===a?x:-x);flux.push([de,a,op,v+x,...fin]);
  }
  for(const[c,x]of Object.entries(ecarts)){
    if(vers==='emprunt'&&c!=='S1315'){
      let solde=-x;
      for(let i=flux.length;i--;){const f=flux[i];if(f[0]==='emprunt'&&f[1]===c)solde+=f[3];else if(f[0]===c&&f[1]==='excedent')solde-=f[3];else continue;flux.splice(i,1)}
      if(Math.abs(solde)>1e-9)flux.push([...solde>0||!N.excedent?['emprunt',c]:[c,'excedent'],'emprunt',N.excedent?Math.abs(solde):solde,'calcule','comptes']);
      continue;
    }
    const total={},sens=f=>f[0]===c&&N[f[1]].colonne===2&&f[1]!=='excedent',lec=f=>N[f[1]].lecture||'';
    for(const f of flux)if(sens(f))total[lec(f)]=(total[lec(f)]||0)+f[3];
    // A use counted under every reading, such as taxes never collected, stays as it is when others can move.
    if(Object.keys(total).some(Boolean))delete total[''];
    flux.forEach((f,i)=>{if(sens(f)&&total[lec(f)])flux[i]=[f[0],f[1],f[2],f[3]*(1+x/total[lec(f)]),'calcule',f[5]]});
  }
  return{niveau:{...niveau,flux:{...niveau.flux,[annee]:flux}},ecarts};
}

// Two years blended, for the drawing between them: `t` runs from 0 to 1.
function entreDeux(niveau,a,b,t){
  const m=new Map(),plus=(l,p)=>{for(const f of l){const k=f[0]+'|'+f[1]+'|'+f[2],x=m.get(k);if(x)x[3]+=f[3]*p;else m.set(k,[f[0],f[1],f[2],f[3]*p,f[4],f[5]])}};
  plus(niveau.flux[a],1-t);plus(niveau.flux[b],t);
  return{...niveau,flux:{[a]:[...m.values()]}};
}
