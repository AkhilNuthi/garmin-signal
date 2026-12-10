import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { request, stream } from './client.js'
import { useMode } from '../app/providers/ModeProvider.jsx'

// Query keys always start with the domain and the data mode so demo and live caches never mix.
export const keys = {
  settings: ['settings'],
  today: mode => ['today', mode],
  journalMonth: (mode, month) => ['journal', mode, 'month', month],
  journalDay: (mode, day) => ['journal', mode, 'day', day],
  heatmap: (mode, metric, days) => ['journal', mode, 'heatmap', metric, days],
  training: (mode, days, sport) => ['training', mode, days, sport ?? 'all'],
  activities: (mode, params) => ['activities', mode, params],
  recovery: (mode, days) => ['recovery', mode, days],
  journey: mode => ['journey', mode],
  home: mode => ['home', mode],
  predictions: ['predictions'],
  achievements: mode => ['achievements', mode],
  results: mode => ['results', mode],
  weather: (mode, days) => ['weather', mode, days],
  reports: mode => ['reports', mode],
  llmStatus: ['llm', 'status'],
  aiHealth: days => ['llm', 'health', days],
  askMemory: ['llm', 'memory'],
  agentToken: ['agent', 'token'],
  explorer: (mode, ...rest) => ['explorer', mode, ...rest],
}

function useModeQuery(key, path, params, options = {}) {
  const { mode } = useMode()
  return useQuery({
    queryKey: key(mode),
    queryFn: ({ signal }) => request(path, { signal, params: { mode, ...params } }),
    ...options,
  })
}

export const useSettings = () => useQuery({ queryKey: keys.settings, queryFn: ({ signal }) => request('/api/settings', { signal }) })
export const useUpdates = () =>
  useQuery({ queryKey: ['updates'], queryFn: ({ signal }) => request('/api/updates', { signal }), staleTime: 60 * 60_000, retry: false })
export const useToday = () => useModeQuery(keys.today, '/api/today')
export const useJournalMonth = month =>
  useModeQuery(mode => keys.journalMonth(mode, month), '/api/journal', { month }, { placeholderData: keepPreviousData })
export const useJournalDay = day =>
  useModeQuery(mode => keys.journalDay(mode, day), `/api/journal/${day}`, undefined, { enabled: Boolean(day) })
export const useHeatmap = (metric, days = 365) =>
  useModeQuery(mode => keys.heatmap(mode, metric, days), '/api/journal/heatmap', { metric, days }, { placeholderData: keepPreviousData })
export const useTraining = (days, sport) =>
  useModeQuery(mode => keys.training(mode, days, sport), '/api/training', { days, sport }, { placeholderData: keepPreviousData })
export const useActivities = params =>
  useModeQuery(mode => keys.activities(mode, params), '/api/activities', params, { placeholderData: keepPreviousData })
export const useRecovery = days =>
  useModeQuery(mode => keys.recovery(mode, days), '/api/recovery', { days }, { placeholderData: keepPreviousData })
export const useJourney = () => useModeQuery(keys.journey, '/api/journey')
export const useHome = () => useModeQuery(keys.home, '/api/home')
export const useLiveHome = () =>
  useQuery({ queryKey: keys.home('live'), queryFn: ({ signal }) => request('/api/home', { signal, params: { mode: 'live' } }) })
export const useCitySuggestions = query =>
  useQuery({
    queryKey: ['home', 'suggest', query],
    queryFn: ({ signal }) => request('/api/home/suggest', { signal, params: { q: query } }),
    enabled: query.trim().length >= 2,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  })
/**
 * Forecasts from the ML service exist only for your own data, never the demo athlete, and only
 * while Forecasts is on in Settings (the key includes the switch, so turning it off hides cached ones).
 */
export const usePredictions = () => {
  const { isDemo } = useMode()
  const on = useSettings().data?.forecasts?.enabled === true && !isDemo
  return useQuery({
    queryKey: [...keys.predictions, on],
    queryFn: ({ signal }) => request('/api/v1/predictions', { signal }),
    enabled: on,
    staleTime: 10 * 60_000,
  })
}
export const useAchievements = () => useModeQuery(keys.achievements, '/api/achievements')
export const useResults = () => useModeQuery(keys.results, '/api/results')

function useLiveMutation(fn, invalidate) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => Promise.all(invalidate.map(prefix => client.invalidateQueries({ queryKey: [prefix] }))),
  })
}

/** Everything derived from synced data changes after a sync. */
const ALL_DATA = ['settings', 'today', 'journal', 'training', 'activities', 'recovery', 'journey', 'achievements', 'weather', 'reports', 'explorer']

