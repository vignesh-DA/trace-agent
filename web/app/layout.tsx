import "@xyflow/react/dist/style.css"
import "./style.css"
import { ClerkProvider } from "@clerk/nextjs"
export const metadata={title:"TRACE | Incident War Room"}
export default function Layout({children}:{children:React.ReactNode}){
 const body=<html lang="en"><body>{children}</body></html>
 return process.env.CLERK_ENABLED==="true" ? <ClerkProvider>{body}</ClerkProvider> : body
}
