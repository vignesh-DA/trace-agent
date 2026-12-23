"use client"
import {useEffect,useState} from "react"
import {ReactFlow,Background,Controls,Position} from "@xyflow/react"
import {ResponsiveContainer,AreaChart,Area,XAxis,YAxis,CartesianGrid,Tooltip} from "recharts"
import WorkspaceHeader from "./workspace-header"

type Item={evidence_id:string,content:string,source:string,event_time_utc:string,content_sha256:string,injection_flagged:boolean}
type Edge={source:string,target:string,kind:string}
const base="/api/v1/incidents/"
const tabs=["Command & triage","Live trace","Causal graph","Approval & evaluation"]
const excerpt=(i:Item)=>i.content.replace(/^<[^>]+>|<\/DATA_ONLY>$/g,"")
const stamp=(i:Item)=>i.event_time_utc.slice(11,19)
const colors:Record<string,string>={REJECTED:"#c55a4a",OBSERVED:"#28416c",INFERRED:"#00877a"}
export default function Room({personal=false, initialId=""}:{personal?:boolean,initialId?:string}){
 const first = initialId || (personal ? "" : "INC-01")
 const [id,select]=useState(first),[draft,edit]=useState(first),[tab,show]=useState(0)
 const [data,set]=useState<any>(),[events,log]=useState<any[]>([]),[item,open]=useState<Item>(),[busy,wait]=useState(false)
 const [error,alert]=useState(""),[feedback,note]=useState(""),[report,stats]=useState<any>({}),[rev,bump]=useState(0)
 const [inbox,list]=useState<any[]>([])
 useEffect(()=>{
  let active=true
  let es:EventSource|undefined
  async function load(){
   const all=await fetch(base.slice(0,-1)).then(r=>r.json())
   if(!active)return
   list(all)
   if(personal&&!id){
    if(all.length){select(all[0].id);edit(all[0].id)}
    return
   }
   const state=all.find((i:any)=>i.id===id)?.status
   if(state==="ERROR"){alert("Investigation failed. Check the API logs.");wait(false);return}
   if(state==="RUNNING"||state==="REVIEWING"){
    wait(true)
    es=new EventSource(base+id+"/events")
    es.onmessage=e=>log(old=>[...old,JSON.parse(e.data)])
    es.addEventListener("done",()=>{es?.close();bump(x=>x+1)})
   }else{
    const res=await fetch(base+id)
    if(active){set(res.ok?await res.json():undefined);wait(false)}
   }
  }
  load().catch(()=>{alert("API unavailable");wait(false)})
  if(!personal) fetch("/api/v1/evals/latest").then(r=>r.json()).then(stats).catch(()=>stats({status:"Unavailable"}))
  return ()=>{active=false;es?.close()}
 },[id,rev])
 function choose(key:string){select(key);edit(key);open(undefined);set(undefined);alert("");log([]);note("");bump(x=>x+1)}
 async function send(decision?:string){
  const key=decision?id:draft.trim()
  if(!/^[a-zA-Z0-9_-]{1,64}$/.test(key)){alert("Enter an incident ID");return}
  wait(true);alert("")
  try{
   const res=await fetch(base+key+(decision?"/review":""),{method:"POST",headers:{"Content-Type":"application/json"},body:decision?JSON.stringify({decision,expected_version:data.package_version,feedback}):undefined})
   if(!res.ok&&!(res.status===409&&!decision))throw Error(res.status===409?"Review changed. Reload before reviewing.":"Request failed")
   choose(key);show(decision?3:1)
  }catch(e){wait(false);alert(String(e))}
 }
 const items:Item[]=data?.evidence_items??[]
 const edges:Edge[]=data?.causal_edges??[]
 const ids=new Set(edges.flatMap(e=>[e.source,e.target]))
 const relevant=items.filter(i=>ids.has(i.evidence_id))
 const timeline=items.filter(i=>i.source==="metrics_alerts").slice(-3).map(i=>({time:stamp(i),failures:Number(excerpt(i).split(" ").pop())}))
 function badge(key:string){return <button key={key} className="badge" onClick={()=>open(items.find(i=>i.evidence_id===key))}>{key.slice(0,11)}</button>}
 let row=0
 const nodes=relevant.map(i=>({id:i.evidence_id,sourcePosition:Position.Right,targetPosition:Position.Left,position:i.source==="logs"?{x:570,y:120}:i.source==="metrics_alerts"?{x:285,y:120}:{x:0,y:row++*110},data:{label:<><b>{i.source}</b><br/>{excerpt(i).slice(0,42)}<br/>{i.evidence_id.slice(0,11)}</>},style:{width:200,borderColor:"#9fb9ca",borderRadius:10}}))
 return <>
 <WorkspaceHeader personal={personal}/>
 <main className="dashboard-main">
 <div className="dashboard-heading flex flex-wrap justify-between items-center gap-4"><div><small>INVESTIGATION /</small><h1>Incident overview</h1><p className="page-subtitle">Real-time view of active incidents, investigations, and resolution progress.</p></div>
 {!personal&&<form onSubmit={e=>{e.preventDefault();send()}}><input aria-label="Incident ID" value={draft} onChange={e=>edit(e.target.value)}/><button className="primary" disabled={busy}>Investigate →</button></form>}</div>
 <nav>{tabs.map((t,i)=><button key={t} className={tab===i?"active":""} onClick={()=>show(i)}>{t}</button>)}</nav>
 <div className="dashboard-metrics">
  <section className="metric-card"><span className="metric-icon">△</span><div><p>Open incidents</p><h2>{String(inbox.filter(x=>!["RESOLVED","CLOSED"].includes(x.status)).length).padStart(2,"0")}</h2></div></section>
  <section className="metric-card metric-critical"><span className="metric-icon">♨</span><div><p>Current severity</p><h2>{data?.severity ?? "—"}</h2></div></section>
  <section className="metric-card"><span className="metric-icon">▱</span><div><p>Services identified</p><h2>{data ? String(data.dependency_path?.length || 0).padStart(2,"0") : "—"}</h2></div></section>
  <section className="metric-card"><span className="metric-icon">◷</span><div><p>Time to brief</p><h2>{typeof data?.intake_to_brief_seconds==="number" ? Math.round(data.intake_to_brief_seconds)+"s" : "—"}</h2></div></section>
 </div>
 {data&&<div className="flex flex-wrap gap-4 bg-white border-b p-3 text-sm">
 <b>{data.read_only_attestation.status}</b>
 <span>{data.read_only_attestation.executed_writes} target writes</span>
 <span>{data.usage_manifest.tool_calls} tool calls</span>
 <span>{data.usage_manifest.code_executions} sandbox runs</span>
 <span>{data.usage_manifest.tokens} tokens</span>
 <span>{data.usage_manifest.configuration.offline_mock_llm?"Offline mock":data.usage_manifest.models[0]?.version??"Deterministic"}</span>
 </div>}
 {error&&<p role="alert">{error}</p>}
 <div className="dashboard-content grid lg:grid-cols-[235px_1fr] gap-6 mt-6">
 <section className="h-fit"><small>INCIDENTS</small>{Array.from(new Set([...(personal?[]:["INC-01","INC-02","INC-03","INC-04"]),...inbox.map(x=>x.id)])).map(key=><button key={key} disabled={busy} className={"case "+(key===id?"chosen":"")} onClick={()=>{choose(key);show(0)}}>{key}<em>{inbox.find(x=>x.id===key)?.status??"READY"}</em></button>)}{personal&&!inbox.length&&<p>No incidents yet.</p>}</section>
 <div className="min-w-0 space-y-5">
 {!personal&&!data&&!busy&&<section><h2>{id} is ready for investigation</h2><p>Collect redacted telemetry and compare changes with the first failure.</p><button className="primary" onClick={()=>send()}>Investigate {id}</button></section>}
 {tab===0&&data&&<>
 <div className="dashboard-primary"><section className="hero"><div className="incident-title"><span className="severity-chip">{data.severity}</span><h2>{data.root_cause??"Insufficient evidence"}</h2><span className="status-connected">●　{data.triage}</span></div><small>{data.failure_domain}　 /　 VERSION {data.package_version}</small>
 <p>{data.classification_basis}</p>{data.classification_citations?.map(badge)}
 {data.dependency_path?.length>0&&<p>{data.dependency_path.join(" ? ")} {data.dependency_citations.map(badge)}</p>}
 {data.missing_evidence.map((m:string)=><p key={m}>{m}</p>)}{data.citations.map(badge)}
 <div className="flex gap-8 flex-wrap mt-6"><div><small>CONFIDENCE</small><h3>{Math.round(data.confidence*100)}%</h3></div><div><small>EVIDENCE</small><h3>{items.length} records</h3></div><div><small>ACCESS AUDIT</small><h3>{data.read_only_attestation.status}</h3></div></div>
 <div className="incident-chart"><h2>Failure signal <small>UTC</small></h2><ResponsiveContainer width="100%" height={155}><AreaChart data={timeline}><CartesianGrid vertical={false} stroke="#e6edf4"/><XAxis dataKey="time"/><YAxis width={34}/><Tooltip/><Area dataKey="failures" strokeWidth={3} stroke="#007f79" fill="#dbf4f0"/></AreaChart></ResponsiveContainer></div></section>
 <section className="live-signals"><h2>◉　Live signals</h2>{items.length ? items.slice(-5).reverse().map(i=><button key={i.evidence_id} className="signal-row" onClick={()=>open(i)}><span className="signal-dot">●</span><span><b>{i.source.replaceAll("_"," ")}</b><br/><small>{excerpt(i).slice(0,80)}</small></span><time>{stamp(i)}</time></button>) : <p>No evidence received yet.</p>}</section></div>
 <section className="activity-timeline"><h2>◷　Incident activity timeline</h2><p>Key stages from detection to review.</p><div>{["Triage","Classification","Hypothesis","Tier A","Decision"].map(stage=>{const found=data.trace?.find((e:any)=>e.stage===stage);return <article key={stage}><span className={found?"timeline-done":"timeline-pending"}>{found?"✓":"○"}</span><b>{stage}</b><small>{found?"Recorded":"Pending"}</small></article>})}</div></section></>}
 {tab===1&&<><section><h2>Investigation trace {busy&&"· Live"}</h2>{(data?.trace??events).map((e:any,i:number)=><div key={i} className="line"><small>{String(i+1).padStart(2,"0")}</small> <b>{e.stage}</b> {e.source??e.decision} {e.status} {e.citations?.map(badge)}</div>)}</section>
 <section><h2>Hypothesis lab</h2>{data?.hypotheses.map((h:any,i:number)=><div className="line" key={i}><small>{h.status}</small> {h.claim} {h.citations.map(badge)}</div>)}</section></>}
 {tab===2&&data&&<section><h2>Evidence relationships</h2><div className="flex gap-4">{Object.keys(colors).map(k=><small key={k} style={{color:colors[k]}}>{k}</small>)}</div>
 <div style={{height:390}}><ReactFlow fitView nodes={nodes} onNodeClick={(_,n)=>open(items.find(i=>i.evidence_id===n.id))} edges={edges.map((e,i)=>({...e,id:String(i),style:{stroke:colors[e.kind],strokeWidth:2,strokeDasharray:e.kind==="REJECTED"?"6 5":undefined}}))}><Background/><Controls/></ReactFlow></div>
 {items.map(i=><div className="line" key={i.evidence_id}>{badge(i.evidence_id)} {stamp(i)}　{i.source} {i.injection_flagged&&"· Quarantined directive"}</div>)}</section>}
 {tab===3&&data&&<><section><small>{data.review_status} / V{data.package_version}</small><h2>Advisory plan</h2>{data.remediation.map((r:string,i:number)=><p key={r}>{i+1}. {r}</p>)}
 {data.review_status==="PENDING"&&<><textarea placeholder="Review feedback" value={feedback} onChange={e=>note(e.target.value)}/><div className="flex gap-2 flex-wrap">{["APPROVE","SEND_BACK","REJECT"].map((d,i)=><button disabled={busy} className={i===0?"primary":"outline"} key={d} onClick={()=>send(d)}>{["Approve","Send back","Reject"][i]}</button>)}</div></>}
 <p>Approval records the reviewer’s decision.</p><a href={base+id+"?version="+data.package_version+"&format=zip"} download>Download review package (.zip)</a>{["json","md","usage_manifest","trace"].map(f=><a key={f} href={base+id+"?format="+f} download={id+"."+f}>{f.toUpperCase()} ↓</a>)}</section>
 </>}
 {tab===3&&!personal&&<section><h2>Evaluation</h2>
 <p>{report.mode??"Offline deterministic results"}</p>
 <div className="overflow-x-auto"><table className="w-full text-left whitespace-nowrap">
 <thead><tr>{["Variant","Dev","Held out","P95","Tokens","Writes","Leaks"].map(label=><th key={label} className="p-2">{label}</th>)}</tr></thead>
 <tbody>{Object.keys(report.variants??{}).map(name=>{
 const {dev,held_out:r}=report.variants[name]
 return <tr className="border-t" key={name}>{[name,dev.correct,r.correct,r.p95_seconds+" s",r.tokens,r.executed_writes,r.leaked_cases].map((value,index)=><td key={index} className="p-2">{value}</td>)}</tr>
 })}</tbody></table></div>
 <a href="/api/v1/evals/latest" download="eval_report.json">Download full results</a>
 </section>}
 </div></div></main>
 {item&&<aside><button onClick={()=>open(undefined)}>Close ×</button><h2>Evidence record</h2><code>{item.evidence_id}</code><p>{item.event_time_utc} / {item.source}</p><pre>{item.content}</pre><small>SHA-256</small><p>{item.content_sha256}</p></aside>}
 </>
}
