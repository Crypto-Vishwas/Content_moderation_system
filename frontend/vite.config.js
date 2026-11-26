import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173 },
  // Tests always use the mock API, whatever VITE_USE_MOCK is set to in a local .env.
  test: { environment: "jsdom", globals: true, setupFiles: "./src/setupTests.js", env: { VITE_USE_MOCK: "true" } },
});
