import { SignIn } from "@clerk/nextjs"

export const dynamic = "force-dynamic"

export default function SignInPage() {
  if (process.env.CLERK_ENABLED !== "true") return <p>Clerk sign-in is not configured.</p>
  return <main className="sign-in-page">
    <div className="sign-in-content">
      <a href="/" className="sign-in-brand"><span>⌁</span> TRACE</a>
      <h1>Welcome to TRACE</h1>
      <p>Sign in to your incident workspace.</p>
      <SignIn routing="path" path="/sign-in" fallbackRedirectUrl="/onboarding" />
    </div>
  </main>
}
