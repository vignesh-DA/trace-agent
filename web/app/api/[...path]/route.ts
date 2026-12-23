import { auth } from "@clerk/nextjs/server"
import { NextRequest } from "next/server"

export const dynamic = "force-dynamic"

async function proxy(request: NextRequest, context: {params: Promise<{path: string[]}>}) {
  const { path } = await context.params
  const headers = new Headers()
  const contentType = request.headers.get("content-type")
  if (contentType) headers.set("content-type", contentType)
  const lastEvent = request.headers.get("last-event-id")
  if (lastEvent) headers.set("last-event-id", lastEvent)
  const webhook = path.length === 4 && path[0] === "v1" && path[1] === "webhooks" && path[2] === "gcp"
  const monitoringIntake = path.join("/") === "v1/incidents/intake" && request.headers.get("authorization")?.toLowerCase().startsWith("basic ")
  if (webhook || monitoringIntake) {
    const authorization = request.headers.get("authorization")
    if (authorization) headers.set("authorization", authorization)
  } else if (process.env.CLERK_ENABLED === "true") {
    const { getToken } = await auth()
    const token = await getToken()
    if (!token) return Response.json({detail: "Sign in required"}, {status: 401})
    headers.set("authorization", "Bearer " + token)
  } else {
    const authorization = request.headers.get("authorization")
    if (authorization) headers.set("authorization", authorization)
  }
  const url = "http://api:8000/api/" + path.map(encodeURIComponent).join("/") + request.nextUrl.search
  const upstream = await fetch(url, {method: request.method, headers, cache: "no-store",
    body: request.method === "GET" || request.method === "HEAD" ? undefined : await request.arrayBuffer(),
    signal: request.signal})
  const responseHeaders = new Headers()
  for (const name of ["content-type", "content-disposition", "cache-control"]) {
    const value = upstream.headers.get(name)
    if (value) responseHeaders.set(name, value)
  }
  return new Response(upstream.body, {status: upstream.status, headers: responseHeaders})
}

export { proxy as GET, proxy as POST }
