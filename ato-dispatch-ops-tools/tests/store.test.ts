import test from "node:test";
import assert from "node:assert/strict";
import { OpsStore, ValidationError } from "../src/store.js";

function fresh(): OpsStore {
  return new OpsStore();
}

test("seed data: 6 trucks, 3 terminals, 1 in-transit dispatch, 1 open exception", () => {
  const s = fresh();
  assert.equal(s.trucks.length, 6);
  assert.equal(s.terminals.length, 3);
  assert.equal(s.dispatches.length, 1);
  assert.equal(s.exceptions.filter((e) => e.status === "open").length, 1);
  assert.equal(s.metrics().openExceptions, 1);
});

test("auto-assignment picks the available truck with fewest miles since inspection", () => {
  const s = fresh();
  const d = s.createDispatch({
    originTerminalId: "DAL",
    destinationTerminalId: "HOU",
    cargo: "Electronics, 4 pallets",
    scheduledDeparture: "2026-12-06T14:00:00Z",
  });
  // TRK-001 (1,200 miles) beats TRK-002 (dispatched) and TRK-003 (maintenance).
  assert.equal(d.truckId, "TRK-001");
  assert.equal(d.trailerId, "TRL-02");
  assert.equal(d.status, "scheduled");
  assert.match(d.assignmentNote ?? "", /lowest miles since inspection/);
  assert.equal(s.truck("TRK-001").status, "dispatched");
});

test("createDispatch leaves a dispatch unassigned when no truck is free", () => {
  const s = fresh();
  // Occupy every Dallas truck: TRK-001 and TRK-002 via dispatches, TRK-003 is in maintenance.
  s.createDispatch({
    originTerminalId: "DAL",
    destinationTerminalId: "HOU",
    cargo: "Load A",
    scheduledDeparture: "2026-12-06T14:00:00Z",
  });
  const d = s.createDispatch({
    originTerminalId: "DAL",
    destinationTerminalId: "ELP",
    cargo: "Load B",
    scheduledDeparture: "2026-12-06T15:00:00Z",
  });
  assert.equal(d.truckId, null);
  assert.match(d.assignmentNote ?? "", /No truck or trailer free/);
});

test("createDispatch rejects same origin and destination, empty cargo, bad date", () => {
  const s = fresh();
  assert.throws(
    () =>
      s.createDispatch({
        originTerminalId: "DAL",
        destinationTerminalId: "DAL",
        cargo: "x",
        scheduledDeparture: "2026-12-06T14:00:00Z",
      }),
    ValidationError,
  );
  assert.throws(
    () =>
      s.createDispatch({
        originTerminalId: "DAL",
        destinationTerminalId: "HOU",
        cargo: "   ",
        scheduledDeparture: "2026-12-06T14:00:00Z",
      }),
    ValidationError,
  );
  assert.throws(
    () =>
      s.createDispatch({
        originTerminalId: "DAL",
        destinationTerminalId: "HOU",
        cargo: "x",
        scheduledDeparture: "not-a-date",
      }),
    ValidationError,
  );
  assert.throws(
    () =>
      s.createDispatch({
        originTerminalId: "XXX",
        destinationTerminalId: "HOU",
        cargo: "x",
        scheduledDeparture: "2026-12-06T14:00:00Z",
      }),
    ValidationError,
  );
});

test("launch then complete frees the truck and trailer at the destination", () => {
  const s = fresh();
  const d = s.createDispatch({
    originTerminalId: "HOU",
    destinationTerminalId: "DAL",
    cargo: "Parts, 1 pallet",
    scheduledDeparture: "2026-12-06T09:00:00Z",
  });
  assert.equal(d.truckId, "TRK-004");
  s.launchDispatch(d.id);
  assert.equal(s.dispatch(d.id).status, "in_transit");
  assert.throws(() => s.launchDispatch(d.id), ValidationError);
  s.completeDispatch(d.id);
  assert.equal(s.dispatch(d.id).status, "delivered");
  const truck = s.truck("TRK-004");
  assert.equal(truck.status, "available");
  assert.equal(truck.terminalId, "DAL");
  assert.equal(truck.trailerId, null);
  assert.equal(s.assets.find((a) => a.id === d.trailerId)?.status, "available");
  assert.equal(s.metrics().deliveredCount, 1);
});

