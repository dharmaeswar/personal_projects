import http from "node:http";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { OpsStore, ValidationError } from "./store.js";

const ROOT = join(__dirname, "..", ".."); // compiled server lives in dist/src/
const CLIENT_DIST = join(ROOT, "client", "dist");

export function createServer(store = new OpsStore()): http.Server {
  const server = http.createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://localhost");
    const send = (status: number, body: unknown, type = "application/json") => {
      const payload = typeof body === "string" ? body : JSON.stringify(body);
      res.writeHead(status, { "Content-Type": type });
      res.end(payload);
    };
    const readBody = (): Promise<Record<string, unknown>> =>
      new Promise((resolve, reject) => {
        let raw = "";
        req.on("data", (chunk) => (raw += chunk));
        req.on("end", () => {
          if (!raw) return resolve({});
          try {
            resolve(JSON.parse(raw) as Record<string, unknown>);
          } catch {
            reject(new ValidationError("Request body must be valid JSON."));
          }
        });
      });

    const route = async () => {
      const path = url.pathname;
      const method = req.method ?? "GET";

      // Static client bundle.
      if (method === "GET" && (path === "/" || path === "/index.html")) {
        return send(200, readFileSync(join(CLIENT_DIST, "index.html"), "utf8"), "text/html");
      }
      if (method === "GET" && path === "/bundle.js") {
        return send(200, readFileSync(join(CLIENT_DIST, "bundle.js"), "utf8"), "text/javascript");
      }

      if (method === "GET" && path === "/health") {
        return send(200, { status: "ok", trucks: store.trucks.length });
      }
      if (method === "GET" && path === "/api/terminals") return send(200, store.terminals);
      if (method === "GET" && path === "/api/trucks") return send(200, store.trucks);
      if (method === "GET" && path === "/api/dispatches") return send(200, store.dispatches);
      if (method === "GET" && path === "/api/exceptions") return send(200, store.exceptions);
      if (method === "GET" && path === "/api/assets") return send(200, store.assets);
      if (method === "GET" && path === "/api/audit") return send(200, store.audit);
      if (method === "GET" && path === "/api/metrics") return send(200, store.metrics());
      if (method === "GET" && path === "/api/yard") {
        const terminal = url.searchParams.get("terminal");
        return send(
          200,
          terminal ? store.yardSlots.filter((s) => s.terminalId === terminal) : store.yardSlots,
        );
      }

      if (method === "POST" && path === "/api/dispatches") {
        const body = await readBody();
        const d = store.createDispatch({
          originTerminalId: String(body.originTerminalId ?? ""),
          destinationTerminalId: String(body.destinationTerminalId ?? ""),
          cargo: String(body.cargo ?? ""),
          scheduledDeparture: String(body.scheduledDeparture ?? ""),
          actor: typeof body.actor === "string" ? body.actor : undefined,
        });
        return send(201, d);
      }
      const dispatchAction = path.match(/^\/api\/dispatches\/([^/]+)\/(launch|complete)$/);
      if (method === "POST" && dispatchAction) {
        const [, id, action] = dispatchAction;
        const d = action === "launch" ? store.launchDispatch(id) : store.completeDispatch(id);
        return send(200, d);
      }
      const exceptionOnDispatch = path.match(/^\/api\/dispatches\/([^/]+)\/exceptions$/);
      if (method === "POST" && exceptionOnDispatch) {
        const body = await readBody();
        const kind = String(body.kind ?? "");
        if (kind !== "delay" && kind !== "recovery" && kind !== "service_hold") {
          throw new ValidationError("kind must be delay, recovery, or service_hold.");
        }
        const exc = store.reportException(exceptionOnDispatch[1], kind, String(body.detail ?? ""));
        return send(201, exc);
      }
      const resolveExc = path.match(/^\/api\/exceptions\/([^/]+)\/resolve$/);
      if (method === "POST" && resolveExc) {
        const body = await readBody();
        const resolution = String(body.resolution ?? "");
        if (resolution !== "resume" && resolution !== "deliver" && resolution !== "cancel") {
          throw new ValidationError("resolution must be resume, deliver, or cancel.");
        }
        const exc = store.resolveException(resolveExc[1], resolution, String(body.note ?? ""));
        return send(200, exc);
      }
      if (method === "POST" && path === "/api/yard/move") {
        const body = await readBody();
        const slot = store.moveToYard(String(body.truckId ?? ""), String(body.slotId ?? ""));
        return send(200, slot);
      }
      if (method === "POST" && path === "/api/yard/release") {
        const body = await readBody();
        const slot = store.releaseFromYard(String(body.truckId ?? ""));
        return send(200, slot);
      }
      return send(404, { error: `No route: ${method} ${path}` });
    };

    route().catch((err: unknown) => {
      if (err instanceof ValidationError) return send(400, { error: err.message });
      console.error(err);
      return send(500, { error: "Internal server error." });
    });
  });
  return server;
}

export function startServer(port: number, store = new OpsStore()): http.Server {
  const server = createServer(store);
  server.listen(port, () => {
    console.log(`ATO dispatch tools listening on http://localhost:${port}`);
  });
  return server;
}

if (require.main === module) {
  const port = Number(process.env.PORT ?? 3000);
  startServer(port);
}
