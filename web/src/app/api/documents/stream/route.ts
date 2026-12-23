import { NextRequest } from "next/server";
import { getCollections } from "@/lib/mongodb";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

/**
 * Server-Sent Events (SSE) stream for live upload/worker progress.
 * Replaces repeated browser polling with a single lightweight HTTP stream
 * that closes automatically once all queued/processing jobs finish.
 */
export async function GET(req: NextRequest) {
  const encoder = new TextEncoder();

  const stream = new ReadableStream({
    async start(controller) {
      let closed = false;
      const onAbort = () => {
        closed = true;
        try {
          controller.close();
        } catch {
          // ignore
        }
      };
      req.signal.addEventListener("abort", onAbort);

      const sendEvent = (event: string, data: unknown) => {
        if (closed) return;
        const payload = `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
        controller.enqueue(encoder.encode(payload));
      };

      try {
        const { documents } = await getCollections();
        let idleTicks = 0;

        while (!closed) {
          const docs = await documents
            .find({})
            .sort({ createdAt: -1 })
            .limit(100)
            .toArray();

          const serialized = docs.map((d) => ({
            ...d,
            _id: String(d._id),
          })) as Array<Record<string, unknown> & { _id: string; status?: string }>;
          const activeCount = serialized.filter(
            (d) => d.status === "queued" || d.status === "processing"
          ).length;

          sendEvent("progress", { documents: serialized, activeCount });

          if (activeCount === 0) {
            idleTicks++;
            if (idleTicks >= 2) {
              sendEvent("done", { activeCount: 0 });
              break;
            }
          } else {
            idleTicks = 0;
          }

          await new Promise((res) => setTimeout(res, 800));
        }
      } catch (err) {
        console.error("SSE stream error:", err);
        sendEvent("error", { message: "Stream disconnected" });
      } finally {
        req.signal.removeEventListener("abort", onAbort);
        if (!closed) {
          try {
            controller.close();
          } catch {
            // ignore
          }
        }
      }
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
    },
  });
}
