/**
 * Illustrative background accounts around the named ones. Seeded, so every visit is
 * the same. They have no score, role or case, and are labelled as illustrative on
 * the page. Their links join background accounts only, so no transfer is drawn
 * to or from an account in the fixture that the fixture does not record.
 */
import { BACKGROUND_GROUPS } from "../content";

export interface BackgroundNode { id: string; x: number; z: number; group: number }
export interface BackgroundLink { from: string; to: string }

export function backgroundSite(named: { x: number; z: number }[]): { nodes: BackgroundNode[]; links: BackgroundLink[] } {
  let seed = 11;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const placed = named.map((n) => ({ x: n.x, z: n.z }));
  const nodes: BackgroundNode[] = [];
  const links: BackgroundLink[] = [];
  const groups: string[][] = [];
  BACKGROUND_GROUPS.forEach(([cx, cz], g) => {
    const ids: string[] = [];
    for (let i = 0; i < 12; i++) {
      let x = 0, z = 0, n = 0;
      do {
        const a = rnd() * 6.283, r = 0.25 + 1.25 * Math.sqrt(rnd());
        x = cx + Math.cos(a) * r;
        z = cz + Math.sin(a) * r * 0.8;
      } while (n++ < 30 && placed.some((o) => Math.hypot(o.x - x, o.z - z) < 0.42));
      const id = `g${g}-${i}`;
      nodes.push({ id, x, z, group: g });
      placed.push({ x, z });
      // Two draws the approved layout made for values this page does not show; kept so positions match it.
      rnd();
      rnd();
      if (i) links.push({ from: ids[Math.floor(Math.pow(rnd(), 2) * ids.length)]!, to: id });
      ids.push(id);
    }
    groups.push(ids);
  });
  // Each group joins the nearest account of another background group.
  groups.forEach((ids, g) => {
    const from = nodes.find((n) => n.id === ids[3])!;
    const to = nodes.filter((n) => n.group !== g).reduce((a, b) => (Math.hypot(b.x - from.x, b.z - from.z) < Math.hypot(a.x - from.x, a.z - from.z) ? b : a));
    links.push({ from: from.id, to: to.id });
  });
  return { nodes, links };
}