test("service_hold pauses the dispatch; resume returns it to in-transit", () => {
  const s = fresh();
  const exc = s.reportException("DSP-0001", "service_hold", "Customer asked to hold the load.", "dispatcher");
  assert.equal(exc.status, "open");
  assert.equal(s.dispatch("DSP-0001").status, "on_hold");
  const resolved = s.resolveException(exc.id, "resume", "Customer released the hold.");
  assert.equal(resolved.status, "resolved");
  assert.equal(s.dispatch("DSP-0001").status, "in_transit");
  // The seeded delay exception (EXC-0001) is still open; only the new one closed.
  assert.equal(s.metrics().openExceptions, 1);
});

test("resolve with deliver completes the dispatch; resolve with cancel frees the truck", () => {
  const s = fresh();
  const exc = s.reportException("DSP-0001", "recovery", "Truck recovered after roadside stop.");
  s.resolveException(exc.id, "deliver", "Load handed over at Houston dock.");
  assert.equal(s.dispatch("DSP-0001").status, "delivered");
  assert.equal(s.truck("TRK-002").status, "available");
  assert.equal(s.truck("TRK-002").terminalId, "HOU");

  const s2 = fresh();
  const d = s2.createDispatch({
    originTerminalId: "HOU",
    destinationTerminalId: "DAL",
    cargo: "Cancel me",
    scheduledDeparture: "2026-12-06T09:00:00Z",
  });
  s2.launchDispatch(d.id);
  const exc2 = s2.reportException(d.id, "delay", "Storm delay.");
  s2.resolveException(exc2.id, "cancel", "Shipper cancelled the load.");
  assert.equal(s2.dispatch(d.id).status, "cancelled");
  assert.equal(s2.truck(d.truckId as string).status, "available");
});

test("exceptions require an in-transit dispatch and a detail; double resolve fails", () => {
  const s = fresh();
  const d = s.createDispatch({
    originTerminalId: "DAL",
    destinationTerminalId: "HOU",
    cargo: "Not launched yet",
    scheduledDeparture: "2026-12-06T14:00:00Z",
  });
  assert.throws(() => s.reportException(d.id, "delay", "Too early."), ValidationError);
  assert.throws(() => s.reportException("DSP-0001", "delay", "   "), ValidationError);
  const exc = s.reportException("DSP-0001", "delay", "Traffic jam.");
  assert.throws(() => s.resolveException(exc.id, "resume", "   "), ValidationError);
  s.resolveException(exc.id, "resume", "Traffic cleared.");
  assert.throws(() => s.resolveException(exc.id, "resume", "Again."), ValidationError);
});

test("yard move and release enforce occupancy and truck state", () => {
  const s = fresh();
  // TRK-005 is already yarded in HOU slot B3.
  assert.throws(() => s.moveToYard("TRK-005", "Y-HOU-1"), ValidationError);
  assert.throws(() => s.moveToYard("TRK-003", "Y-DAL-1"), ValidationError); // maintenance
  assert.throws(() => s.moveToYard("TRK-001", "Y-HOU-3"), ValidationError); // occupied
  const slot = s.moveToYard("TRK-001", "Y-DAL-1");
  assert.equal(slot.truckId, "TRK-001");
  assert.equal(s.truck("TRK-001").status, "in_yard");
  assert.equal(s.metrics().yardOccupancy.DAL.occupied, 1);
  const released = s.releaseFromYard("TRK-001");
  assert.equal(released.truckId, null);
  assert.equal(s.truck("TRK-001").status, "available");
  assert.throws(() => s.releaseFromYard("TRK-001"), ValidationError);
});

test("every mutation appends an audit event", () => {
  const s = fresh();
  const before = s.audit.length;
  const d = s.createDispatch({
    originTerminalId: "DAL",
    destinationTerminalId: "HOU",
    cargo: "Audit check",
    scheduledDeparture: "2026-12-06T14:00:00Z",
  });
  s.launchDispatch(d.id);
  assert.equal(s.audit.length, before + 2);
  assert.equal(s.audit[s.audit.length - 1].action, "launch_dispatch");
  assert.equal(s.audit[s.audit.length - 1].entityId, d.id);
});
