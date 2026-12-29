import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { tanstackRouter } from "@tanstack/router-plugin/vite";

// @ts-expect-error process is a nodejs global
const host = process.env.TAURI_DEV_HOST;

// The Dev edition has its own browser and home screen icons, so a phone can tell the two apart.
const devEditionIcons = () => ({
  name: "dev-edition-icons",
  transformIndexHtml: (html: string) =>
    // @ts-expect-error process is a nodejs global
    process.env.STOCKSMITH_EDITION === "dev" ? html.replaceAll('href="/icons/', 'href="/icons-dev/') : html,
});

// https://vite.dev/config/
export default defineConfig(async () => ({
  // "StockSmith Dev" (see backend/app/edition.py). Read at build time by the shell, the backend
  // and here, from the same variable.
  // @ts-expect-error process is a nodejs global
  define: { __DEV_EDITION__: JSON.stringify(process.env.STOCKSMITH_EDITION === "dev") },
  plugins: [devEditionIcons(), tanstackRouter({ target: "react", autoCodeSplitting: true }), react(), tailwindcss()],

  // Vite options tailored for Tauri development and only applied in `tauri dev` or `tauri build`
  //
  // 1. prevent Vite from obscuring rust errors
  clearScreen: false,
  // 2. tauri expects a fixed port, fail if that port is not available
  server: {
    port: 1420,
    strictPort: true,
    host: host || false,
    hmr: host
      ? {
          protocol: "ws",
          host,
          port: 1421,
        }
      : undefined,
    // The in-app help is read from the repository's docs/help folder (see src/lib/help.ts), which
    // sits outside this project root; the dev server refuses to serve it without this.
    fs: { allow: [".", "../docs/help"] },
    watch: {
      // 3. tell Vite to ignore watching `src-tauri`
      ignored: ["**/src-tauri/**"],
    },
  },

  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["src/test/setup.ts"],
    // Route-level tests mount the whole lazy route tree before they can interact, which
    // alone eats a second or two — the 5s default trips on any test that then clicks
    // through several steps.
    testTimeout: 20_000,
  },
}));
