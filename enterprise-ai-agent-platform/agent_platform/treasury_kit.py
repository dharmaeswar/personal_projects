"""Treasury Command Center kit for the enterprise AI agent platform.

Built for the **Charles Schwab — Software Engineer, AI Platform
(2026-133083, Treasury Cloud & AI Platforms)** role: the platform the
posting's team is building — cloud-native data, CI/CD, and AI agents on
GCP that power Treasury analyst workflows (the Treasury Command Center).

- ``TreasuryDataPipeline`` — ingest seeded Treasury position rows,
  validate them, convert amounts to USD, and load them into warehouse
  tables by function (liquidity, funding, capital), with a data-quality
  report. The dbt/dlt/DuckDB-shaped transform step the JD names, run
  in-memory and offline.
- ``TreasuryCommandCenter`` — multi-agent orchestration for Treasury:
  a liquidity agent, a risk agent, and a capital agent answer an
  analyst question from retrieved policy documents and deterministic
  tool outputs (cash positions, liquidity coverage, limit checks),
  with one citation per claim. Rule-based policies, so every run is
  reproducible offline; a live LLM plugs into the same step interfaces.
- ``GcpDeployment`` — the GCP deployment descriptor for the Command
  Center: Cloud Run service, BigQuery dataset, Cloud Storage bucket,
  Cloud Build CI/CD steps, and Terraform-shaped variables. Validated
  before anything deploys, so a bad descriptor fails fast in CI.

Everything is deterministic and offline: seeded synthetic Treasury data
only — no real Schwab data, no real positions, no live model is called.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .evaluation import EvalCase
from .observability import Dashboard, RunRecord, Tracer
from .retrieval import RetrievalIndex

# Seeded Treasury policy documents. Synthetic only.
TREASURY_DOCS = [
    ("TRS-001", "Liquidity coverage policy",
     "High-quality liquid assets must cover 30-day net cash outflows. "
     "The liquidity coverage ratio must stay at or above 100 percent and "
     "is reported daily to the Treasury risk committee."),
    ("TRS-002", "Funding plan",
     "Funding is raised across secured and unsecured channels and no "
     "single counterparty may supply more than 25 percent of total "
     "funding. Overnight funding is capped at 15 percent of the book."),
    ("TRS-003", "Capital buffer policy",
     "Common equity tier 1 capital must stay at or above 10.5 percent of "
     "risk-weighted assets, including the capital conservation buffer. "
     "Breaches are escalated to the chief financial officer the same day."),
    ("TRS-004", "Settlement and cash management",
     "Daily obligations settle same day. Cash positions are reconciled "
     "every morning before markets open and breaks are cleared within "
     "one business day."),
    ("TRS-005", "Fund transfer pricing",
     "Fund transfer pricing attributes profitability to each business by "
     "charging internal funding costs at the matched-maturity rate. "
     "Rates are published weekly by Treasury."),
]

# Seeded Treasury positions. Synthetic only; amounts in millions.
POSITIONS = [
    {"id": "CASH-USD-01", "function": "liquidity", "currency": "USD",
     "amount": 420.0, "label": "Operating cash, USD"},
    {"id": "HQLA-TSY-01", "function": "liquidity", "currency": "USD",
     "amount": 430.0, "label": "Treasury securities, HQLA"},
    {"id": "OUTFLOW-30D", "function": "liquidity", "currency": "USD",
     "amount": 620.0, "label": "Projected 30-day net cash outflows"},
    {"id": "FUND-SEC-01", "function": "funding", "currency": "USD",
     "amount": 300.0, "label": "Secured funding, repo"},
    {"id": "FUND-UNSEC-01", "function": "funding", "currency": "USD",
     "amount": 180.0, "label": "Unsecured funding, commercial paper"},
    {"id": "CAP-CET1", "function": "capital", "currency": "USD",
     "amount": 96.0, "label": "Common equity tier 1 capital"},
    {"id": "RWA-TOTAL", "function": "capital", "currency": "USD",
     "amount": 820.0, "label": "Risk-weighted assets"},
]

FX_TO_USD = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27, "JPY": 0.0067}

REQUIRED_FIELDS = ("id", "function", "currency", "amount")
FUNCTIONS = ("liquidity", "funding", "capital")


@dataclass
class QualityReport:
    """Data-quality report for one pipeline load."""

    rows_in: int
    rows_loaded: int
    rows_rejected: int
    rejections: list[str] = field(default_factory=list)

    @property
    def load_rate(self) -> float:
        if self.rows_in == 0:
            return 0.0
        return round(self.rows_loaded / self.rows_in, 4)


class TreasuryDataPipeline:
    """Ingest, validate, and load Treasury positions into warehouse tables.

    One warehouse table per Treasury function. Rows are validated before
    loading: every required field must be present, the function must be
    known, the currency must have a seeded FX rate, and the amount must
    be a non-negative number. Rejected rows are reported, never loaded.
    """

    def __init__(self) -> None:
        self.tables: dict[str, list[dict]] = {fn: [] for fn in FUNCTIONS}

    def load(self, rows: list[dict]) -> QualityReport:
        report = QualityReport(rows_in=len(rows), rows_loaded=0,
                               rows_rejected=0)
        for row in rows:
            problem = self._validate(row)
            if problem:
                report.rows_rejected += 1
                report.rejections.append(
                    f"{row.get('id', '?')}: {problem}")
                continue
            usd = round(row["amount"] * FX_TO_USD[row["currency"]], 2)
            self.tables[row["function"]].append({
                "id": row["id"], "label": row.get("label", ""),
                "currency": row["currency"], "amount": row["amount"],
                "usd_amount": usd,
            })
            report.rows_loaded += 1
        return report

    @staticmethod
    def _validate(row: dict) -> str:
        for name in REQUIRED_FIELDS:
            if name not in row or row[name] is None:
                return f"missing {name}"
        if row["function"] not in FUNCTIONS:
            return f"unknown function {row['function']!r}"
        if row["currency"] not in FX_TO_USD:
            return f"unknown currency {row['currency']!r}"
        if not isinstance(row["amount"], (int, float)) or row["amount"] < 0:
            return "amount must be a non-negative number"
        return ""

    def total_usd(self, function: str) -> float:
        return round(sum(r["usd_amount"] for r in self.tables[function]), 2)

    def liquidity_coverage_ratio(self) -> float:
        """HQLA / 30-day net outflows, as a ratio (1.37 = 137 percent)."""
        hqla = sum(r["usd_amount"] for r in self.tables["liquidity"]
                   if r["id"].startswith(("CASH", "HQLA")))
        outflows = sum(r["usd_amount"] for r in self.tables["liquidity"]
                       if r["id"].startswith("OUTFLOW"))
        if outflows == 0:
            return 0.0
        return round(hqla / outflows, 4)

    def cet1_ratio(self) -> float:
        """CET1 capital / risk-weighted assets, as a ratio."""
        capital = sum(r["usd_amount"] for r in self.tables["capital"]
                      if r["id"] == "CAP-CET1")
        rwa = sum(r["usd_amount"] for r in self.tables["capital"]
                  if r["id"] == "RWA-TOTAL")
        if rwa == 0:
            return 0.0
        return round(capital / rwa, 4)


@dataclass
class AgentAnswer:
    """One specialist agent's answer, with citations."""

    agent: str
    answer: str
    citations: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        cites = ", ".join(self.citations)
        return f"[{self.agent}] {self.answer} (cites {cites})"


