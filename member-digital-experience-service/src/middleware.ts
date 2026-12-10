import type { NextFunction, Request, Response } from "express";

/** Attach a request id to every request for tracing across the service. */
export function requestId(req: Request, res: Response, next: NextFunction): void {
  const incoming = req.header("X-Request-Id");
  const id = incoming ?? `req-${Date.now().toString(36)}-${Math.floor(Math.random() * 1e6)}`;
  res.setHeader("X-Request-Id", id);
  next();
}

export class HttpError extends Error {
  public readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** Single error handler: validation problems are 400s, everything else 500. */
export function errorHandler(err: unknown, _req: Request, res: Response, _next: NextFunction): void {
  if (err instanceof HttpError) {
    res.status(err.status).json({ error: err.message });
    return;
  }
  if (err instanceof SyntaxError) {
    res.status(400).json({ error: "request body must be valid JSON" });
    return;
  }
  res.status(500).json({ error: "internal server error" });
}
