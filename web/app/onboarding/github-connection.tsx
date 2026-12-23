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
    try {
      const response = await fetch("/api/v1/github", {cache:"no-store"})
      if (!response.ok) {
        setStatus(undefined)
        setMessage(response.status === 404 ? "Connect your GitHub account to link its installation." : "Could not check GitHub connection.")
        return
      }
      const data:Status = await response.json()
      setStatus(data)
      setMessage(data.connected ? "Connected · signed installation received" : "Waiting for a signed installation webhook and repository access.")
  } catch { setStatus(undefined); setMessage("Could not check GitHub connection.") }
  }
  useEffect(()=>{void refresh()}, [])

  async function dryRun() {
    setBusy(true); setResult(undefined)
    try {
      const response = await fetch("/api/v1/github/dry-run", {method:"POST"})
      const data = await response.json()
      if (!response.ok) { setMessage(data.detail || "Repository check failed."); return }
      setResult(data)
    } catch { setMessage("Repository check failed.") }
    finally { setBusy(false) }
  }

  const selected = status?.repositories.find(repo=>repo.selected)
  return <section><h2>GitHub</h2><p role="status">{message}</p>
    {status?.connected && <strong style={{color:"#126748"}}>Connected (Read-Only)</strong>}
    {installUrl && <button className="primary" onClick={async()=>{
      try {
        const response = await fetch("/api/v1/connections/github/start",{method:"POST"})
        const data = await response.json()
        if (!response.ok) {setMessage(data.detail || "GitHub setup unavailable"); return}
        window.location.assign(data.url)
      } catch {setMessage("Could not start GitHub setup.")}
    }}>Connect GitHub</button>}
    {status?.connected && <p><Link href="/github">Manage repositories and activity</Link></p>}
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
