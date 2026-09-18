import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { RouterProvider } from 'react-router/dom'
import { Toaster } from 'sonner'
import { TooltipProvider } from '@/shared/ui/tooltip'
import { router } from './router'

const queryClient = new QueryClient({
  defaultOptions: {
    // A failed call is reported to the user; repeating it silently only delays the message. Calls that are worth
    // retrying say so themselves.
    queries: { retry: false, refetchOnWindowFocus: false },
  },
})

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={300}>
        <RouterProvider router={router} />
        <Toaster position="bottom-right" richColors closeButton />
      </TooltipProvider>
    </QueryClientProvider>
  )
}