class TreasuryCommandCenter:
    """Multi-agent orchestration for Treasury analyst questions.

    Routes a question to the liquidity, risk, and capital specialists by
    keyword, grounds each answer in the Treasury policy index, and
    composes a combined answer with one citation per claim. Every run is
    traced so a slow or failing agent can be debugged step by step.
    """

    def __init__(self, pipeline: TreasuryDataPipeline,
                 tracer: Tracer | None = None,
                 dashboard: Dashboard | None = None) -> None:
        self.pipeline = pipeline
        self.index = RetrievalIndex(list(TREASURY_DOCS))
        self.tracer = tracer or Tracer()
        self.dashboard = dashboard or Dashboard()

    def _cite(self, question: str) -> list[str]:
        hits = self.index.retrieve(question, top_k=2)
        return [hit["doc_id"] for hit in hits]

    def liquidity_agent(self, question: str) -> AgentAnswer:
        lcr = self.pipeline.liquidity_coverage_ratio()
        pct = round(lcr * 100, 1)
        status = "above" if lcr >= 1.0 else "BELOW"
        return AgentAnswer(
            agent="liquidity",
            answer=(f"Liquidity coverage ratio is {pct} percent, {status} "
                    f"the 100 percent policy minimum."),
            citations=self._cite(question + " liquidity coverage HQLA"),
        )

    def risk_agent(self, question: str) -> AgentAnswer:
        funding = self.pipeline.total_usd("funding")
        secured = sum(r["usd_amount"] for r in self.pipeline.tables["funding"]
                      if "Secured" in r["label"])
        share = round(secured / funding * 100, 1) if funding else 0.0
        return AgentAnswer(
            agent="risk",
            answer=(f"Total funding is ${funding:.1f}M; secured funding is "
                    f"{share} percent of the book. Counterparty-level "
                    f"shares are not in this feed, so the 25 percent "
                    f"single-counterparty limit cannot be checked here."),
            citations=self._cite(question + " funding counterparty limit"),
        )

    def capital_agent(self, question: str) -> AgentAnswer:
        cet1 = self.pipeline.cet1_ratio()
        pct = round(cet1 * 100, 2)
        status = "above" if cet1 >= 0.105 else "BELOW"
        return AgentAnswer(
            agent="capital",
            answer=(f"CET1 ratio is {pct} percent, {status} the 10.5 percent "
                    f"policy minimum including the conservation buffer."),
            citations=self._cite(question + " capital buffer CET1"),
        )

    def ask(self, question: str) -> list[AgentAnswer]:
        """Route to the specialists the question names; default is all three."""
        lowered = question.lower()
        run_id = f"treasury-{abs(hash(question)) % 100000}"
        span = self.tracer.start(run_id, "treasury-command-center")
        agents = []
        if "liquid" in lowered or "cash" in lowered:
            agents.append(self.liquidity_agent)
        if "risk" in lowered or "fund" in lowered or "limit" in lowered:
            agents.append(self.risk_agent)
        if "capital" in lowered or "cet1" in lowered:
            agents.append(self.capital_agent)
        if not agents:
            agents = [self.liquidity_agent, self.risk_agent,
                      self.capital_agent]
        answers = [fn(question) for fn in agents]
        self.tracer.finish(span)
        self.dashboard.record(RunRecord(run_id, "treasury-command-center",
                                        0.0, True))
        return answers


