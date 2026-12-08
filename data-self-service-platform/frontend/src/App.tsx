import { useState } from "react";
import MappingWizard, { type DatasetSummary } from "./components/MappingWizard";
import MonitoringDashboard from "./components/MonitoringDashboard";
import UploadPanel from "./components/UploadPanel";
import ValidationResults from "./components/ValidationResults";
import type { MappingSuggestion } from "./lib/mapping";

interface QualityReport {
  dataset_id: string;
  rows_checked: number;
  rows_passed: number;
  rows_quarantined: number;
  issues: { row: number; field: string; issue: string; value?: string }[];
}

interface Incident {
  incident_id: string;
  severity: string;
  title: string;
  dataset_id: string | null;
  status: string;
}

const api = (path: string, init?: RequestInit) =>
  fetch(`/api${path}`, { headers: { "Content-Type": "application/json" }, ...init });

export default function App() {
  const [dataset, setDataset] = useState<DatasetSummary | null>(null);
  const [suggestions, setSuggestions] = useState<MappingSuggestion[]>([]);
  const [report, setReport] = useState<QualityReport | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [error, setError] = useState<string | null>(null);

  const upload = async (name: string, csvText: string) => {
    setError(null);
    const r = await api("/datasets", { method: "POST", body: JSON.stringify({ name, csv_text: csvText }) });
    if (!r.ok) return setError(`upload failed: ${r.status}`);
    setDataset(await r.json());
    setSuggestions([]);
    setReport(null);
  };

  const suggest = async () => {
    if (!dataset) return;
    const r = await api(`/datasets/${dataset.dataset_id}/suggest-mappings`, { method: "POST" });
    if (!r.ok) return setError(`suggest failed: ${r.status}`);
    setSuggestions(await r.json());
  };

  const apply = async (decisions: { source_field: string; target_field: string; accepted: boolean }[]) => {
    if (!dataset) return;
    const r = await api(`/datasets/${dataset.dataset_id}/apply-mappings`, {
      method: "POST",
      body: JSON.stringify({ dataset_id: dataset.dataset_id, decisions }),
    });
    if (!r.ok) return setError(`apply failed: ${r.status}`);
    setSuggestions(await r.json());
  };

  const validate = async () => {
    if (!dataset) return;
    const rules = [
      { target_field: "email_address", pattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", required: true },
      { target_field: "zip", pattern: "^\\d{5}(-\\d{4})?$" },
    ];
    const r = await api(`/datasets/${dataset.dataset_id}/validate`, {
      method: "POST",
      body: JSON.stringify({ dataset_id: dataset.dataset_id, rules }),
    });
    if (!r.ok) return setError(`validate failed: ${r.status}`);
    setReport(await r.json());
    await refreshIncidents();
  };

  const refreshIncidents = async () => {
    const r = await api("/monitoring/incidents");
    if (r.ok) setIncidents(await r.json());
  };

  const acknowledge = async (id: string) => {
    await api(`/monitoring/incidents/${id}/acknowledge`, { method: "POST" });
    await refreshIncidents();
  };

  const resolve = async (id: string) => {
    await api(`/monitoring/incidents/${id}/resolve`, { method: "POST" });
    await refreshIncidents();
  };

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 900, margin: "0 auto", padding: 16 }}>
      <h1>Data Self-Service Platform</h1>
      <p>Upload client files, map them to the standard model, validate, and monitor — without waiting on a data engineer.</p>
      {error && <p role="alert" style={{ color: "red" }}>{error}</p>}
      <UploadPanel onUpload={upload} />
      {dataset && (
        <MappingWizard dataset={dataset} suggestions={suggestions} onSuggest={suggest} onApply={apply} />
      )}
      {dataset && <ValidationResults report={report} onValidate={validate} />}
      <MonitoringDashboard
        incidents={incidents}
        onRefresh={refreshIncidents}
        onAcknowledge={acknowledge}
        onResolve={resolve}
      />
    </main>
  );
}
