interface QualityIssue {
  row: number;
  field: string;
  issue: string;
  value?: string;
}

interface QualityReport {
  dataset_id: string;
  rows_checked: number;
  rows_passed: number;
  rows_quarantined: number;
  issues: QualityIssue[];
}

interface Props {
  report: QualityReport | null;
  onValidate: () => Promise<void>;
}

export default function ValidationResults({ report, onValidate }: Props) {
  return (
    <section>
      <h2>3. Validate &amp; quarantine</h2>
      <p>Validation patterns are generated per target field; failing rows go to quarantine, never to the warehouse.</p>
      <button type="button" onClick={() => void onValidate()}>
        Run data-quality checks
      </button>
      {report && (
        <>
          <p>
            {report.rows_passed}/{report.rows_checked} rows passed · {report.rows_quarantined} quarantined
          </p>
          {report.issues.length > 0 && (
            <ul>
              {report.issues.map((i, idx) => (
                <li key={idx}>
                  Row {i.row}, {i.field}: {i.issue} (value: {String(i.value ?? "")})
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