export const useSync = () => useLiveMutation(body => request('/api/sync', { method: 'POST', body }), ALL_DATA)
/** Background sync (onboarding): start it, then poll its progress every second while it runs. */
export const useStartSync = () => {
  const client = useQueryClient()
  return useMutation({
    mutationFn: body => request('/api/sync/start', { method: 'POST', body }),
    // The response is the fresh "running" snapshot; seeding it restarts polling after a retry.
    onSuccess: state => client.setQueryData(['sync', 'progress'], state),
  })
}
export const useSyncProgress = enabled => {
  const client = useQueryClient()
  return useQuery({
    queryKey: ['sync', 'progress'],
    queryFn: async ({ signal }) => {
      const state = await request('/api/sync/progress', { signal })
      if (!state.running) await Promise.all(ALL_DATA.map(prefix => client.invalidateQueries({ queryKey: [prefix] })))
      return state
    },
    enabled,
    refetchInterval: query => (query.state.data?.running === false ? false : 1000),
  })
}
export const useStepsBackfill = () => useLiveMutation(() => request('/api/sync/steps', { method: 'POST', body: {} }), ['settings', 'journey', 'today', 'achievements', 'journal'])
export const useSavePreferences = () =>
  useLiveMutation(patch => request('/api/preferences', { method: 'PUT', body: patch }), ['settings', 'training', 'journey', 'today', 'updates', 'weather', 'llm'])
export const useConnect = () =>
  useLiveMutation(apiKey => request('/api/connection', { method: 'PUT', body: { api_key: apiKey } }), ['settings'])
export const useDisconnect = () => useLiveMutation(() => request('/api/connection', { method: 'DELETE' }), ['settings'])
/** A restore replaces every table, so every cached query is stale afterwards. */
export const useRestoreBackup = () => {
  const client = useQueryClient()
  return useMutation({ mutationFn: file => request('/api/restore', { method: 'POST', body: file }), onSuccess: () => client.invalidateQueries() })
}
export const useSaveHome = () =>
  useLiveMutation(query => request('/api/home', { method: 'PUT', body: { query }, params: { mode: 'live' } }), ['home', 'journey', 'today'])
export const useClearHome = () =>
  useLiveMutation(() => request('/api/home', { method: 'DELETE', params: { mode: 'live' } }), ['home', 'journey', 'today'])
export const useSaveJournal = () =>
  useLiveMutation(({ day, entry }) => request(`/api/journal/${day}`, { method: 'PUT', body: entry, params: { mode: 'live' } }), ['journal', 'today', 'achievements'])
export const useDeleteJournal = () =>
  useLiveMutation(day => request(`/api/journal/${day}`, { method: 'DELETE', params: { mode: 'live' } }), ['journal', 'today', 'achievements'])
export const useSaveNote = () =>
  useLiveMutation(({ activityId, rpe, note }) =>
    request(`/api/activities/${encodeURIComponent(activityId)}/note`, { method: 'PUT', body: { rpe, note }, params: { mode: 'live' } }),
  ['activities', 'journal', 'today'])
export const useAddResult = () =>
  useLiveMutation(body => request('/api/results', { method: 'POST', body, params: { mode: 'live' } }), ['results', 'training'])
export const useDeleteResult = () =>
  useLiveMutation(id => request(`/api/results/${id}`, { method: 'DELETE', params: { mode: 'live' } }), ['results', 'training'])

// --- AI assistants, weather and weekly reports ---------------------------------------------------

export const useWeather = (days = 90) =>
  useModeQuery(mode => keys.weather(mode, days), '/api/weather/activities', { days }, { placeholderData: keepPreviousData })
export const useWeeklyReports = () => useModeQuery(keys.reports, '/api/reports/weekly', { limit: 8 })
export const useRegenerateReport = () =>
  useLiveMutation(({ weekStart, useModel = true }) =>
    request(`/api/reports/weekly/${weekStart}/regenerate`, { method: 'POST', params: { mode: 'live', use_model: useModel } }), ['reports'])

export const useLlmStatus = () => useQuery({ queryKey: keys.llmStatus, queryFn: ({ signal }) => request('/api/llm/status', { signal }), staleTime: 30_000 })
export const useAiHealth = (days = 7) =>
  useQuery({ queryKey: keys.aiHealth(days), queryFn: ({ signal }) => request('/api/ai/health', { signal, params: { days } }), staleTime: 60_000 })
export const useSaveAnthropicKey = () =>
  useLiveMutation(key => request('/api/llm/anthropic-key', { method: 'PUT', body: { key } }), ['settings', 'llm'])
