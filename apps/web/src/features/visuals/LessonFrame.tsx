/**
 * The "How STRATUM network graphs work" lesson: a standalone offline page built with the
 * Visualize skill (public/lessons/network-graphs.html), framed so it can sit on any page.
 * It opens in the guided Studio view and follows the workstation's theme.
 */
import { useTheme } from "@/stores/theme";
import { cn } from "@/utils/cn";

export const LESSON_SRC = "/lessons/network-graphs.html";

export function LessonFrame({ className }: { className?: string }) {
  const theme = useTheme((s) => s.theme);
  return (
    <iframe
      key={theme}
      src={`${LESSON_SRC}#mode=studio&theme=${theme}`}
      title="How STRATUM network graphs work: guided lesson"
      className={cn("block w-full border-0 bg-canvas", className)}
    />
  );
}
