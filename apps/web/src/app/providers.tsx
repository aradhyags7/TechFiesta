import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { TooltipProvider } from "@/components/ui/tooltip";
import { isApiProblem, isUnavailable } from "@/api/http";

/**
 * One retry, except where it cannot help: a route that is not served, an answer
 * outside the contract, or a 4xx from the API (e.g. 401 without the test header).
 */
export function retryOnce(failures: number, error: unknown): boolean {
  if (isUnavailable(error)) return false;
  if (isApiProblem(error) && error.status !== null && error.status >= 400 && error.status < 500) return false;
  return failures < 1;
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { staleTime: 30_000, refetchOnWindowFocus: false, retry: retryOnce },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <TooltipProvider delayDuration={300}>{children}</TooltipProvider>
    </QueryClientProvider>
  );
}
