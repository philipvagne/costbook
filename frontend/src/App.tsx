import { Route, Routes } from 'react-router-dom'
import AppShell from './components/AppShell'
import RequireAuth from './components/RequireAuth'
import StatusPage from './components/StatusPage'
import IngredientDetailPage from './pages/IngredientDetailPage'
import IngredientsPage from './pages/IngredientsPage'
import InvoicePage from './pages/InvoicePage'
import InvoicesPage from './pages/InvoicesPage'
import LoginPage from './pages/LoginPage'
import MatchesPage from './pages/MatchesPage'
import SettingsPage from './pages/SettingsPage'
import NewInvoicePage from './pages/NewInvoicePage'
import UploadInvoicePage from './pages/UploadInvoicePage'
import NotFoundPage from './pages/NotFoundPage'
import StartPage from './pages/StartPage'
import VenuePage from './pages/VenuePage'
import WelcomePage from './pages/WelcomePage'
import VerifyPage from './pages/VerifyPage'

// The route table: which address shows which page. AppShell (header) wraps all of them;
// RequireAuth wraps the pages that need a signed-in person.
function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/login/verify" element={<VerifyPage />} />
        <Route path="/status" element={<StatusPage />} />
        <Route element={<RequireAuth />}>
          <Route path="/" element={<StartPage />} />
          <Route path="/welcome" element={<WelcomePage />} />
          <Route path="/v/:venueId" element={<VenuePage />} />
          <Route path="/v/:venueId/ingredients" element={<IngredientsPage />} />
          <Route path="/v/:venueId/ingredients/:ingredientId" element={<IngredientDetailPage />} />
          <Route path="/v/:venueId/settings" element={<SettingsPage />} />
          <Route path="/v/:venueId/invoices" element={<InvoicesPage />} />
          <Route path="/v/:venueId/invoices/matches" element={<MatchesPage />} />
          <Route path="/v/:venueId/invoices/new" element={<NewInvoicePage />} />
          <Route path="/v/:venueId/invoices/upload" element={<UploadInvoicePage />} />
          <Route path="/v/:venueId/invoices/:invoiceId" element={<InvoicePage />} />
        </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

export default App
