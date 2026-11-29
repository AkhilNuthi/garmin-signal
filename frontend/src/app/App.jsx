import { Suspense } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, HashRouter, Navigate, Route, Routes } from 'react-router-dom'
import { STATIC_DEMO } from '../api/demo.js'
import { AuthGate } from './AuthGate.jsx'
import { Layout } from './Layout.jsx'
import { WelcomePage } from './routes.jsx'
import { NAV_ITEMS } from './routes.jsx'
import { ModeProvider } from './providers/ModeProvider.jsx'
import { ThemeProvider } from './providers/ThemeProvider.jsx'
import { ToastProvider } from './providers/ToastProvider.jsx'

// GitLab Pages has no SPA fallback, so the static demo keeps the route in the URL hash.
const Router = STATIC_DEMO ? HashRouter : BrowserRouter

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 60_000, retry: 1, refetchOnWindowFocus: false },
  },
})

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <AuthGate>
          <ModeProvider>
            <ToastProvider>
              <Router>
                <Routes>
                  <Route path="/welcome" element={<Suspense fallback={null}><WelcomePage /></Suspense>} />
                  <Route element={<Layout />}>
                    <Route index element={<Navigate to="/today" replace />} />
                    {NAV_ITEMS.map(({ path, element: Page }) => <Route key={path} path={path} element={<Page />} />)}
                    <Route path="*" element={<Navigate to="/today" replace />} />
                  </Route>
                </Routes>
              </Router>
            </ToastProvider>
          </ModeProvider>
        </AuthGate>
      </ThemeProvider>
    </QueryClientProvider>
  )
}
