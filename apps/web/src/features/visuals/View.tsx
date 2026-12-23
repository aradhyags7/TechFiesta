/**
 * /artifacts/visuals: the network-graphs lesson on its own page, for review. Once it is
 * approved it moves onto the home page (LessonFrame) and this route goes away.
 */
import { Link } from "react-router";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LessonFrame } from "./LessonFrame";

export function VisualsView() {
  return (
    <div className="flex h-dvh flex-col bg-canvas text-fg">
      <header className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-2">
        <Link to="/welcome" className="font-mono text-sm font-bold tracking-[0.35em] text-accent">
          STRATUM
        </Link>
        <h1 className="text-sm font-normal text-fg-muted">How the network graphs work</h1>
        <Badge tone="review">Draft for review</Badge>
        <nav className="ml-auto flex gap-2" aria-label="Leave the lesson">
          <Button asChild variant="ghost" size="sm">
            <Link to="/welcome">Home</Link>
          </Button>
          <Button asChild variant="outline" size="sm">
            <Link to="/">Open the workstation</Link>
          </Button>
        </nav>
      </header>
      <LessonFrame className="min-h-0 flex-1" />
    </div>
  );
}
