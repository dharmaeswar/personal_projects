import { useState } from "react";
import type { MappingSuggestion } from "../lib/mapping";
import { confidenceLabel, reviewSummary } from "../lib/mapping";

export interface DatasetSummary {
  dataset_id: string;
  name: string;
  rows: number;
  fields: { name: string; inferred_type: string; sample_values: string[]; nullable: boolean }[];
}

interface Props {
  dataset: DatasetSummary;
  suggestions: MappingSuggestion[];
  onSuggest: () => Promise<void>;
  onApply: (decisions: { source_field: string; target_field: string; accepted: boolean }[]) => Promise<void>;
}

export default function MappingWizard({ dataset, suggestions, onSuggest, onApply }: Props) {
  const [accepted, setAccepted] = useState<Record<string, boolean>>({});
  const summary = reviewSummary(suggestions);

  const toggle = (source: string) =>
    setAccepted((prev) => ({ ...prev, [source]: !(prev[source] ?? true) }));

  const apply = () => {
    const decisions = suggestions
      .filter((s) => s.target_field !== null)
      .map((s) => ({
        source_field: s.source_field,
        target_field: s.target_field as string,
        accepted: accepted[s.source_field] ?? true,
      }));
    void onApply(decisions);
  };

  return (
    <section>
      <h2>2. Map fields to the standard model</h2>
      <p>
        {dataset.rows} rows, {dataset.fields.length} source fields. Auto-applied: {summary.auto} ·
        Needs review: {summary.review} · Unmapped: {summary.unmapped}
      </p>
      <button type="button" onClick={() => void onSuggest()}>
        Suggest mappings
      </button>
      {suggestions.length > 0 && (
        <>
          <table>
            <thead>
              <tr>
                <th>Source field</th>
                <th>Suggested target</th>
                <th>Confidence</th>
                <th>Status</th>
                <th>Accept</th>
              </tr>
            </thead>
            <tbody>
              {suggestions.map((s) => (
                <tr key={s.source_field}>
                  <td>{s.source_field}</td>
                  <td>{s.target_field ?? "— unmapped"}</td>
                  <td>{s.confidence.toFixed(2)} ({confidenceLabel(s.confidence)})</td>
                  <td>{s.auto_applied ? "auto-applied" : s.needs_review ? "needs review" : "suggested"}</td>
                  <td>
                    {s.target_field !== null && (
                      <input
                        type="checkbox"
                        checked={accepted[s.source_field] ?? true}
                        onChange={() => toggle(s.source_field)}
                        aria-label={`Accept mapping for ${s.source_field}`}
                      />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <button type="button" onClick={apply}>
            Apply accepted mappings
          </button>
        </>
      )}
    </section>
  );
}
