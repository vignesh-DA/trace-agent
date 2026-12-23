import {auth} from "@clerk/nextjs/server"
import {NextRequest, NextResponse} from "next/server"

export async function GET(request: NextRequest) {
  const params = request.nextUrl.searchParams
  const saved = request.cookies.get("trace_github_setup")?.value || ""
  const [savedState, savedInstallation] = saved.split(".")
  const state = params.get("state") || ""
  const installation = params.get("installation_id") || (state === savedState ? savedInstallation : "")
  const back = (status:string) => {
    const response = NextResponse.redirect(new URL("/onboarding?github="+status,request.url))
    response.cookies.delete("trace_github_setup")
    return response
  }
  if (!/^[\w-]{32,128}$/.test(state) || (installation && !/^\d+$/.test(installation))) return back("restart")
  const {getToken} = await auth()
  const token = await getToken()
  if (!token) return back("restart")
  const code = params.get("code")
  if (!code) {
    if (!installation) return back("restart")
    const client = process.env.GITHUB_APP_CLIENT_ID
    if (!client) return back("configuration")
    const url = new URL("https://github.com/login/oauth/authorize")
    url.searchParams.set("client_id",client)
    url.searchParams.set("state",state)
    url.searchParams.set("redirect_uri", new URL("/api/github/callback",request.url).href)
    const response = NextResponse.redirect(url)
    response.cookies.set("trace_github_setup", state+"."+installation, {httpOnly:true,sameSite:"lax",
      secure:request.nextUrl.protocol==="https:",path:"/api/github/callback",maxAge:600})
    return response
  }
  const result = await fetch("http://api:8000/api/v1/connections/github/callback",{method:"POST",
    headers:{"content-type":"application/json",authorization:"Bearer "+token},cache:"no-store",
    body:JSON.stringify({code,state,installation_id:installation ? Number(installation) : 0})})
  return back(result.ok ? "linked" : "restart")
}
