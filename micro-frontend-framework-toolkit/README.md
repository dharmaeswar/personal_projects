# Micro-Frontend Framework Toolkit

A shared micro-frontend framework toolkit: the platform that lets many
tenant applications share one frontend infrastructure safely — a remote
registry with versioned contracts, design tokens with contrast checks,
component contracts with accessibility rules, a build simulator with
bundle budgets and hot-reload estimates, frontend observability against
web-vitals budgets, and quality gates for testing and type safety.

Built as the role project for Snowflake — Senior Software Engineer,
Frontend Framework (Ashby 0feab5e1, Menlo Park CA) — whose work is a
shared micro frontend framework for a multi-tenant architecture, faster
frontend builds and hot reload, frontend observability, a testing and
type-safety strategy, and developer tooling, across Go/Node services in
Kubernetes and a TypeScript/React UI.

**Demo project. Synthetic data only.** The toolkit is written in Python
(Dharma's verified language) and models the framework's concepts at
single-machine scale. It is not a production React/TypeScript framework,
and no React/TypeScript production experience is claimed here. The
TypeScript snippets below are illustrative of the contracts the Python
code models, not running code.

## What it does

- **Remote registry** (`mfe/registry.py`) — register tenant remotes with
  name, semver version, exposed components, and shared dependencies.
  Duplicate registrations are rejected, and shared dependencies required
  at conflicting major versions (two tenants on React 17 and 18) are
  flagged so the framework never silently loads two copies.
- **Design tokens** (`mfe/tokens.py`) — one visual contract per tenant:
  `#rrggbb` colours, a 4-point spacing scale, and bounded font sizes,
  validated on load. Text contrast is checked with the WCAG
  relative-luminance formula: normal text needs a 4.5 ratio, large text
  3.0, so a tenant theme can never ship unreadable text.
- **Component contracts** (`mfe/components.py`) — every shared component
  declares its props schema, required props, and role. Instances are
  validated before render: missing or mistyped props, unknown props,
  icon-only buttons without an `aria-label`, images without alt text,
  and interactive elements removed from keyboard tab order are errors.
- **Build simulator** (`mfe/build.py`) — resolves a module graph into a
  dependencies-first load order, detects missing imports and import
  cycles, splits the bundle into an app chunk and a vendor chunk for
  shared dependencies, and enforces an initial bundle-size budget
  (default 250 KB). Hot reload is a documented model: 40 ms base plus
  8 ms per affected module plus 2 ms per affected KB, over the changed
  module and every module that transitively imports it.
- **Frontend observability** (`mfe/observability.py`) — records LCP, INP,
  and CLS per route against the framework's published budgets (LCP
  2500 ms, INP 200 ms, CLS 0.10), reports p50/p95/max per route, lists
  every over-budget sample, and counts repeated error events.
- **Quality gates** (`mfe/quality.py`) — a tenant ships only when all
  four gates pass: zero type errors, test coverage at or above the 80%
  floor, zero accessibility violations, and the bundle inside budget. A
  gate that was never run counts as failed — an unrun check can never
  silently pass a release.
- **End-to-end pipeline** (`mfe/pipeline.py`) — runs registry, tokens,
  components, build, hot reload, observability, and quality gates for
  one tenant manifest and emits a single JSON report.

## The contracts, in TypeScript terms

The Python code models contracts like these (illustrative only — the
running code is the Python in `mfe/`):

```ts
// A remote exposes versioned components and pins its shared deps.
interface RemoteApp {
  name: string;            // kebab-case, e.g. "billing"
  version: string;         // semver, e.g. "1.4.0"
  exposes: Record<string, string>;  // component -> semver
  shared: Record<string, string>;   // dep -> semver, e.g. react "18.2.0"
}

// A component contract: props schema + accessibility guarantees.
interface ComponentSpec {
  name: string;
  props: Record<string, "string" | "number" | "boolean" | "array" | "object">;
  required: string[];
  role?: "button" | "img" | "link" | "input";
  iconOnly?: boolean;      // icon-only buttons must carry an aria-label
}
```

## Run it

```bash
python3 -m pytest tests/ -q
python3 run_demo.py
```

## Honest limits

- The framework concepts are modelled in Python; the running code is
  not React, TypeScript, Vite, Webpack, or Rspack, and no production
  experience with those tools is claimed.
- Hot-reload times and bundle sizes are deterministic model formulas
  over a seeded module graph, not measurements from a real bundler.
- Web-vitals samples in the demo are seeded values, not real user data.
- No Go or Node services, Kubernetes deployment, or cloud provider is
  involved; the cloud-native and distributed-systems parts of the JD
  are covered by Dharma's verified record (see the application package),
  not by this project.
