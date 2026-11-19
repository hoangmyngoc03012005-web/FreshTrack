import { readFileSync } from "node:fs";
import { join } from "node:path";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// HTTPS (NFR03, TC37): scripts\start-dev.ps1 sets FRESHTRACK_TLS_DIR to the local certificate folder
// (%LOCALAPPDATA%\FreshTrack\certs). Without it (start-dev.ps1 -Http, or `npm run dev` by hand) the
// dev server runs on plain HTTP, which does not meet TC37.
const tlsDir = process.env.FRESHTRACK_TLS_DIR;
const tls = tlsDir
  ? {
      key: readFileSync(join(tlsDir, "server-key.pem")),
      cert: readFileSync(join(tlsDir, "server.pem")),
      ca: readFileSync(join(tlsDir, "ca.pem"), "utf8"),
    }
  : null;
const backend = process.env.FRESHTRACK_BACKEND_URL ?? (tls ? "https://127.0.0.1:8000" : "http://127.0.0.1:8000");

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // Explicit IPv4: by default Node resolves "localhost" to ::1 only, so http://127.0.0.1:5173 was
    // refused. Browsers opening http://localhost:5173 fall back to 127.0.0.1 automatically.
    host: "127.0.0.1",
    port: Number(process.env.FRESHTRACK_FRONTEND_PORT ?? 5173),
    strictPort: true,
    https: tls ? { key: tls.key, cert: tls.cert } : undefined,
    proxy: {
      // The backend certificate is verified against the local CA (secure: true), never skipped.
      "/api": tls ? { target: backend, secure: true, ca: tls.ca } : backend,
    },
  },
});
