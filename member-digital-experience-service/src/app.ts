import express, { type Express } from "express";
import { loadConfig, type ServiceConfig } from "./config.ts";
import { errorHandler, requestId } from "./middleware.ts";
import { createRouter } from "./routes.ts";
import { createServices, type ServiceContext } from "./services.ts";

export interface AppContext {
  app: Express;
  services: ServiceContext;
}

export function createApp(config: ServiceConfig = loadConfig()): AppContext {
  const services = createServices(config);
  const app = express();
  app.use(express.json({ limit: "256kb" }));
  app.use(requestId);
  app.use(createRouter(services));
  app.use(errorHandler);
  return { app, services };
}
