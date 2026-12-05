import {
  Asset,
  AuditEvent,
  Dispatch,
  Metrics,
  OpsException,
  Terminal,
  Truck,
  YardSlot,
} from "./types.js";

export class ValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ValidationError";
  }
}

function nowIso(): string {
  return new Date().toISOString();
}

let seq = 100; // Seeded records use 0001-style ids; generated ids start at 0101 to avoid collisions.
function nextId(prefix: string): string {
  seq += 1;
  return `${prefix}-${String(seq).padStart(4, "0")}`;
}

/** In-memory store mirroring the PostgreSQL schema in db/schema.sql. */
export class OpsStore {
  terminals: Terminal[] = [];
  trucks: Truck[] = [];
  dispatches: Dispatch[] = [];
  exceptions: OpsException[] = [];
  yardSlots: YardSlot[] = [];
  assets: Asset[] = [];
  audit: AuditEvent[] = [];

  constructor() {
    this.seed();
  }

  private recordAudit(
    actor: string,
    action: string,
    entity: string,
    entityId: string,
    detail: string,
  ): void {
    this.audit.push({
      id: nextId("aud"),
      at: nowIso(),
      actor,
      action,
      entity,
      entityId,
      detail,
    });
  }

  private seed(): void {
    this.terminals = [
      { id: "DAL", name: "Dallas Terminal", city: "Dallas, TX" },
      { id: "HOU", name: "Houston Terminal", city: "Houston, TX" },
      { id: "ELP", name: "El Paso Terminal", city: "El Paso, TX" },
    ];
    this.trucks = [
      { id: "TRK-001", unit: "AUR-101", terminalId: "DAL", status: "available", trailerId: null, milesSinceInspection: 1200, odometerMiles: 48200 },
      { id: "TRK-002", unit: "AUR-102", terminalId: "DAL", status: "available", trailerId: null, milesSinceInspection: 3400, odometerMiles: 51700 },
      { id: "TRK-003", unit: "AUR-103", terminalId: "DAL", status: "maintenance", trailerId: null, milesSinceInspection: 9800, odometerMiles: 61400 },
      { id: "TRK-004", unit: "AUR-201", terminalId: "HOU", status: "available", trailerId: null, milesSinceInspection: 800, odometerMiles: 44900 },
      { id: "TRK-005", unit: "AUR-202", terminalId: "HOU", status: "in_yard", trailerId: null, milesSinceInspection: 2100, odometerMiles: 50300 },
      { id: "TRK-006", unit: "AUR-301", terminalId: "ELP", status: "available", trailerId: null, milesSinceInspection: 5600, odometerMiles: 58800 },
    ];
    this.assets = [
      { id: "TRL-01", kind: "trailer", unit: "TRL-501", status: "available", terminalId: "DAL" },
      { id: "TRL-02", kind: "trailer", unit: "TRL-502", status: "available", terminalId: "DAL" },
      { id: "TRL-03", kind: "trailer", unit: "TRL-503", status: "available", terminalId: "HOU" },
      { id: "TRL-04", kind: "trailer", unit: "TRL-504", status: "maintenance", terminalId: "HOU" },
      { id: "DLY-01", kind: "dolly", unit: "DLY-101", status: "available", terminalId: "DAL" },
    ];
    this.yardSlots = [
      { id: "Y-DAL-1", terminalId: "DAL", slot: "A1", truckId: null },
      { id: "Y-DAL-2", terminalId: "DAL", slot: "A2", truckId: null },
      { id: "Y-DAL-3", terminalId: "DAL", slot: "A3", truckId: null },
      { id: "Y-HOU-1", terminalId: "HOU", slot: "B1", truckId: null },
      { id: "Y-HOU-2", terminalId: "HOU", slot: "B2", truckId: null },
      { id: "Y-HOU-3", terminalId: "HOU", slot: "B3", truckId: "TRK-005" },
      { id: "Y-ELP-1", terminalId: "ELP", slot: "C1", truckId: null },
    ];
    this.dispatches = [
      {
        id: "DSP-0001",
        reference: "ATO-2026-0001",
        originTerminalId: "DAL",
        destinationTerminalId: "HOU",
        truckId: "TRK-002",
        trailerId: "TRL-01",
        cargo: "General freight, 2 pallets",
        scheduledDeparture: "2026-12-05T14:00:00Z",
        status: "in_transit",
        assignmentNote: "Auto-assigned: lowest miles since inspection at DAL.",
        createdAt: "2026-12-05T08:00:00Z",
      },
    ];
    const t2 = this.trucks.find((t) => t.id === "TRK-002");
    if (t2) {
      t2.status = "dispatched";
      t2.trailerId = "TRL-01";
    }
    const trl1 = this.assets.find((a) => a.id === "TRL-01");
    if (trl1) trl1.status = "in_use";
    this.exceptions = [
      {
        id: "EXC-0001",
        dispatchId: "DSP-0001",
        kind: "delay",
        detail: "Road closure on I-45, ETA slipped 45 minutes.",
        status: "open",
        resolution: null,
        createdAt: "2026-12-05T11:30:00Z",
        resolvedAt: null,
      },
    ];
  }

