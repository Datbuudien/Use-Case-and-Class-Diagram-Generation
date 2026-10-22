import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { queryKeys } from '@/shared/api/query-keys'
import { loadSession, login, logout, register, type Credentials, type Registration, type User } from './api'

/** The signed-in user, or null. Pending until the silent refresh at start-up has answered. */
export function useSession(): UseQueryResult<User | null> {
  return useQuery({
    queryKey: queryKeys.session,
    queryFn: loadSession,
    staleTime: Infinity,
    // A failure here means "not signed in", not "try again".
    retry: false,
  })
}

/** The account holds the platform's ADMIN role (usage of everyone, quota limits). The services check it again. */
export const isAdmin = (user: User | null | undefined): boolean => user?.roles.includes('ADMIN') ?? false

export function useSignIn() {
  const enterApp = useEnterApp()
  return useMutation({ mutationFn: (credentials: Credentials) => login(credentials), onSuccess: enterApp })
}

export function useSignUp() {
  const enterApp = useEnterApp()
  return useMutation({ mutationFn: (registration: Registration) => register(registration), onSuccess: enterApp })
}

export function useSignOut() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  return useMutation({
    mutationFn: logout,
    // Everything cached belongs to the account that just left.
    onSettled: async () => {
      queryClient.clear()
      await navigate('/login', { replace: true })
    },
  })
}

function useEnterApp() {
  const queryClient = useQueryClient()
  return (user: User) => {
    queryClient.setQueryData(queryKeys.session, user)
  }
}
