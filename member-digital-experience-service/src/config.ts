/**
 * Runtime configuration. Every value comes from the environment with a
 * local default, the way a Cloud Run service reads its settings: the
 * production deployment would set GOOGLE_CLOUD_PROJECT and PUBSUB_TOPIC,
 * and run behind PORT. Nothing here needs a live GCP project to run.
 */
export interface ServiceConfig {
  port: number;
  gcpProject: string;
  pubsubTopic: string;
  cacheTtlSeconds: number;
}

export function loadConfig(env: NodeJS.ProcessEnv = process.env): ServiceConfig {
  const port = Number.parseInt(env.PORT ?? "8080", 10);
  return {
    port: Number.isFinite(port) ? port : 8080,
    gcpProject: env.GOOGLE_CLOUD_PROJECT ?? "member-digital-dev",
    pubsubTopic: env.PUBSUB_TOPIC ?? "member-events",
    cacheTtlSeconds: Number.parseInt(env.CACHE_TTL_SECONDS ?? "300", 10),
  };
}
