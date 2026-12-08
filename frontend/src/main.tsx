import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import App from './App'
import { createQueryClient } from './api/queryClient'
import './i18n' // importing this file sets up the languages before anything is drawn
import './index.css'

// The QueryClient holds TanStack Query's cache. A "provider" makes it available to every
// component below it, so any component can call useQuery.
const queryClient = createQueryClient()

// A "data router" (instead of <BrowserRouter>) is what lets a screen stop the person from leaving
// with unsaved work (useBlocker). The one catch-all route hands every address to <App />, which
// keeps its own route table.
const router = createBrowserRouter([{ path: '*', element: <App /> }])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
)
