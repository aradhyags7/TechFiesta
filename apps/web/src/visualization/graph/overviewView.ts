/** What an overlay needs from the overview renderer, whichever library draws it. */
export interface OverviewView {
  /** CSS pixels from the graph's top left, or null if the account is not drawn. */
  toScreen: (accountId: string) => [number, number] | null;
}

let webgl2: boolean | null = null;

/** cosmos.gl needs WebGL2 with float render targets. */
export function hasWebGL2(): boolean {
  if (webgl2 === null) {
    const gl = document.createElement("canvas").getContext("webgl2");
    webgl2 = !!gl?.getExtension("EXT_color_buffer_float");
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
  }
  return webgl2;
}
