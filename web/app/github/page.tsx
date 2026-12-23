"use client"
import {useEffect,useState} from "react"

type Repo={installation:number,repo:number,name:string,selected:boolean}
type Activity={event:string,sha:string,ref:string,run_id:number|null,attempt:number|null,status:string|null,conclusion:string|null,received_at:string}
type State={last_repository_delivery:string|null,install_url:string|null,repositories:Repo[],activity:Activity[]}

export default function GitHub(){
 const [state,setState]=useState<State>(),[error,setError]=useState("")
 async function refresh(){
  try{
   const response=await fetch("/api/v1/github",{cache:"no-store"})
   if(!response.ok)throw Error("Could not load GitHub activity ("+response.status+")")
   setState(await response.json())
   setError("")
  }catch(e){setError(String(e))}
 }
 useEffect(()=>{void refresh();const timer=setInterval(refresh,10000);return ()=>clearInterval(timer)},[])
 async function track(repo:Repo){
  try{
   const response=await fetch("/api/v1/github/select",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({installation:repo.installation,repo:repo.repo})})
   if(!response.ok)throw Error("Repository selection failed ("+response.status+")")
   await refresh()
  }catch(e){setError(String(e))}
 }
 return <main className="wrap"><a href="/">← Incidents</a><h1>GitHub activity</h1>
 {error&&<p role="alert">{error}</p>}
 {state?.install_url?<a className="primary" href={state.install_url}>Install or manage GitHub App</a>:state&&<p>Configure the GitHub App, account ID and webhook secret to enable connection.</p>}
 <section><h2>Repositories</h2>{state?.install_url && state.repositories.length===0 && <p>{state.last_repository_delivery ? "A signed installation update arrived. No repositories are currently listed." : "Waiting for a signed installation update. Already installed? Check Recent deliveries in your GitHub App settings."}</p>}
 {state?.repositories.map(r=><div className="line" key={r.repo}>{r.name} <button disabled={r.selected} onClick={()=>track(r)}>{r.selected?"Tracking":"Track repository"}</button></div>)}</section>
 <section><h2>Recent deliveries</h2>{state?.repositories.some(r=>r.selected) && state.activity.length===0&&<p>Waiting for a push or Actions run on the tracked repository.</p>}
 {state?.activity.map((a,i)=><div className="line" key={i}><time>{new Date(a.received_at).toLocaleString()}</time> <b>{a.event==="push"?"Push":"Actions run #"+a.run_id}</b> {a.ref} · {a.sha.slice(0,8)} {a.conclusion||a.status}</div>)}</section></main>
}
