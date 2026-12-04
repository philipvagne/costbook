import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import App from '../App'

// Shows the current address (path and query) so tests can check what the address bar would say.
function ShowAddress() {
  const location = useLocation()
  return <p data-testid="address">{location.pathname + location.search}</p>
}

// Draws the whole app at a given address, with a fresh cache so tests cannot affect each other.
export function renderApp(address: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[address]}>
        <App />
        <ShowAddress />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}
