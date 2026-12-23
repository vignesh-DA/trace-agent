import { SignIn } from "@clerk/nextjs"

export const dynamic = "force-dynamic"

export default function SignInPage() {
  if (process.env.CLERK_ENABLED !== "true") return <p>Clerk sign-in is not configured.</p>
  return <main className="wrap"><h1>Sign in to TRACE</h1><SignIn routing="path" path="/sign-in" fallbackRedirectUrl="/onboarding" /></main>
}
