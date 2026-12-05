export type TruckStatus =
  | "available"
  | "dispatched"
  | "in_yard"
  | "maintenance"
  | "out_of_service";

export interface Truck {
  id: string;
  unit: string;
  terminalId: string;
  status: TruckStatus;
  trailerId: string | null;
  milesSinceInspection: number;
  odometerMiles: number;
}

export type DispatchStatus =
  | "scheduled"
  | "launched"
  | "in_transit"
  | "delivered"
  | "on_hold"
  | "cancelled";

export interface Dispatch {
  id: string;
  reference: string;
  originTerminalId: string;
  destinationTerminalId: string;
  truckId: string | null;
  trailerId: string | null;
  cargo: string;
  scheduledDeparture: string;
  status: DispatchStatus;
  assignmentNote: string | null;
  createdAt: string;
}

export type ExceptionKind = "delay" | "recovery" | "service_hold";

export interface OpsException {
  id: string;
  dispatchId: string;
  kind: ExceptionKind;
  detail: string;
  status: "open" | "resolved";
  resolution: string | null;
  createdAt: string;
  resolvedAt: string | null;
}

export interface YardSlot {
  id: string;
  terminalId: string;
  slot: string;
  truckId: string | null;
}

export interface Asset {
  id: string;
  kind: "trailer" | "dolly";
  unit: string;
  status: "available" | "in_use" | "maintenance";
  terminalId: string;
}

export interface Terminal {
  id: string;
  name: string;
  city: string;
}

export interface AuditEvent {
  id: string;
  at: string;
  actor: string;
  action: string;
  entity: string;
  entityId: string;
  detail: string;
}

export interface Metrics {
  trucksByStatus: Record<string, number>;
  dispatchesByStatus: Record<string, number>;
  openExceptions: number;
  yardOccupancy: Record<string, { occupied: number; total: number }>;
  deliveredCount: number;
}
