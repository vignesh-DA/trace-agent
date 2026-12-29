"use client"

import { useEffect, useState } from "react"
import {useUser} from "@clerk/nextjs"

type Connection = {id: string, project_id: string, region: string, checks:Record<string,string>, status: string, last_error?: string}

export default function GcpConnection() {
  const [project, setProject] = useState("")
  const [region, setRegion] = useState("us-central1")
  const {user} = useUser()
  const [projects,setProjects] = useState<string[]>([])
  const [connections, setConnections] = useState<Connection[]>([])
  const [secret, setSecret] = useState<{connection_id:string, webhook_username:string, webhook_password:string}>()
  const [message, setMessage] = useState("")
  const [discoveryDetail, setDiscoveryDetail] = useState("")
  const [origin, setOrigin] = useState("")

  async function refresh() {
    const response = await fetch("/api/v1/connections/gcp", {cache:"no-store",signal:AbortSignal.timeout(20000)})
    if (!response.ok) throw new Error("Could not load connections")
    setConnections(await response.json())
  }
  useEffect(() => {
    setOrigin(window.location.origin)
    void refresh().catch(()=>setMessage("Could not load saved connections. Check TRACE and try again."))
    fetch("/api/v1/connections/gcp/projects",{cache:"no-store",signal:AbortSignal.timeout(20000)}).then(async r=>{
      if(r.ok) {const ids:string[]=await r.json(); setProjects(ids); setProject(ids[0] || ""); if(!ids.length)setMessage("No accessible projects.")}
      else {
        const error=await r.json().catch(()=>({}))
        if (error.detail && typeof error.detail === "object") {
          setMessage(error.detail.reason === "MISSING_GCP_SCOPE" ? "Google Cloud permission is missing. Select Authorize Google Cloud." : "Google project discovery failed.")
          setDiscoveryDetail(JSON.stringify(error.detail))
        } else setMessage(error.detail || "Authorize Google Cloud to discover projects.")
      }
    }).catch(()=>setMessage("Project discovery unavailable."))
  }, [])

  async function authorizeGoogle() {
    const options = {additionalScopes:["https://www.googleapis.com/auth/cloud-platform.read-only"],redirectUrl:window.location.origin+"/onboarding"}
    try {
      const existing = user?.externalAccounts.find(a=>a.provider==="google")
      const account = existing ? await existing.reauthorize(options) : await user?.createExternalAccount({strategy:"oauth_google",...options})
      const url=account?.verification?.externalVerificationRedirectURL
      if(url) window.location.assign(url.toString())
      else setMessage("Google authorization unavailable.")
    } catch {setMessage("Google authorization failed. Check the Google connection settings in Clerk.")}
  }

  async function create(event: React.FormEvent) {
    event.preventDefault()
    try {
    const response = await fetch("/api/v1/connections/gcp", {method:"POST", signal:AbortSignal.timeout(20000),
      headers:{"content-type":"application/json"},
      body:JSON.stringify({project_id:project, region})})
    if (!response.ok) { setMessage("Connection could not be created (" + response.status + ")"); return }
    const created = await response.json()
    setSecret(created)
    setMessage("Save the webhook password now. It is shown once.")
    await verify(created.connection_id)
    } catch { setMessage("Could not create the connection. Check TRACE and retry.") }
  }
  async function verify(id: string) {
    setMessage("Checking read-only access…")
    try {
    const response = await fetch("/api/v1/connections/gcp/verify", {method:"POST",
      headers:{"content-type":"application/json"},body:JSON.stringify({connection_id:id}),signal:AbortSignal.timeout(65000)})
    const result = await response.json()
    setMessage(result.detail || result.status || "Verification failed")
    await refresh()
    } catch { setMessage("Verification timed out or the gateway is unavailable. Try again.") }
  }
  return <section className="connector-card"><div className="connector-title"><div className="connector-icon google-icon"><img src="/icons/google-cloud.svg" alt="" /></div><div><h2>Google Cloud <span className={connections.some(c=>c.status==="VERIFIED")?"status-connected":"status-muted"}>{connections.some(c=>c.status==="VERIFIED")?"●  Connected":"○  Ready to connect"}</span></h2><p>Ingest cloud logs, metrics, and service signals.</p></div></div>
    <button onClick={authorizeGoogle}>Authorize Google Cloud</button>
    <form onSubmit={create} className="space-y-3">
      <label>Project <select required value={project} onChange={e=>setProject(e.target.value)}>{projects.map(p=><option key={p}>{p}</option>)}</select></label>
      <label>Region <input required list="gcp-regions" value={region} onChange={e=>setRegion(e.target.value)}/></label>
      <datalist id="gcp-regions">{["us-central1","us-east1","europe-west1","asia-south1"].map(r=><option key={r}>{r}</option>)}</datalist>
      <button className="primary" disabled={!project}>Connect &amp; verify</button>
    </form>
    {secret && <div className="line"><b>Save webhook credentials</b>
      <p>URL {origin}/api/v1/webhooks/gcp/{secret.connection_id}</p>
      <p>Username {secret.webhook_username}</p><p>Password <code>{secret.webhook_password}</code></p>
      <button onClick={()=>setSecret(undefined)}>Dismiss</button></div>}
    {message && <p role="status">{message}</p>}
    {discoveryDetail && <p>{discoveryDetail}</p>}
    {connections.map(c=><div key={c.id} className="line"><b>{c.project_id}</b> · {c.region} · {c.status}
      <button onClick={()=>verify(c.id)}>Re-verify</button>{c.last_error && <p>{c.last_error}</p>}
      {Object.entries(c.checks || {}).map(([label,value])=><p key={label}>{label} · {value}</p>)}</div>)}
  </section>
}
