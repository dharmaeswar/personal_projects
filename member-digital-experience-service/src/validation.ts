/**
 * Input validation. Each validator returns a list of human-readable
 * problems; an empty list means the payload is valid. Routes turn a
 * non-empty list into a 400 response with the problems listed.
 */

export function isIsoDateTime(value: unknown): value is string {
  return typeof value === "string" && !Number.isNaN(Date.parse(value));
}

export function validateMember(body: unknown): string[] {
  const problems: string[] = [];
  if (typeof body !== "object" || body === null) return ["body must be a JSON object"];
  const b = body as Record<string, unknown>;
  if (typeof b.memberNumber !== "string" || b.memberNumber.trim() === "") {
    problems.push("memberNumber is required");
  }
  if (typeof b.firstName !== "string" || b.firstName.trim() === "") {
    problems.push("firstName is required");
  }
  if (typeof b.lastName !== "string" || b.lastName.trim() === "") {
    problems.push("lastName is required");
  }
  if (typeof b.dateOfBirth !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(b.dateOfBirth)) {
    problems.push("dateOfBirth must be YYYY-MM-DD");
  }
  if (b.carePrograms !== undefined && !Array.isArray(b.carePrograms)) {
    problems.push("carePrograms must be an array of strings");
  }
  return problems;
}

export function validateAppointment(body: unknown): string[] {
  const problems: string[] = [];
  if (typeof body !== "object" || body === null) return ["body must be a JSON object"];
  const b = body as Record<string, unknown>;
  if (typeof b.memberId !== "string" || b.memberId.trim() === "") {
    problems.push("memberId is required");
  }
  if (!isIsoDateTime(b.startsAt)) problems.push("startsAt must be an ISO date-time");
  if (!isIsoDateTime(b.endsAt)) problems.push("endsAt must be an ISO date-time");
  if (isIsoDateTime(b.startsAt) && isIsoDateTime(b.endsAt) && b.startsAt >= b.endsAt) {
    problems.push("endsAt must be after startsAt");
  }
  if (typeof b.visitType !== "string" || b.visitType.trim() === "") {
    problems.push("visitType is required");
  }
  if (typeof b.location !== "string" || b.location.trim() === "") {
    problems.push("location is required");
  }
  return problems;
}

export function validateRefill(body: unknown): string[] {
  const problems: string[] = [];
  if (typeof body !== "object" || body === null) return ["body must be a JSON object"];
  const b = body as Record<string, unknown>;
  if (typeof b.quantity !== "number" || !Number.isInteger(b.quantity) || b.quantity <= 0) {
    problems.push("quantity must be a positive integer");
  }
  return problems;
}