  terminal(id: string): Terminal {
    const t = this.terminals.find((x) => x.id === id);
    if (!t) throw new ValidationError(`Unknown terminal: ${id}`);
    return t;
  }

  truck(id: string): Truck {
    const t = this.trucks.find((x) => x.id === id);
    if (!t) throw new ValidationError(`Unknown truck: ${id}`);
    return t;
  }

  dispatch(id: string): Dispatch {
    const d = this.dispatches.find((x) => x.id === id);
    if (!d) throw new ValidationError(`Unknown dispatch: ${id}`);
    return d;
  }

  /** Pick the best available truck at a terminal: lowest miles since inspection. */
  pickTruck(terminalId: string): Truck | null {
    const candidates = this.trucks
      .filter((t) => t.terminalId === terminalId && t.status === "available")
      .sort((a, b) => a.milesSinceInspection - b.milesSinceInspection);
    return candidates[0] ?? null;
  }

  pickTrailer(terminalId: string): Asset | null {
    return (
      this.assets.find(
        (a) =>
          a.kind === "trailer" &&
          a.terminalId === terminalId &&
          a.status === "available",
      ) ?? null
    );
  }

  createDispatch(input: {
    originTerminalId: string;
    destinationTerminalId: string;
    cargo: string;
    scheduledDeparture: string;
    actor?: string;
  }): Dispatch {
    this.terminal(input.originTerminalId);
    this.terminal(input.destinationTerminalId);
    if (input.originTerminalId === input.destinationTerminalId) {
      throw new ValidationError("Origin and destination terminals must differ.");
    }
    if (!input.cargo || !input.cargo.trim()) {
      throw new ValidationError("Cargo description is required.");
    }
    if (Number.isNaN(Date.parse(input.scheduledDeparture))) {
      throw new ValidationError("scheduledDeparture must be an ISO date string.");
    }
    const truck = this.pickTruck(input.originTerminalId);
    const trailer = this.pickTrailer(input.originTerminalId);
    const id = nextId("DSP");
    const dispatch: Dispatch = {
      id,
      reference: `ATO-2026-${id.slice(-4)}`,
      originTerminalId: input.originTerminalId,
      destinationTerminalId: input.destinationTerminalId,
      truckId: truck ? truck.id : null,
      trailerId: trailer ? trailer.id : null,
      cargo: input.cargo.trim(),
      scheduledDeparture: input.scheduledDeparture,
      status: "scheduled",
      assignmentNote:
        truck && trailer
          ? "Auto-assigned: lowest miles since inspection at origin terminal."
          : "No truck or trailer free at origin terminal; assign manually before launch.",
      createdAt: nowIso(),
    };
    this.dispatches.push(dispatch);
    if (truck) {
      truck.status = "dispatched";
      truck.trailerId = trailer ? trailer.id : null;
    }
    if (trailer) trailer.status = "in_use";
    this.recordAudit(
      input.actor ?? "dispatcher",
      "create_dispatch",
      "dispatch",
      id,
      `Created ${dispatch.reference} ${input.originTerminalId} -> ${input.destinationTerminalId}.`,
    );
    return dispatch;
  }

  launchDispatch(id: string, actor = "dispatcher"): Dispatch {
    const d = this.dispatch(id);
    if (d.status !== "scheduled") {
      throw new ValidationError(`Dispatch ${id} is ${d.status}; only scheduled dispatches can launch.`);
    }
    if (!d.truckId) {
      throw new ValidationError(`Dispatch ${id} has no truck assigned; assign one before launch.`);
    }
    d.status = "in_transit";
    this.recordAudit(actor, "launch_dispatch", "dispatch", id, `${d.reference} launched with truck ${d.truckId}.`);
    return d;
  }

  completeDispatch(id: string, actor = "dispatcher"): Dispatch {
    const d = this.dispatch(id);
    if (d.status !== "in_transit" && d.status !== "on_hold") {
      throw new ValidationError(`Dispatch ${id} is ${d.status}; only in-transit dispatches can complete.`);
    }
    d.status = "delivered";
    const truck = d.truckId ? this.trucks.find((t) => t.id === d.truckId) : undefined;
    if (truck) {
      truck.status = "available";
      truck.terminalId = d.destinationTerminalId;
      truck.trailerId = null;
    }
    if (d.trailerId) {
      const trailer = this.assets.find((a) => a.id === d.trailerId);
      if (trailer) {
        trailer.status = "available";
        trailer.terminalId = d.destinationTerminalId;
      }
    }
    this.recordAudit(actor, "complete_dispatch", "dispatch", id, `${d.reference} delivered at ${d.destinationTerminalId}.`);
    return d;
  }

