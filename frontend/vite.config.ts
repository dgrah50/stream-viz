import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173, // Default Vite port
    // Optional: Proxy API requests to the backend during development
    // proxy: {
    //   '/api': {
    //     target: 'http://localhost:8888', // Your backend server address
    //     changeOrigin: true,
    //     rewrite: (path) => path.replace(/^\/api/, ''),
    //   },
    //   '/ws': {
    //       target: 'ws://localhost:8888',
    //       ws: true,
    //    }
    // }
  },
  optimizeDeps: {
    esbuildOptions: {
      target: "esnext",
    },
  },
  build: {
    target: "esnext",
  },
});
