import test from "node:test";
import assert from "node:assert/strict";
import type { AddressInfo } from "node:net";
import { createServer } from "../src/server.js";
import { OpsStore } from "../src/store.js";

async function withServer(fn: (base: string) => Promise<void>): Promise<void> {
  const server = createServer(new OpsStore());
  await new Promise<void>((resolve) => server.listen(0, resolve));
  const port = (server.address() as AddressInfo).port;
  try {
    await fn(`http://127.0.0.1:${port}`);
  } finally {
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
}

async function post(base: string, path: string, body: unknown): Promise<{ status: number; json: Record<string, unknown> }> {
  const res = await fetch(`${base}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return { status: res.status, json: (await res.json()) as Record<string, unknown> };
}

test("health, trucks, metrics and yard endpoints return seeded data", async () => {
  await withServer(async (base) => {
    const health = await fetch(`${base}/health`).then((r) => r.json()) as { status: string; trucks: number };
    assert.equal(health.status, "ok");
    assert.equal(health.trucks, 6);

    const trucks = await fetch(`${base}/api/trucks`).then((r) => r.json()) as unknown[];
    assert.equal(trucks.length, 6);

    const metrics = await fetch(`${base}/api/metrics`).then((r) => r.json()) as {
      openExceptions: number;
      deliveredCount: number;
    };
    assert.equal(metrics.openExceptions, 1);
    assert.equal(metrics.deliveredCount, 0);

    const yard = await fetch(`${base}/api/yard?terminal=HOU`).then((r) => r.json()) as unknown[];
    assert.equal(yard.length, 3);
  });
});

test("POST /api/dispatches creates, launches and completes a dispatch end to end", async () => {
  await withServer(async (base) => {
    const created = await post(base, "/api/dispatches", {
      originTerminalId: "DAL",
      destinationTerminalId: "HOU",
      cargo: "API test load",
      scheduledDeparture: "2026-12-06T14:00:00Z",
    });
    assert.equal(created.status, 201);
    assert.equal(created.json.truckId, "TRK-001");
    const id = String(created.json.id);

    const launched = await post(base, `/api/dispatches/${id}/launch`, {});
    assert.equal(launched.status, 200);
    assert.equal(launched.json.status, "in_transit");

    const exc = await post(base, `/api/dispatches/${id}/exceptions`, {
      kind: "service_hold",
      detail: "Hold for customer check.",
    });
    assert.equal(exc.status, 201);
    assert.equal(exc.json.status, "open");

    const resolved = await post(base, `/api/exceptions/${exc.json.id}/resolve`, {
      resolution: "deliver",
      note: "Hold released; delivered.",
    });
    assert.equal(resolved.status, 200);
    assert.equal(resolved.json.status, "resolved");

    const dispatches = await fetch(`${base}/api/dispatches`).then((r) => r.json()) as { id: string; status: string }[];
    assert.equal(dispatches.find((d) => d.id === id)?.status, "delivered");
  });
});

test("API rejects bad input with 400 and unknown routes with 404", async () => {
  await withServer(async (base) => {
    const sameTerminals = await post(base, "/api/dispatches", {
      originTerminalId: "DAL",
      destinationTerminalId: "DAL",
      cargo: "x",
      scheduledDeparture: "2026-12-06T14:00:00Z",
    });
    assert.equal(sameTerminals.status, 400);
    assert.match(String(sameTerminals.json.error), /must differ/);

    const badKind = await post(base, "/api/dispatches/DSP-0001/exceptions", {
      kind: "nope",
      detail: "x",
    });
    assert.equal(badKind.status, 400);

    const unknown = await fetch(`${base}/api/nope`);
    assert.equal(unknown.status, 404);

    const badJson = await fetch(`${base}/api/dispatches`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{not json",
    });
    assert.equal(badJson.status, 400);
  });
});

test("yard move and release work through the API", async () => {
  await withServer(async (base) => {
    const moved = await post(base, "/api/yard/move", { truckId: "TRK-006", slotId: "Y-ELP-1" });
    assert.equal(moved.status, 200);
    assert.equal(moved.json.truckId, "TRK-006");

    const occupied = await post(base, "/api/yard/move", { truckId: "TRK-004", slotId: "Y-ELP-1" });
    assert.equal(occupied.status, 400);

    const released = await post(base, "/api/yard/release", { truckId: "TRK-006" });
    assert.equal(released.status, 200);
    assert.equal(released.json.truckId, null);
  });
});
