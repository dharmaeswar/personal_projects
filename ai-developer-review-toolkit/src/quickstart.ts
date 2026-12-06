// First-call quickstart guides for a developer-facing API.
// A DevEx team measures itself by time-to-first-successful-call: the guide
// below is generated from the endpoint's own contract, so the example in the
// docs can never drift from the code that ships. Pure functions, no network.
export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
export type AuthScheme = "api-key" | "bearer" | "none";

export interface EndpointSpec {
  name: string;
  method: HttpMethod;
  path: string;
  baseUrl: string;
  auth: AuthScheme;
  description?: string;
  exampleBody?: Record<string, unknown>;
  exampleResponse?: Record<string, unknown>;
}

export interface Quickstart {
  title: string;
  markdown: string;
  curl: string;
  fetchSnippet: string;
}

const METHODS: HttpMethod[] = ["GET", "POST", "PUT", "PATCH", "DELETE"];

function authHeader(auth: AuthScheme): string {
  if (auth === "api-key") return "  -H \"X-Api-Key: $PARALLEL_API_KEY\" \\";
  if (auth === "bearer") return "  -H \"Authorization: Bearer $PARALLEL_API_KEY\" \\";
  return "";
}

function authStep(auth: AuthScheme): string {
  if (auth === "none") return "No authentication is needed for this endpoint.";
  return "Create an API key in the dashboard and export it as `PARALLEL_API_KEY`.";
}

export function buildQuickstart(spec: EndpointSpec): Quickstart {
  if (!spec.name.trim()) throw new Error("Endpoint name is required");
  if (!METHODS.includes(spec.method)) throw new Error(`Unsupported method: ${spec.method}`);
  if (!spec.path.startsWith("/")) throw new Error(`Path must start with "/": ${spec.path}`);
  const base = spec.baseUrl.replace(/\/+$/, "");
  if (!/^https?:\/\//.test(base)) throw new Error(`baseUrl must start with http(s)://: ${spec.baseUrl}`);
  const url = `${base}${spec.path}`;
  const hasBody = spec.method !== "GET" && spec.exampleBody !== undefined;
  const bodyJson = hasBody ? JSON.stringify(spec.exampleBody, null, 2) : undefined;

  const curlLines = [`curl -X ${spec.method} "${url}" \\`];
  const header = authHeader(spec.auth);
  if (header) curlLines.push(header);
  if (hasBody) {
    curlLines.push(`  -H "Content-Type: application/json" \\`);
    curlLines.push(`  -d '${JSON.stringify(spec.exampleBody)}'`);
  }
  const curl = curlLines.join("\n");

  const fetchLines = [
    `const res = await fetch("${url}", {`,
    `  method: "${spec.method}",`,
    `  headers: {${spec.auth === "none" ? "" : spec.auth === "api-key" ? ` "X-Api-Key": process.env.PARALLEL_API_KEY,` : ` Authorization: \`Bearer ${"${process.env.PARALLEL_API_KEY}"}\`,`}${hasBody ? ` "Content-Type": "application/json",` : ""} },`,
  ];
  if (hasBody) fetchLines.push(`  body: JSON.stringify(${JSON.stringify(spec.exampleBody)}),`);
  fetchLines.push(`});`, `const data = await res.json();`, `console.log(data);`);
  const fetchSnippet = fetchLines.join("\n");

  const md = [
    `# Quickstart — ${spec.name}`,
    ``,
    spec.description ?? `Make your first ${spec.method} call to \`${spec.path}\`.`,
    ``,
    `## 1. Get an API key`,
    ``,
    authStep(spec.auth),
    ``,
    `## 2. Make your first call`,
    ``,
    "```bash",
    curl,
    "```",
    ``,
    `## 3. The same call in JavaScript`,
    ``,
    "```js",
    fetchSnippet,
    "```",
    ``,
    ...(spec.exampleResponse
      ? [`## 4. What you get back`, ``, "```json", JSON.stringify(spec.exampleResponse, null, 2), "```", ``]
      : [`## 4. What you get back`, ``, `A JSON response for \`${spec.method} ${spec.path}\`.`, ``]),
    `## 5. Next steps`,
    ``,
    `- Check the response status: a \`200\` means your key and request are valid.`,
    `- Reuse this snippet as the starting point for your integration.`,
  ].join("\n");

  return { title: `Quickstart — ${spec.name}`, markdown: md, curl, fetchSnippet };
}
