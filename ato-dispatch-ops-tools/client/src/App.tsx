import React, { useCallback, useEffect, useState } from "react";

interface Truck {
  id: string;
  unit: string;
  terminalId: string;
  status: string;
  trailerId: string | null;
  milesSinceInspection: number;
}

interface Dispatch {
  id: string;
  reference: string;
  originTerminalId: string;
  destinationTerminalId: string;
  truckId: string | null;
  trailerId: string | null;
  cargo: string;
  scheduledDeparture: string;
  status: string;
  assignmentNote: string | null;
}

interface OpsException {
  id: string;
  dispatchId: string;
  kind: string;
  detail: string;
  status: string;
  resolution: string | null;
}

interface Metrics {
  trucksByStatus: Record<string, number>;
  dispatchesByStatus: Record<string, number>;
  openExceptions: number;
  deliveredCount: number;
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  const body = await res.json();
  if (!res.ok) throw new Error((body as { error?: string }).error ?? `HTTP ${res.status}`);
  return body as T;
}

export function App(): React.ReactElement {
  const [trucks, setTrucks] = useState<Truck[]>([]);
  const [dispatches, setDispatches] = useState<Dispatch[]>([]);
  const [exceptions, setExceptions] = useState<OpsException[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [statusFilter, setStatusFilter] = useState("all");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    originTerminalId: "DAL",
    destinationTerminalId: "HOU",
    cargo: "",
    scheduledDeparture: "2026-12-06T14:00:00Z",
  });

  const refresh = useCallback(async () => {
    const [t, d, e, m] = await Promise.all([
      api<Truck[]>("/api/trucks"),
      api<Dispatch[]>("/api/dispatches"),
      api<OpsException[]>("/api/exceptions"),
      api<Metrics>("/api/metrics"),
    ]);
    setTrucks(t);
    setDispatches(d);
    setExceptions(e);
    setMetrics(m);
  }, []);

  useEffect(() => {
    refresh().catch((err: Error) => setError(err.message));
  }, [refresh]);

  const act = async (fn: () => Promise<unknown>, okMsg: string) => {
    setError("");
    setMessage("");
    try {
      await fn();
      await refresh();
      setMessage(okMsg);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const createDispatch = (ev: React.FormEvent) => {
    ev.preventDefault();
    void act(
      () => api("/api/dispatches", { method: "POST", body: JSON.stringify(form) }),
      "Dispatch created and truck auto-assigned.",
    );
  };

  const visibleTrucks =
    statusFilter === "all" ? trucks : trucks.filter((t) => t.status === statusFilter);

  return (
    <div style={{ fontFamily: "system-ui, sans-serif", margin: "0 auto", maxWidth: 960, padding: 16 }}>
      <h1>ATO Dispatch &amp; Operations Tools</h1>
      <p>Dispatch board for the commercial driverless trucking fleet. Demo data only.</p>
      {message && <p role="status" style={{ color: "green" }}>{message}</p>}
      {error && <p role="alert" style={{ color: "red" }}>{error}</p>}

      {metrics && (
        <section>
          <h2>Fleet snapshot</h2>
          <p>
            Available trucks: {metrics.trucksByStatus.available ?? 0} · In transit:{" "}
            {metrics.dispatchesByStatus.in_transit ?? 0} · Open exceptions:{" "}
            {metrics.openExceptions} · Delivered: {metrics.deliveredCount}
          </p>
        </section>
      )}

      <section>
        <h2>Create dispatch</h2>
        <form onSubmit={createDispatch}>
          <label>
            Origin{" "}
            <select
              value={form.originTerminalId}
              onChange={(e) => setForm({ ...form, originTerminalId: e.target.value })}
            >
              <option value="DAL">Dallas (DAL)</option>
              <option value="HOU">Houston (HOU)</option>
              <option value="ELP">El Paso (ELP)</option>
            </select>
          </label>{" "}
          <label>
            Destination{" "}
            <select
              value={form.destinationTerminalId}
              onChange={(e) => setForm({ ...form, destinationTerminalId: e.target.value })}
            >
              <option value="DAL">Dallas (DAL)</option>
              <option value="HOU">Houston (HOU)</option>
              <option value="ELP">El Paso (ELP)</option>
            </select>
          </label>{" "}
          <label>
            Cargo{" "}
            <input
              value={form.cargo}
              onChange={(e) => setForm({ ...form, cargo: e.target.value })}
              placeholder="General freight, 2 pallets"
              size={32}
            />
          </label>{" "}
          <button type="submit">Create dispatch</button>
        </form>
      </section>

      <section>
        <h2>Dispatches</h2>
        <table>
          <thead>
            <tr>
              <th>Reference</th>
              <th>Route</th>
              <th>Truck</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {dispatches.map((d) => (
              <tr key={d.id}>
                <td>{d.reference}</td>
                <td>
                  {d.originTerminalId} → {d.destinationTerminalId}
                </td>
                <td>{d.truckId ?? "unassigned"}</td>
                <td>{d.status}</td>
                <td>
                  {d.status === "scheduled" && (
                    <button
                      onClick={() =>
                        void act(
                          () => api(`/api/dispatches/${d.id}/launch`, { method: "POST" }),
                          `${d.reference} launched.`,
                        )
                      }
                    >
                      Launch
                    </button>
                  )}{" "}
                  {(d.status === "in_transit" || d.status === "on_hold") && (
                    <button
                      onClick={() =>
                        void act(
                          () => api(`/api/dispatches/${d.id}/complete`, { method: "POST" }),
                          `${d.reference} delivered.`,
                        )
                      }
                    >
                      Complete
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {dispatches.map(
          (d) =>
            d.assignmentNote && (
              <p key={d.id}>
                {d.reference}: {d.assignmentNote}
              </p>
            ),
        )}
      </section>

      <section>
        <h2>Trucks</h2>
        <label>
          Status{" "}
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="all">All</option>
            <option value="available">Available</option>
            <option value="dispatched">Dispatched</option>
            <option value="in_yard">In yard</option>
            <option value="maintenance">Maintenance</option>
          </select>
        </label>
        <table>
          <thead>
            <tr>
              <th>Unit</th>
              <th>Terminal</th>
              <th>Status</th>
              <th>Trailer</th>
              <th>Miles since inspection</th>
            </tr>
          </thead>
          <tbody>
            {visibleTrucks.map((t) => (
              <tr key={t.id}>
                <td>{t.unit}</td>
                <td>{t.terminalId}</td>
                <td>{t.status}</td>
                <td>{t.trailerId ?? "—"}</td>
                <td>{t.milesSinceInspection.toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        <h2>Exceptions</h2>
        <ul>
          {exceptions.map((x) => (
            <li key={x.id}>
              {x.kind} on {x.dispatchId}: {x.detail} — {x.status}
              {x.status === "open" && (
                <>
                  {" "}
                  <button
                    onClick={() =>
                      void act(
                        () =>
                          api(`/api/exceptions/${x.id}/resolve`, {
                            method: "POST",
                            body: JSON.stringify({
                              resolution: "resume",
                              note: "Cleared with dispatch; resuming route.",
                            }),
                          }),
                        `Exception ${x.id} resolved (resume).`,
                      )
                    }
                  >
                    Resolve: resume
                  </button>
                </>
              )}
              {x.resolution && <> — {x.resolution}</>}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
