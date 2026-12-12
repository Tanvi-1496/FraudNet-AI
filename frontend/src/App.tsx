import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Layout from './components/Layout'
import { Loader } from './components/ui'
import { useAuth } from './lib/auth'
import Login from './pages/Login'

const Dashboard = lazy(() => import('./pages/Dashboard'))
const Transactions = lazy(() => import('./pages/Transactions'))
const NetworkExplorer = lazy(() => import('./pages/NetworkExplorer'))
const Rings = lazy(() => import('./pages/Rings'))
const RingDetail = lazy(() => import('./pages/RingDetail'))
const Accounts = lazy(() => import('./pages/Accounts'))
const AccountProfile = lazy(() => import('./pages/AccountProfile'))
const Explainability = lazy(() => import('./pages/Explainability'))
const ModelLab = lazy(() => import('./pages/ModelLab'))
const AlertsCases = lazy(() => import('./pages/AlertsCases'))
const SettingsPage = lazy(() => import('./pages/Settings'))

function Protected() {
  const { user, loading } = useAuth()
  const loc = useLocation()
  if (loading) return <Loader label="Restoring session…" className="h-full" />
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />
  return <Layout />
}

export default function App() {
  return (
    <Suspense fallback={<Loader className="h-full" />}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<Protected />}>
          <Route index element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/transactions" element={<Transactions />} />
          <Route path="/network" element={<NetworkExplorer />} />
          <Route path="/rings" element={<Rings />} />
          <Route path="/rings/:ringId" element={<RingDetail />} />
          <Route path="/accounts" element={<Accounts />} />
          <Route path="/accounts/:accountId" element={<AccountProfile />} />
          <Route path="/explain" element={<Explainability />} />
          <Route path="/explain/:accountId" element={<Explainability />} />
          <Route path="/models" element={<ModelLab />} />
          <Route path="/alerts" element={<AlertsCases />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </Suspense>
  )
}