  reportException(
    dispatchId: string,
    kind: "delay" | "recovery" | "service_hold",
    detail: string,
    actor = "dispatcher",
  ): OpsException {
    const d = this.dispatch(dispatchId);
    if (d.status !== "in_transit" && d.status !== "launched") {
      throw new ValidationError(`Dispatch ${dispatchId} is ${d.status}; exceptions apply to in-transit dispatches.`);
    }
    if (!detail || !detail.trim()) {
      throw new ValidationError("Exception detail is required.");
    }
    const exc: OpsException = {
      id: nextId("EXC"),
      dispatchId,
      kind,
      detail: detail.trim(),
      status: "open",
      resolution: null,
      createdAt: nowIso(),
      resolvedAt: null,
    };
    this.exceptions.push(exc);
    if (kind === "service_hold") d.status = "on_hold";
    this.recordAudit(actor, "report_exception", "exception", exc.id, `${kind} on ${d.reference}: ${detail.trim()}`);
    return exc;
  }

  resolveException(
    id: string,
    resolution: "resume" | "deliver" | "cancel",
    note: string,
    actor = "dispatcher",
  ): OpsException {
    const exc = this.exceptions.find((e) => e.id === id);
    if (!exc) throw new ValidationError(`Unknown exception: ${id}`);
    if (exc.status !== "open") {
      throw new ValidationError(`Exception ${id} is already ${exc.status}.`);
    }
    if (!note || !note.trim()) {
      throw new ValidationError("A resolution note is required for the audit trail.");
    }
    const d = this.dispatch(exc.dispatchId);
    exc.status = "resolved";
    exc.resolution = `${resolution}: ${note.trim()}`;
    exc.resolvedAt = nowIso();
    if (resolution === "resume" && d.status === "on_hold") d.status = "in_transit";
    if (resolution === "deliver") this.completeDispatch(d.id, actor);
    if (resolution === "cancel") {
      d.status = "cancelled";
      const truck = d.truckId ? this.trucks.find((t) => t.id === d.truckId) : undefined;
      if (truck) {
        truck.status = "available";
        truck.trailerId = null;
      }
    }
    this.recordAudit(actor, "resolve_exception", "exception", id, `${exc.kind} on ${d.reference} resolved (${resolution}).`);
    return exc;
  }

  moveToYard(truckId: string, slotId: string, actor = "yard-team"): YardSlot {
    const truck = this.truck(truckId);
    const slot = this.yardSlots.find((s) => s.id === slotId);
    if (!slot) throw new ValidationError(`Unknown yard slot: ${slotId}`);
    if (slot.truckId) throw new ValidationError(`Yard slot ${slot.slot} is already occupied.`);
    if (truck.status !== "available") {
      throw new ValidationError(`Truck ${truckId} is ${truck.status}; only available trucks can enter the yard.`);
    }
    slot.truckId = truckId;
    truck.status = "in_yard";
    this.recordAudit(actor, "yard_move", "truck", truckId, `Truck ${truck.unit} parked in slot ${slot.slot} at ${slot.terminalId}.`);
    return slot;
  }

  releaseFromYard(truckId: string, actor = "yard-team"): YardSlot {
    const truck = this.truck(truckId);
    const slot = this.yardSlots.find((s) => s.truckId === truckId);
    if (!slot) throw new ValidationError(`Truck ${truckId} is not parked in any yard slot.`);
    if (truck.status !== "in_yard") {
      throw new ValidationError(`Truck ${truckId} is ${truck.status}; only yarded trucks can be released.`);
    }
    slot.truckId = null;
    truck.status = "available";
    this.recordAudit(actor, "yard_release", "truck", truckId, `Truck ${truck.unit} released from slot ${slot.slot}.`);
    return slot;
  }

  metrics(): Metrics {
    const trucksByStatus: Record<string, number> = {};
    for (const t of this.trucks) trucksByStatus[t.status] = (trucksByStatus[t.status] ?? 0) + 1;
    const dispatchesByStatus: Record<string, number> = {};
    for (const d of this.dispatches) dispatchesByStatus[d.status] = (dispatchesByStatus[d.status] ?? 0) + 1;
    const yardOccupancy: Record<string, { occupied: number; total: number }> = {};
    for (const s of this.yardSlots) {
      const entry = yardOccupancy[s.terminalId] ?? { occupied: 0, total: 0 };
      entry.total += 1;
      if (s.truckId) entry.occupied += 1;
      yardOccupancy[s.terminalId] = entry;
    }
    return {
      trucksByStatus,
      dispatchesByStatus,
      openExceptions: this.exceptions.filter((e) => e.status === "open").length,
      yardOccupancy,
      deliveredCount: this.dispatches.filter((d) => d.status === "delivered").length,
    };
  }
}
