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
