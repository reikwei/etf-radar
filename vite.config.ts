import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// base: './' 确保构建产物部署到 GitHub Pages 的 /<repo>/ 子路径时，
// 静态资源与本地 Mock JSON 的相对路径都能正确解析。
export default defineConfig({
  plugins: [react()],
  base: './',
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 1600,
  },
  server: {
    port: 5173,
    host: '127.0.0.1',
  },
  preview: {
    port: 4173,
    host: '127.0.0.1',
  },
});
