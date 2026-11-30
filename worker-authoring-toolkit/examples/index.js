"""Example worker entry used by the bundler demo (JS, not executed here)."""

import { greet } from "./greet.js";

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health") {
      return new Response("ok", { status: 200 });
    }
    if (url.pathname.startsWith("/hello/")) {
      const name = url.pathname.split("/")[2];
      return new Response(greet(name), { status: 200 });
    }
    return new Response("not found", { status: 404 });
  },
};
