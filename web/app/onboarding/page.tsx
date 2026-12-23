import GcpConnection from "./gcp-connection"
import GithubConnection from "./github-connection"
import WorkspaceHeader from "../../components/workspace-header"

export const dynamic = "force-dynamic"

export default function Onboarding() {
  const githubSlug = process.env.GITHUB_APP_SLUG || ""
  const installUrl = /^[a-z0-9-]+$/.test(githubSlug)
    ? `https://github.com/apps/${githubSlug}/installations/new` : null
  const personal = process.env.CLERK_ENABLED === "true"
  return <div className="trace-app">
    <WorkspaceHeader personal={personal} connections />
    <div className="connections-layout">
      <aside className="workspace-sidebar">
        <a href="/incidents">▱ <span>Overview</span></a>
        <a href="/incidents">△ <span>Incidents</span></a>
        <a href="/onboarding" className="sidebar-current">↗ <span>Connections</span></a>
      </aside>
      <main className="connections-main">
        <small>PERSONAL WORKSPACE /</small><h1>Connections</h1>
        <p className="page-subtitle">Bring your incident signals into one place.</p>
        <section className="integration-summary">
          <div className="summary-icon">▱</div>
          <div><h2>Integrations</h2><p>Connect your investigation sources</p></div>
          <div className="summary-message"><span>●　Read-only access</span><p>Choose a service below to connect your account.</p></div>
          <div className="summary-wave" />
        </section>
        <div className="connection-grid">
          {personal ? <GcpConnection /> : <section className="connector-card"><h2>Google Cloud</h2><p>Sign in to connect your cloud project.</p></section>}
          <GithubConnection installUrl={installUrl} />
          <section className="connector-card coming-soon"><div className="connector-title"><div className="connector-icon sentry-icon"><img src="/icons/sentry.svg" alt="" /></div><div><h2>Sentry <span className="status-muted">Coming soon</span></h2><p>Bring application errors and issues into investigations.</p></div></div><button className="outline" disabled>Connect Sentry</button></section>
          <section className="connector-card coming-soon"><div className="connector-title"><div className="connector-icon">＋</div><div><h2>More integrations <span className="status-muted">Coming soon</span></h2><p>Connect more of your incident data as TRACE grows.</p></div></div></section>
        </div>
        <section className="security-strip"><span className="security-icon">♢</span><b>Security &amp; access</b><span>●　Read-only access</span><p>TRACE investigates using the access you grant.</p></section>
      </main>
    </div>
  </div>
}
