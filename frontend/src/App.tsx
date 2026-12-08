import { Route, Routes } from 'react-router-dom'
import AppShell from './components/AppShell'
import RequireAuth from './components/RequireAuth'
import StatusPage from './components/StatusPage'
import IngredientDetailPage from './pages/IngredientDetailPage'
import IngredientsPage from './pages/IngredientsPage'
import LoginPage from './pages/LoginPage'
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
        </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

export default App
