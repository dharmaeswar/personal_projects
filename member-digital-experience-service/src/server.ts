import { loadConfig } from "./config.ts";
import { createApp } from "./app.ts";

const config = loadConfig();
const { app, services } = createApp(config);

// Seed one demo member so a fresh deploy answers reads immediately.
// Synthetic data only; no real member or PHI.
const seed = await services.memberService.createMember({
  memberNumber: "MBR-000001",
  firstName: "Ada",
  lastName: "Osei",
  dateOfBirth: "1990-04-12",
  carePrograms: ["diabetes-care", "annual-wellness"],
});
services.prescriptions.create({
  memberId: seed.id,
  drugName: "Metformin",
  strength: "500mg",
  daysSupply: 30,
  refillsRemaining: 2,
});

const server = app.listen(config.port, () => {
  console.log(`member-digital-experience-service listening on ${config.port}`);
  console.log(`gcp project ${config.gcpProject}, topic ${config.pubsubTopic}`);
});

function shutdown(signal: string): void {
  console.log(`received ${signal}, shutting down`);
  server.close(() => process.exit(0));
}

process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));
