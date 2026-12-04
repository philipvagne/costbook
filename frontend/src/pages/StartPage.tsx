import { Navigate } from 'react-router-dom'
import { useMe } from '../api/auth'

// "/" has no content of its own: it sends you to your venue, or to "create your first venue".
export default function StartPage() {
  const { data: me } = useMe()
  if (!me) return null // RequireAuth guarantees a signed-in person; this only helps TypeScript
  const first = me.venues[0]
  return <Navigate to={first ? `/v/${first.id}` : '/welcome'} replace />
}
