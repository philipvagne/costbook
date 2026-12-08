import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider, useLocation } from 'react-router-dom'
import App from '../App'
import { createQueryClient } from '../api/queryClient'

// Shows the current address (path and query) so tests can check what the address bar would say.
function ShowAddress() {
  const location = useLocation()
  return <p data-testid="address">{location.pathname + location.search}</p>
}

// Draws the whole app at a given address, with a fresh cache so tests cannot affect each other.
export function renderApp(
  address: string,
  client: QueryClient = createQueryClient({ retries: false }),
) {
  const router = createMemoryRouter(
    [
      {
        path: '*',
        element: (
          <>
            <App />
            <ShowAddress />
          </>
        ),
      },
    ],
    { initialEntries: [address] },
  )
  const result = render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { ...result, client }
}
