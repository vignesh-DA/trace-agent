import Link from "next/link"
import { UserButton } from "@clerk/nextjs"
import GcpConnection from "./gcp-connection"
import GithubConnection from "./github-connection"

export const dynamic = "force-dynamic"

export default function Onboarding() {
  const githubSlug = process.env.GITHUB_APP_SLUG || ""
  const installUrl = /^[a-z0-9-]+$/.test(githubSlug)
    ? `https://github.com/apps/${githubSlug}/installations/new` : null
  return <main className="wrap">
    <h1>Personal workspace</h1>
    {process.env.CLERK_ENABLED === "true" && <UserButton />}
    <section><h2>Incident workspace</h2><p>Review investigations and approval packages for your account.</p>
      <Link href="/incidents">Open incidents</Link></section>
    {process.env.CLERK_ENABLED === "true" && <GcpConnection />}
    <GithubConnection installUrl={installUrl} />
  </main>
}