export const useClearAnthropicKey = () => useLiveMutation(() => request('/api/llm/anthropic-key', { method: 'DELETE' }), ['settings', 'llm'])
/** Download a local model through Ollama. ``onProgress`` gets {status, completed, total}; resolves when it's done. */
export const usePullModel = () => {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ model, onProgress }) => new Promise((resolve, reject) => {
      stream('/api/llm/pull', {
        body: { model },
        onEvent: event => {
          if (event.type === 'progress') onProgress?.(event)
          else if (event.type === 'done') resolve(event)
          else if (event.type === 'error') reject(new Error(event.detail))
        },
      }).then(() => resolve({ type: 'done', model }), reject)
    }),
    onSettled: () => client.invalidateQueries({ queryKey: keys.llmStatus }),
  })
}
/** Free the local model's GPU memory now; the response is the fresh /api/llm/status. */
export const useUnloadModel = () => {
  const client = useQueryClient()
  return useMutation({ mutationFn: () => request('/api/llm/unload', { method: 'POST' }), onSuccess: data => client.setQueryData(keys.llmStatus, data) })
}

export const useAgentToken = enabled =>
  useQuery({ queryKey: keys.agentToken, queryFn: ({ signal }) => request('/api/agent/token', { signal }), enabled, staleTime: Infinity })
export const useRotateAgentToken = () => {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => request('/api/agent/token/rotate', { method: 'POST' }),
    onSuccess: data => client.setQueryData(keys.agentToken, data),
  })
}

/** Ask Signal: one question (plus recent turns for context) about the current data mode. */
export const useAsk = () => {
  const { mode } = useMode()
  return useMutation({ mutationFn: ({ question, history }) => request('/api/ask', { method: 'POST', body: { question, history }, params: { mode } }) })
}

/** Ask with a streamed reply: onEvent gets tool lookups, answer text as it's written, then { type: 'done', result }.
 * A retry of a wrong answer adds `hint` (what was wrong) and `retryOf` (its answer_id). */
export const useAskStream = () => {
  const { mode } = useMode()
  return useMutation({
    mutationFn: ({ question, history, onEvent, hint, retryOf }) =>
      stream('/api/ask/stream', { body: { question, history, ...(hint ? { hint, retry_of: retryOf } : {}) }, params: { mode }, onEvent }),
  })
}

/** Thumbs up / down on one answer: `{ answerId, rating: 'up' | 'down', comment? }`. Replies `{ learned, retry }`. */
export const useAskFeedback = () => {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ answerId, rating, comment }) =>
      request('/api/ask/feedback', { method: 'POST', body: { answer_id: answerId, rating, ...(comment ? { comment } : {}) } }),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.askMemory }),
  })
}

/** What Ask learned from thumbs up: `{ enabled, count, examples: [{ id, phrasings, tools, strength, source }] }`. */
export const useAskMemory = enabled =>
  useQuery({ queryKey: keys.askMemory, queryFn: ({ signal }) => request('/api/ask/memory', { signal }), enabled, staleTime: 30_000 })
export const useForgetExample = () => useLiveMutation(id => request(`/api/ask/memory/${encodeURIComponent(id)}`, { method: 'DELETE' }), ['llm'])
export const useForgetAllExamples = () => useLiveMutation(() => request('/api/ask/memory', { method: 'DELETE' }), ['llm'])

// --- Explorer ----------------------------------------------------------------------------------
export const useExplorer = () => useModeQuery(mode => keys.explorer(mode, 'summary'), '/api/explorer')
// `range` is null (all time) or { since, until } from the Explorer's year/month filter.
const rangeKey = range => (range ? `${range.since}..${range.until}` : 'all')
export const useExplorerTiles = (range = null) =>
  useModeQuery(mode => keys.explorer(mode, 'tiles', rangeKey(range)), '/api/explorer/tiles', range ?? {}, { placeholderData: keepPreviousData })
export const useRouteHeatmap = (sport, range = null) =>
  useModeQuery(mode => keys.explorer(mode, 'heatmap', sport ?? 'all', rangeKey(range)), '/api/explorer/heatmap', { ...(sport ? { sport } : {}), ...range },
    { placeholderData: keepPreviousData })
export const useExplorerRecords = (range = null) =>
  useModeQuery(mode => keys.explorer(mode, 'records', rangeKey(range)), '/api/explorer/records', range ?? {}, { placeholderData: keepPreviousData })
export const useTrack = activityId =>
  useModeQuery(mode => keys.explorer(mode, 'track', activityId), `/api/activities/${encodeURIComponent(activityId ?? '')}/track`, {}, { enabled: Boolean(activityId), retry: false })
export const usePrivacyZones = () => useModeQuery(mode => keys.explorer(mode, 'zones'), '/api/explorer/privacy-zones')
const ROUTE_VIEWS = ['explorer', 'activities', 'today']
export const useAddPrivacyZone = () =>
  useLiveMutation(zone => request('/api/explorer/privacy-zones', { method: 'POST', body: zone, params: { mode: 'live' } }), ROUTE_VIEWS)
export const useDeletePrivacyZone = () =>
  useLiveMutation(id => request(`/api/explorer/privacy-zones/${id}`, { method: 'DELETE', params: { mode: 'live' } }), ROUTE_VIEWS)
