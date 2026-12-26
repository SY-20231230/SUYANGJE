import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const TOKEN_FILE = fileURLToPath(new URL("../runtime/session.token", import.meta.url));

// The backend issues a new session token on every start. The proxy adds it here,
// so the token never reaches browser code.
function sessionToken(): string {
  try {
    return readFileSync(TOKEN_FILE, "utf-8");
  } catch {
    return "";
  }
}

const proxy = {
  "/api": {
    target: "http://127.0.0.1:8010",
    configure: (server: { on: (event: "proxyReq", fn: (req: { setHeader(k: string, v: string): void }) => void) => void }) => {
      server.on("proxyReq", (req) => req.setHeader("X-Suyangje-Session", sessionToken()));
    },
  },
};

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy, cors: false },
  preview: { host: "127.0.0.1", port: 5173, strictPort: true, proxy, cors: false },
});
