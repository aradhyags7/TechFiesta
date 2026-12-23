import { describe, expect, it } from "vitest";
import { parseBlock, readSse, type SseFrame } from "@/api/sse";

const streamOf = (chunks: string[]) =>
  new ReadableStream<Uint8Array>({
    start(c) {
      const enc = new TextEncoder();
      for (const ch of chunks) c.enqueue(enc.encode(ch));
      c.close();
    },
  });

const collect = async (chunks: string[]) => {
  const out: SseFrame[] = [];
  for await (const f of readSse(streamOf(chunks))) out.push(f);
  return out;
};

describe("SSE parsing", () => {
  it("reads id, event and data, and keeps comments apart", () => {
    expect(parseBlock("id: e1\nevent: transactions.ingested\ndata: {\"a\":1}")).toEqual({ kind: "event", id: "e1", event: "transactions.ingested", data: '{"a":1}' });
    expect(parseBlock(": keepalive")).toEqual({ kind: "comment", text: "keepalive" });
    expect(parseBlock("data: one\ndata: two")).toEqual({ kind: "event", id: null, event: "message", data: "one\ntwo" });
    expect(parseBlock("id: e2")).toBeNull();
  });

  it("joins frames split across chunks and line endings", async () => {
    const frames = await collect(["id: e1\nevent: x\nda", "ta: {}\n", "\n: keepalive\r\n\r\nid: e2\r\nevent: y\r\ndata: 2\r\n\r\n", "id: e3\ndata: incomplete"]);
    expect(frames).toEqual([
      { kind: "event", id: "e1", event: "x", data: "{}" },
      { kind: "comment", text: "keepalive" },
      { kind: "event", id: "e2", event: "y", data: "2" },
    ]);
  });
});
