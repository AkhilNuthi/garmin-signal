import { lazy } from 'react'
import { BookOpen, Dumbbell, HeartPulse, LayoutDashboard, Map, Rocket, Settings2, Sparkles } from 'lucide-react'

// Each page is its own chunk; only the visited page's code is downloaded.
export const TodayPage = lazy(() => import('../pages/today/TodayPage.jsx'))
export const JournalPage = lazy(() => import('../pages/journal/JournalPage.jsx'))
export const TrainingPage = lazy(() => import('../pages/training/TrainingPage.jsx'))
export const RecoveryPage = lazy(() => import('../pages/recovery/RecoveryPage.jsx'))
export const ExpeditionPage = lazy(() => import('../pages/expedition/ExpeditionPage.jsx'))
export const ExplorerPage = lazy(() => import('../pages/explorer/ExplorerPage.jsx'))
export const WelcomePage = lazy(() => import('../pages/welcome/WelcomePage.jsx'))
export const SettingsPage = lazy(() => import('../pages/settings/SettingsPage.jsx'))
export const AskPage = lazy(() => import('../pages/ask/AskPage.jsx'))

export const NAV_ITEMS = [
  { path: '/today', label: 'Today', icon: LayoutDashboard, key: 't', element: TodayPage },
  { path: '/journal', label: 'Journal', icon: BookOpen, key: 'j', element: JournalPage },
  { path: '/training', label: 'Training', icon: Dumbbell, key: 'r', element: TrainingPage },
  { path: '/recovery', label: 'Recovery', icon: HeartPulse, key: 'h', element: RecoveryPage, short: 'Recover' },
  { path: '/expedition', label: 'Expedition', icon: Rocket, key: 'e', element: ExpeditionPage, short: 'Journey' },
  { path: '/explorer', label: 'Explorer', icon: Map, key: 'x', element: ExplorerPage, short: 'Explore' },
  { path: '/ask', label: 'Ask', icon: Sparkles, key: 'a', element: AskPage },
  { path: '/settings', label: 'Settings', icon: Settings2, key: 's', element: SettingsPage, secondary: true },
]
