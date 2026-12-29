import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";
import { copyFileSync, mkdirSync, existsSync } from "node:fs";

function copyExtensionAssets() {
  return {
    name: "copy-extension-assets",
    closeBundle() {
      const distDir = resolve(__dirname, "dist");
      if (!existsSync(distDir)) mkdirSync(distDir, { recursive: true });
      copyFileSync(resolve(__dirname, "manifest.json"), resolve(distDir, "manifest.json"));
    },
  };
}

export default defineConfig({
  plugins: [react(), copyExtensionAssets()],
  base: "./",
  build: {
    outDir: "dist",
    emptyOutDir: true,
    target: "es2022",
    rollupOptions: {
      input: {
        sidepanel: resolve(__dirname, "sidepanel.html"),
        serviceWorker: resolve(__dirname, "src/background/serviceWorker.ts"),
        celyaAutofill: resolve(__dirname, "src/content/celyaAutofill.ts"),
        sumasAutofill: resolve(__dirname, "src/content/sumasAutofill.ts"),
        llevaloYaAutofill: resolve(__dirname, "src/content/llevaloYaAutofill.ts"),
        addiAutofill: resolve(__dirname, "src/content/addiAutofill.ts"),
      },
      output: {
        entryFileNames: "[name].js",
        chunkFileNames: "chunks/[name]-[hash].js",
        assetFileNames: "assets/[name]-[hash][extname]",
      },
    },
  },
});
