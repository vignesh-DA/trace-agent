import Room from "../../components/room"
export const dynamic = "force-dynamic"
export default function Incidents() {
  return <Room personal={process.env.CLERK_ENABLED === "true"} />
}
