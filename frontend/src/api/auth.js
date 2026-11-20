import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { request } from './client.js'

export const AUTH_KEY = ['auth']

/** `{enabled, authenticated}`; changes only through the mutations below or a 401 (see AuthGate). */
export const useAuthStatus = () =>
  useQuery({ queryKey: AUTH_KEY, queryFn: ({ signal }) => request('/api/auth/status', { signal }), staleTime: Infinity, retry: false })

function useAuthMutation(mutationFn, after) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: status => {
      after?.(queryClient)
      queryClient.setQueryData(AUTH_KEY, status)
    },
  })
}

// After signing in, refetch everything that failed while locked.
export const useLogin = () =>
  useAuthMutation(password => request('/api/auth/login', { method: 'POST', body: { password } }), client => client.invalidateQueries())

// Signing out drops cached data so none of it lingers behind the lock screen.
export const useLogout = () =>
  useAuthMutation(() => request('/api/auth/logout', { method: 'POST' }),
    client => client.removeQueries({ predicate: query => query.queryKey[0] !== AUTH_KEY[0] }))

export const useSetPassword = () =>
  useAuthMutation(({ current, next }) => request('/api/auth/password', { method: 'PUT', body: { current_password: current || null, new_password: next } }))

export const useRemovePassword = () =>
  useAuthMutation(current => request('/api/auth/password', { method: 'DELETE', body: { current_password: current } }))
