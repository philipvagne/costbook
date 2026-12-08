import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { createQueryClient } from './api/queryClient'
import './i18n' // importing this file sets up the languages before anything is drawn
import './index.css'

// The QueryClient holds TanStack Query's cache. A "provider" makes it available to every
// component below it, so any component can call useQuery.
const queryClient = createQueryClient()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
