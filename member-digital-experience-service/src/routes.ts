import { Router, type Request, type Response } from "express";
import { HttpError } from "./middleware.ts";
import type { ServiceContext } from "./services.ts";
import { validateAppointment, validateMember, validateRefill } from "./validation.ts";

/**
 * REST API (Express). Routes are thin: validate the payload, call the
 * service, return JSON. All errors flow to the shared error handler.
 */
export function createRouter(ctx: ServiceContext): Router {
  const router = Router();

  router.get("/health", (_req: Request, res: Response) => {
    res.json({ status: "ok", service: "member-digital-experience-service" });
  });

  router.get("/ops/cache", (_req: Request, res: Response) => {
    res.json(ctx.cache.stats());
  });

  router.get("/ops/dead-letter", (_req: Request, res: Response) => {
    res.json(ctx.bus.deadLetters());
  });

  router.post("/api/members", async (req: Request, res: Response) => {
    const problems = validateMember(req.body);
    if (problems.length > 0) throw new HttpError(400, problems.join("; "));
    const body = req.body as {
      memberNumber: string;
      firstName: string;
      lastName: string;
      dateOfBirth: string;
      carePrograms?: string[];
    };
    try {
      const member = await ctx.memberService.createMember({
        memberNumber: body.memberNumber,
        firstName: body.firstName,
        lastName: body.lastName,
        dateOfBirth: body.dateOfBirth,
        carePrograms: body.carePrograms ?? [],
      });
      res.status(201).json(member);
    } catch (error) {
      if (error instanceof Error && error.message.includes("already exists")) {
        throw new HttpError(409, error.message);
      }
      throw error;
    }
  });

  router.get("/api/members/:id", (req: Request, res: Response) => {
    res.json(ctx.memberService.getMember(req.params.id));
  });

  router.get("/api/search/members", (req: Request, res: Response) => {
    const q = typeof req.query.q === "string" ? req.query.q : "";
    if (q.trim() === "") throw new HttpError(400, "query parameter q is required");
    res.json(ctx.memberService.searchMembers(q));
  });

  router.post("/api/appointments", async (req: Request, res: Response) => {
    const problems = validateAppointment(req.body);
    if (problems.length > 0) throw new HttpError(400, problems.join("; "));
    const body = req.body as {
      memberId: string;
      startsAt: string;
      endsAt: string;
      visitType: string;
      location: string;
    };
    const appointment = await ctx.appointmentService.bookAppointment(body);
    res.status(201).json(appointment);
  });

  router.get("/api/members/:id/appointments", (req: Request, res: Response) => {
    res.json(ctx.appointmentService.listForMember(req.params.id));
  });

  router.post("/api/appointments/:id/cancel", async (req: Request, res: Response) => {
    res.json(await ctx.appointmentService.cancelAppointment(req.params.id));
  });

  router.get("/api/prescriptions", (req: Request, res: Response) => {
    const memberId = typeof req.query.memberId === "string" ? req.query.memberId : "";
    if (memberId.trim() === "") throw new HttpError(400, "query parameter memberId is required");
    res.json(ctx.prescriptions.findByMember(memberId));
  });

  router.post("/api/prescriptions/:id/refill", async (req: Request, res: Response) => {
    const problems = validateRefill(req.body);
    if (problems.length > 0) throw new HttpError(400, problems.join("; "));
    const body = req.body as { quantity: number };
    res.json(await ctx.prescriptionService.requestRefill(req.params.id, body.quantity));
  });

  return router;
}
