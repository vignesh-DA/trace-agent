import Link from "next/link"
import { UserButton } from "@clerk/nextjs"

export default function WorkspaceHeader({personal = false, connections = false}:{personal?:boolean, connections?:boolean}) {
  return <header className="workspace-header">
    <Link href="/incidents" className="workspace-brand"><span>⌁</span> TRACE</Link>
    <div className="workspace-divider" />
    <span className="workspace-name">{connections ? "▣　 Personal workspace　⌄" : "Incident investigation and response platform"}</span>
    <Link href="/onboarding" className="workspace-connections">↗　Connections</Link>
    <div className="workspace-header-right"><span className="readonly-pill">●　Read-only</span>
      {personal && <UserButton />}
    </div>
  </header>
}
