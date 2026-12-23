/**
 * Server-sent events over fetch. The browser's EventSource cannot send headers,
 * and the event routes need Last-Event-ID set by the client on resume, so the
 * stream is read from a fetch body instead (HTML Living Standard, "Interpreting
 * an event stream").
 */

export type SseFrame =
  /** A comment line, e.g. the backend's ": keepalive" heartbeat. */
  | { kind: "comment"; text: string }
  | { kind: "event"; id: string | null; event: string; data: string };

/** Parses one block of lines (between blank lines). Null when it holds nothing to dispatch. */
export function parseBlock(block: string): SseFrame | null {
  let id: string | null = null;
  let event = "message";
  const data: string[] = [];
  let comment: string | null = null;
  for (const line of block.split(/\r\n|\r|\n/)) {
    if (line === "") continue;
    if (line.startsWith(":")) {
      comment ??= line.slice(1).trimStart();
      continue;
    }
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
    if (field === "id" && !value.includes("\0")) id = value;
    else if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  if (data.length > 0) return { kind: "event", id, event, data: data.join("\n") };
  return comment !== null ? { kind: "comment", text: comment } : null;
}

/** Yields frames as they arrive. Ends when the server closes the stream. */
export async function* readSse(body: ReadableStream<Uint8Array>): AsyncGenerator<SseFrame> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      for (;;) {
        const m = /\r\n\r\n|\n\n|\r\r/.exec(buffer);
        if (!m) break;
        const block = buffer.slice(0, m.index);
        buffer = buffer.slice(m.index + m[0].length);
        const frame = parseBlock(block);
        if (frame) yield frame;
      }
    }
    // An incomplete block at the end is discarded, as the standard says.
  } finally {
    reader.releaseLock();
  }
}
