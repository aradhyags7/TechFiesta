import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/utils/cn";

const badgeVariants = cva("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-normal uppercase tracking-wide border", {
  variants: {
    tone: {
      neutral: "border-border text-fg-muted",
      accent: "border-accent/40 text-accent bg-accent/10",
      // Light text: crimson on its own tint is under 4.5:1 on surface-2.
      risk: "border-risk/70 text-fg bg-risk/10",
      review: "border-review/40 text-review bg-review/10",
      inferred: "border-inferred/40 text-inferred bg-inferred/10 border-dashed",
      bystander: "border-bystander/40 text-bystander bg-bystander/10",
      simulated: "border-simulated/50 text-simulated bg-simulated/10 border-dashed",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({ className, tone, ...props }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
