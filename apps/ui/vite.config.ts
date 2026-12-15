import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The built interface is served by the ARES Python server from ares/ui/static.
export default defineConfig({
  plugins: [react()],
  base: "/",
  build: { outDir: "../../ares/ui/static", emptyOutDir: true, assetsDir: "assets", sourcemap: false },
});
