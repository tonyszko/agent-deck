import {useEffect,useState} from 'react'
import {Gauge} from 'lucide-react'
import './usage.css'

type Reading={minutes:number;used:number;reset:number;at:number;device:string;remaining:number|null;tone:string;eta:string}
type Point=Reading & {agent:string;account:string}
type Profile={agent:string;name:string;windows:Reading[]}
type Context={used:number;size?:number;at:number;tone:string}
export type UsageState={
 usage:Profile[];usageView:string|null;accounts:Record<string,string>
 sessions:{id:string;status:string;updated:number;detail?:string;title:string;agent:string;device?:string;context?:Context}[]
 network?:{local:string;peers:{name:string;online:boolean;usage?:boolean}[]}
}
const date=(t:number)=>new Date(t*1000).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})
const agents=['codex','claude']
const labels:Record<string,string>={codex:'Codex',claude:'Claude Code'}

function Plot({points}:{points:Point[]}){
 if(points.length<2)return <p>History starts with the next reading.</p>
 const start=points[0].at,end=points[points.length-1].at
 const coords=points.map(p=>[Math.round(600*(p.at-start)/Math.max(.001,end-start)),p.used*.88+6].join(',')).join(' ')
 return <div className="plot"><svg role="img" aria-label="Remaining allowance over time" viewBox="0 0 600 100" preserveAspectRatio="none">
 {[6,50,94].map(y=><path key={y} d={'M0 '+y+' H600'} stroke="#384136" strokeDasharray="4 4"/>)}
 <polyline points={coords} fill="none" stroke="#c6ef79" strokeWidth="2" vectorEffect="non-scaling-stroke"/>
 </svg><div><span>{date(start)}</span><span>{date(end)}</span></div></div>
}

export function Usage({state,api,update}:{state:UsageState;api:(path:string,body?:unknown)=>Promise<any>;update:(patch:unknown)=>Promise<boolean>}){
 const [history,setHistory]=useState<Point[]>([])
 const [agent,setAgent]=useState('codex')
 const [period,setPeriod]=useState(300)
 const [saved,setSaved]=useState('')
 const [failed,setFailed]=useState(false)
 useEffect(()=>{
   let active=true
   const read=()=>api('usage/history').then(x=>{if(active){setHistory(x);setFailed(false)}}).catch(()=>setFailed(true))
   read();const timer=setInterval(read,10000)
   return()=>{active=false;clearInterval(timer)}
 },[api])
 const contexts=state.sessions.filter(s=>s.context).sort((a,b)=>b.context!.at-a.context!.at)
 const points=history.filter(p=>p.agent===agent&&p.minutes===period&&p.account===(state.accounts[agent]||'')).reverse()
 return <div className="content usage-page">
 <div className="heading"><div><div className="eyebrow">ACCOUNT LIMITS</div><h1>Usage Monitor</h1><p>Allowance remaining per account. Context is measured separately for each session.</p></div></div>
 {state.network?.peers.map(p=><p className="mesh-note" key={p.name}>{p.name} · {!p.online?'Offline':p.usage?'Usage sync connected':'Session sync only — install 0.8 on this device for usage'}</p>)}
 <div className="usage-grid">{agents.map(a=>{
 const profiles=state.usage.filter(p=>p.agent===a)
 return (profiles.length?profiles:[{agent:a,name:state.network?.local||'Local',windows:[]}]).map(p=>
 <section className="panel usage-card" key={a+p.name}>
 <div className="usage-row"><h2><Gauge size={18}/> {labels[a]}</h2><small>{p.name}</small></div>
 {[300,10080].map(length=>{
 const w=p.windows.find(r=>r.minutes===length)
 return <div key={length} className={'reading '+(w?.tone||'muted')}>
 <div className="usage-row"><span>{length===300?'5 hours':'7 days'}</span><strong>{w?.remaining!=null?w.remaining+'% left':'—'}</strong></div>
 <div className="track"><i style={{width:(w?.remaining||0)+'%'}}/></div>
 {w?<><div className="usage-row"><small>{w.remaining!=null?'Resets '+date(w.reset):'Awaiting new reading'}</small><b>{w.remaining!=null?w.eta:''}</b></div><small>{w.device} · Sampled {date(w.at)}</small></>:<small>Not reported</small>}</div>})}
 {!p.windows.length&&<p>{a==='codex'?'Waiting for a local token_count event.':'Waiting for Claude Code statusLine data. Limits depend on your plan.'}</p>}
 </section>)
 })}</div>
 <section className="panel usage-card"><div className="usage-row"><h2>Session context</h2><small>Used · latest sample</small></div>
 <p>Codex estimates use the last request and response. Claude reports its own percentage.</p>
 {contexts.map(s=><a href={'#session/'+encodeURIComponent(s.id)} key={s.id} className={'context-line '+s.context!.tone}><div><b>{s.title}</b><small>{s.agent} · {s.device||'Local'} · {date(s.context!.at)}</small></div><div><div className="track"><i style={{width:s.context!.used+'%'}}/></div><small>{s.context!.size?s.context!.size.toLocaleString()+' tokens capacity':'Context window'}</small></div><strong>{s.context!.used.toFixed(1)}%</strong></a>)}
 {!contexts.length&&<p>Waiting for context data.</p>}</section>
 <section className="panel usage-card"><div className="usage-row"><h2>Local history</h2><div className="usage-actions">
 <select aria-label="Provider" value={agent} onChange={e=>setAgent(e.target.value)}>{agents.map(a=><option key={a} value={a}>{labels[a]}</option>)}</select>
 <select aria-label="Window" value={period} onChange={e=>setPeriod(Number(e.target.value))}><option value={300}>5 hours</option><option value={10080}>7 days</option></select></div></div>
 <p>Remaining allowance · {points.length} samples</p>{failed?<p>Cannot load history.</p>:<Plot points={points}/>}
 {points.slice(-5).reverse().map(p=><div className="usage-row log-line" key={p.at}><small>{date(p.at)}</small><span>{Math.round(100-p.used)}% left</span><small>Reset {date(p.reset)}</small></div>)}
 </section>
 <form className="panel usage-card" onSubmit={async e=>{
 e.preventDefault();const inputs=new FormData(e.currentTarget)
 const accounts=Object.fromEntries(agents.map(a=>[a,String(inputs.get(a)||'').trim()]))
 setSaved(await update({accounts})?'Saved':'Could not save') }}>
 <h2>Account aliases</h2><p>Use the same alias on both computers to merge readings for one account. Leave blank for separate devices. Aliases are shared with paired devices. Use a nickname, never a secret.</p>
 <div className="usage-actions">{agents.map(a=><label key={a}>{labels[a]}<input name={a} defaultValue={state.accounts[a]||''} placeholder="Per device" maxLength={24} pattern="[a-zA-Z0-9_\-]*" onChange={()=>setSaved('')}/></label>)}<button className="secondary">Save aliases</button><small>{saved}</small></div>
 </form></div>
}
