import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/chat": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
      "/ready": "http://127.0.0.1:8000",
      "/chat-config": "http://127.0.0.1:8000",
      "/chat/reset": "http://127.0.0.1:8000",
      "/traces": "http://127.0.0.1:8000",
      "/me": "http://127.0.0.1:8000",
      "/conversations": "http://127.0.0.1:8000"
    }
  }
});
