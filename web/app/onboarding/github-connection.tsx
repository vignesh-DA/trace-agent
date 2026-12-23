"use client"

import Link from "next/link"
import {useEffect, useState} from "react"

type Status = {connected:boolean, repositories:{selected:boolean, name:string}[], dry_run_configured:boolean}

export default function GithubConnection({installUrl}:{installUrl:string|null}) {
  const [status,setStatus] = useState<Status>()
  const [message,setMessage] = useState("Checking GitHub connection…")
  const [result,setResult] = useState<Record<string, unknown>>()
  const [busy,setBusy] = useState(false)

  async function refresh() {
    setMessage("Checking GitHub connection…")
    try {
      const response = await fetch("/api/v1/github", {cache:"no-store", signal:AbortSignal.timeout(20000)})
      if (!response.ok) {
        setStatus(undefined)
        setMessage(response.status === 401 ? "Your session could not be verified. Sign in again or check the server connection." : response.status === 404 ? "Connect your GitHub account to link its installation." : "Could not check GitHub connection ("+response.status+").")
        return
      }
      const data:Status = await response.json()
      setStatus(data)
      setMessage(data.connected ? "Connected · signed installation received" : "Waiting for a signed installation webhook and repository access.")
  } catch { setStatus(undefined); setMessage("Connection check timed out. Check that TRACE and its network are running, then retry.") }
  }
  useEffect(()=>{void refresh()}, [])
  useEffect(()=>{
    const outcome = new URLSearchParams(window.location.search).get("github")
    if (outcome === "restart") setMessage("GitHub could not finish connecting. Check that the app is installed on your GitHub account, then try again.")
    if (outcome === "configuration") setMessage("GitHub App OAuth settings are incomplete.")
  }, [])

  async function dryRun() {
    setBusy(true); setResult(undefined)
    try {
      const response = await fetch("/api/v1/github/dry-run", {method:"POST",signal:AbortSignal.timeout(60000)})
      const data = await response.json()
      if (!response.ok) { setMessage(data.detail || "Repository check failed."); return }
      setResult(data)
    } catch { setMessage("Repository check failed.") }
    finally { setBusy(false) }
  }

  const selected = status?.repositories.find(repo=>repo.selected)
  return <section className="connector-card"><div className="connector-title"><div className="connector-icon github-icon"><img src="/icons/github.svg" alt="" /></div><div><h2>GitHub <span className={status?.connected?"status-connected":"status-muted"}>{status?.connected?"●  Connected":"○  Ready to connect"}</span></h2><p>Ingest repository events, deployments, and changes.</p></div></div><p role="status" className="connector-note">{message}</p>
    {installUrl && <button className="primary" disabled={busy} onClick={async()=>{
      try {
        setBusy(true)
        const response = await fetch("/api/v1/connections/github/start",{method:"POST",signal:AbortSignal.timeout(20000)})
        const data = await response.json()
        if (!response.ok) {setMessage(data.detail || "GitHub setup unavailable"); return}
        window.location.assign(data.url)
      } catch {setMessage("Could not start GitHub setup.")}
      finally {setBusy(false)}
    }}>Connect GitHub</button>}
    {status?.connected && <p><Link href="/github">Manage repositories and activity</Link></p>}
    {!status?.connected && installUrl && <p><a href={installUrl}>Install or manage the GitHub App</a></p>}
    {selected && <p>Selected repository · {selected.name}</p>}
    {status?.repositories.filter(r=>!r.selected).map(r=><p key={r.name}>{r.name}</p>)}
    {status?.connected && !selected && <p>Select a repository on the GitHub activity page first.</p>}
    {selected && <button disabled={busy || !status?.dry_run_configured} onClick={()=>void dryRun()}>
      {busy ? "Checking…" : "Run read-only repository check"}</button>}
    {selected && !status?.dry_run_configured && <p>Repository checks require the GitHub App ID and private key on the API server.</p>}
    <button onClick={()=>void refresh()}>Refresh connection status</button>
    {result && <pre className="overflow-auto">{JSON.stringify(result,null,2)}</pre>}
  </section>
}
