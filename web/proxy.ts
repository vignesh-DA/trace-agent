import { clerkMiddleware } from "@clerk/nextjs/server"
import { NextFetchEvent, NextRequest, NextResponse } from "next/server"

const clerkProxy = clerkMiddleware(async (auth, request) => {
  const path = request.nextUrl.pathname
  if (path === "/") return NextResponse.redirect(new URL("/incidents", request.url))
  if (path !== "/sign-in" && !path.startsWith("/sign-in/") &&
      !path.startsWith("/sign-up") && !path.startsWith("/api/")) {
    await auth.protect()
  }
})

export default function proxy(request: NextRequest, event: NextFetchEvent) {
  if (process.env.CLERK_ENABLED !== "true") return NextResponse.next()
  return clerkProxy(request, event)
}

export const config = {
  matcher: ["/((?!_next|.*\\..*).*)"],
}
