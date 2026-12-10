/**
 * Demo: exercises the service layer end to end without HTTP — create a
 * member, book an appointment, request a refill, and show the events and
 * cache stats. Run with `npm run demo`. All data is synthetic.
 */
import { loadConfig } from "./src/config.ts";
import { createServices } from "./src/services.ts";

const services = createServices(loadConfig());
const seen: string[] = [];
services.bus.subscribe("member-events", (event) => {
  seen.push(`${event.type} (${event.id})`);
});

const member = await services.memberService.createMember({
  memberNumber: "MBR-000101",
  firstName: "Jordan",
  lastName: "Reyes",
  dateOfBirth: "1988-09-03",
  carePrograms: ["annual-wellness"],
});
console.log("member:", member.id, member.memberNumber);

const appointment = await services.appointmentService.bookAppointment({
  memberId: member.id,
  startsAt: "2026-12-15T14:00:00.000Z",
  endsAt: "2026-12-15T14:30:00.000Z",
  visitType: "annual-wellness",
  location: "Scottsdale clinic",
});
console.log("appointment:", appointment.id, appointment.status);

const prescription = services.prescriptions.create({
  memberId: member.id,
  drugName: "Lisinopril",
  strength: "10mg",
  daysSupply: 30,
  refillsRemaining: 1,
});
const refilled = await services.prescriptionService.requestRefill(prescription.id, 30);
console.log("refill:", refilled.refills[0]?.status, "remaining:", refilled.refillsRemaining);

console.log("events delivered:", seen.join(", "));
console.log("cache stats:", JSON.stringify(services.cache.stats()));
console.log("search 'reyes':", services.memberService.searchMembers("reyes").length, "hit(s)");
