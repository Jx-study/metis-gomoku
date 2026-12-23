import { readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// 字型授權要跟著字型一起散布
function fontLicense(): Plugin {
  return {
    name: 'font-license',
    apply: 'build',
    generateBundle() {
      const source = readFileSync(new URL('../src/assets/fonts/OFL.txt', import.meta.url), 'utf-8')
      this.emitFile({ type: 'asset', fileName: 'assets/OFL.txt', source })
    },
  }
}

export default defineConfig({
  base: '/metis-gomoku/',
  plugins: [react(), fontLicense()],
  // 字型與 pygame 版共用 src/assets/fonts，在 web/ 之外
  server: { fs: { allow: ['..'] } },
  // engine.mjs 是 ES module，Worker 也要以 module 打包
  worker: { format: 'es' },
})
