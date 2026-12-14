import { defineConfig } from "vite";
import { compression } from "vite-plugin-compression2";

export default defineConfig({
  build: {
    outDir: "../custom_components/openwrt/static/dashboard",
    emptyOutDir: true,
    target: "es2021",
    lib: { entry: "dashboard/src/index.ts", formats: ["es"], fileName: () => "openwrt.js" },
    rollupOptions: { output: { chunkFileNames: "chunks/[name]-[hash].js" } }
  },
  plugins: [
    compression({ algorithm: "gzip", exclude: [/\.(br|gz)$/] }),
    compression({ algorithm: "brotliCompress", exclude: [/\.(br|gz)$/] })
  ]
});
