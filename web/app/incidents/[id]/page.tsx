import Room from "../../../components/room"
export const dynamic = "force-dynamic"
export default async function Incident({params}:{params:Promise<{id:string}>}) {
  const {id} = await params
  return <Room personal initialId={id} />
}
