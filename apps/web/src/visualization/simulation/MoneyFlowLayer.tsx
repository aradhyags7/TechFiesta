/**
 * Transparent PixiJS layer over the overview graph. Each applied
 * transactions.ingested event sends one particle from sender to receiver, keyed
 * by its event_id. Read-only: it subscribes to the playback store and never
 * writes to it. A seek or reset (new generation) clears it.
 */
import { useEffect, useRef, useState } from "react";
import { Application, Graphics, Sprite, type Texture } from "pixi.js";
import { usePlayback } from "@/stores/playback";
import { currentTokens, useTheme } from "@/stores/theme";
import type { OverviewView } from "@/visualization/graph/overviewView";
import { ParticleField, type Particle } from "./particles";

const RADIUS = 5;

export function MoneyFlowLayer({ view }: { view: React.RefObject<OverviewView | null> }) {
  const host = useRef<HTMLDivElement>(null);
  const [skipped, setSkipped] = useState(0);

  useEffect(() => {
    const el = host.current!;
    const field = new ParticleField();
    const sprites = new Map<string, Sprite>();
    const app = new Application();
    let texture: Texture | null = null;
    let disposed = false;

    // The dot is drawn once into a texture; a change of colours draws it again and swaps it in.
    const makeTexture = () => {
      const { color } = currentTokens();
      const dot = new Graphics()
        .circle(0, 0, RADIUS)
        .fill(color.fg)
        .stroke({ color: color.accent, width: 2 });
      const old = texture;
      texture = app.renderer.generateTexture({ target: dot, resolution: 2 });
      dot.destroy();
      for (const s of sprites.values()) s.texture = texture;
      old?.destroy(true);
    };

    const removeSprite = (id: string) => {
      sprites.get(id)?.destroy();
      sprites.delete(id);
    };
    const draw = (p: Particle, progress: number) => {
      const from = view.current?.toScreen(p.source);
      const to = view.current?.toScreen(p.target);
      if (!from || !to || !texture) return;
      let s = sprites.get(p.eventId);
      if (!s) {
        s = new Sprite(texture);
        s.anchor.set(0.5);
        app.stage.addChild(s);
        sprites.set(p.eventId, s);
      }
      s.position.set(from[0] + (to[0] - from[0]) * progress, from[1] + (to[1] - from[1]) * progress);
      s.alpha = Math.min(1, (1 - progress) * 4);
    };
    const tick = () => {
      const drawn = new Set<string>();
      field.step(performance.now(), (id) => view.current?.toScreen(id) != null, (p, progress) => {
        drawn.add(p.eventId);
        draw(p, progress);
      });
      for (const id of sprites.keys()) if (!drawn.has(id)) removeSprite(id);
      el.dataset.liveParticles = String(field.size);
      if (field.size === 0) app.ticker.stop(); // after this frame, nothing left to draw
    };

    const init = app
      .init({
        resizeTo: el,
        backgroundAlpha: 0,
        antialias: true,
        autoDensity: true,
        resolution: Math.min(2, window.devicePixelRatio),
        preference: "webgl",
        autoStart: false,
      })
      .then(() => {
        if (disposed) return;
        makeTexture();
        app.canvas.setAttribute("aria-hidden", "true");
        el.appendChild(app.canvas);
        app.ticker.add(tick);
        if (field.size > 0) app.ticker.start();
      });
    // Without Pixi the graph, table and highlighted edges still show every event.
    init.catch((e: unknown) => console.warn("Money movement animation is off:", e));

    // Pixi's resizeTo only follows window resizes, not a panel opening beside the graph.
    const resize = new ResizeObserver(() => texture && app.queueResize());
    resize.observe(el);

    const unsubscribe = usePlayback.subscribe((s, prev) => {
      if (s.generation !== prev.generation) {
        field.clear();
        for (const id of sprites.keys()) removeSprite(id);
        setSkipped(0);
        if (texture) app.render();
        return;
      }
      // The store applies one event per update, and only after its stale and duplicate checks.
      const event = s.events.at(-1);
      if (s.events === prev.events || !event) return;
      if (field.add(event, performance.now())) {
        el.dataset.lastEventId = event.event_id;
        if (texture) app.ticker.start();
      } else {
        setSkipped(field.skipped);
      }
    });

    const unsubscribeTheme = useTheme.subscribe((s, prev) => {
      if (s.theme === prev.theme || !texture) return;
      makeTexture();
      app.render();
    });

    return () => {
      disposed = true;
      unsubscribe();
      unsubscribeTheme();
      resize.disconnect();
      const destroy = () => app.destroy({ removeView: true }, { children: true, texture: true });
      void init.then(destroy, () => {});
    };
  }, [view]);

  return (
    <div ref={host} className="pointer-events-none absolute inset-0 overflow-hidden" data-testid="money-flow">
      {skipped > 0 && (
        <p className="absolute right-3 bottom-3 rounded bg-surface/90 px-2 py-1 text-[11px] text-fg-muted">
          {skipped} events not animated. Their records are all in the stream below.
        </p>
      )}
    </div>
  );
}
