import { useMutation, useQueryClient } from "@tanstack/react-query";
import { getSource } from "../client";
import type { CounterfactualRequest, Feedback } from "../generated/contracts";

/** Prism. Each scenario keeps its own ID; the baseline is never overwritten. */
export const useSubmitCounterfactual = () =>
  useMutation({ mutationFn: (req: CounterfactualRequest) => getSource().submitCounterfactual(req) });

/** Human review. Shows the server acknowledgement; never takes account action. */
export const useSubmitFeedback = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (fb: Feedback) => getSource().submitFeedback(fb),
    onSuccess: (_ack, fb) => qc.invalidateQueries({ queryKey: ["case", fb.case_id] }),
  });
};