def treasury_eval_cases() -> list[EvalCase]:
    """Offline evaluation cases for the Treasury Command Center."""
    return [
        EvalCase("lcr", "What is our liquidity coverage ratio?",
                 ["137.1", "above"], "liquidity"),
        EvalCase("capital", "What is the CET1 ratio against the buffer?",
                 ["11.71", "above"], "capital"),
        EvalCase("funding", "How much funding do we have and is it within limits?",
                 ["480.0", "62.5"], "risk"),
    ]


class GcpDeployment:
    """GCP deployment descriptor for the Treasury Command Center.

    Cloud Run service, BigQuery dataset, Cloud Storage bucket, Cloud
    Build CI/CD steps, and Terraform-shaped variables. ``validate`` fails
    fast on a bad descriptor so a broken deploy never reaches CI.
    """

    def __init__(self, project: str, region: str = "us-central1",
                 service: str = "treasury-command-center") -> None:
        self.project = project
        self.region = region
        self.service = service
        self.image = f"{region}-docker.pkg.dev/{project}/treasury/{service}:latest"
        self.dataset = "treasury_warehouse"
        self.bucket = f"{project}-treasury-data"
        self.min_instances = 1
        self.max_instances = 10
        self.memory = "2Gi"

    def validate(self) -> list[str]:
        problems = []
        if not self.project:
            problems.append("project is required")
        if not self.region:
            problems.append("region is required")
        if not self.service:
            problems.append("service is required")
        if self.min_instances < 0 or self.max_instances < self.min_instances:
            problems.append("instance bounds are invalid")
        if not self.memory.endswith(("Gi", "Mi")):
            problems.append("memory must end in Gi or Mi")
        return problems

    def terraform_variables(self) -> dict:
        return {
            "project_id": self.project,
            "region": self.region,
            "service_name": self.service,
            "image": self.image,
            "bigquery_dataset": self.dataset,
            "gcs_bucket": self.bucket,
            "min_instances": self.min_instances,
            "max_instances": self.max_instances,
            "memory": self.memory,
        }

    def ci_pipeline(self) -> list[str]:
        return [
            "pytest tests -q",
            "docker build -t " + self.image + " .",
            "docker push " + self.image,
            "terraform plan -var-file=treasury.tfvars",
            "terraform apply -auto-approve -var-file=treasury.tfvars",
            "gcloud run deploy " + self.service + " --image " + self.image
            + " --region " + self.region,
        ]
