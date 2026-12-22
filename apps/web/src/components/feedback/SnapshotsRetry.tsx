/**
 * Try again, beside an inline "Unavailable" whose cause is the snapshots answer
 * (live: /snapshots failed or is unusable, and the source keeps that answer until
 * refresh()). Renders nothing while snapshots load or are fine, and in fixture mode.
 */
import { useQueryClient } from "@tanstack/react-query";
import { getSource } from "@/api/client";
import { isApiProblem, isUnavailable } from "@/api/http";
import { useSnapshots } from "@/api/queries";
import { Button } from "@/components/ui/button";

export function SnapshotsRetry() {
  const qc = useQueryClient();
  const { isError, error } = useSnapshots();
  if (!isError || !((isUnavailable(error) && error.retryable) || isApiProblem(error))) return null;
  return (
    <Button
      size="sm"
      variant="outline"
      className="h-6 px-2 text-[11px]"
      aria-label="Try again: snapshots"
      onClick={() => {
        getSource().refresh?.();
        void qc.invalidateQueries();
      }}
    >
      Try again
    </Button>
  );
}
