// Worker 端：載入 WASM 並代為呼叫 C 函數
// C 端的增量索引與置換表是全域變數，所有請求經 queue 串成一條，同一時間只跑一個 C 呼叫

import createEngine from '../wasm/engine.mjs'
import wasmUrl from '../wasm/engine.wasm?url'
import type { EngineRequest, WorkerMessage } from './engine'
import { AI_NODE_LIMIT, WasmEngine } from './wasm_engine'

let engine: WasmEngine

function post(msg: WorkerMessage): void {
  self.postMessage(msg)
}

const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e))

const ready = createEngine({ locateFile: () => wasmUrl }).then(
  (mod) => {
    engine = new WasmEngine(mod)
    engine.setNodeLimit(AI_NODE_LIMIT)
    post({ type: 'ready', boardMax: engine.boardMax })
  },
  (e) => {
    post({ type: 'loadError', message: `WASM 載入失敗：${errorMessage(e)}` })
    throw e
  },
)

let queue: Promise<void> = ready.catch(() => {})

self.onmessage = (e: MessageEvent<{ id: number; request: EngineRequest }>) => {
  const { id, request } = e.data
  queue = queue.then(() => ready).then(
    () => {
      try {
        post({ type: 'result', id, value: engine.handle(request) })
      } catch (err) {
        post({ type: 'error', id, message: errorMessage(err) })
      }
    },
    () => post({ type: 'error', id, message: 'WASM 未載入' }),
  )
}
