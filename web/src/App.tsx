import { useEffect, useState, useSyncExternalStore } from 'react'
import { Board } from './components/Board'
import { RoleSelect } from './components/RoleSelect'
import { RulesDialog } from './components/RulesDialog'
import { Status } from './components/Status'
import { GameController, Phase } from './game/controller'
import { Engine } from './game/engine'
import type { Point } from './game/state'

const REPO_URL = 'https://github.com/Jx-study/metis-gomoku'

function Game({ ctl }: { ctl: GameController }) {
  useSyncExternalStore(ctl.subscribe, ctl.getVersion)
  const [picked, setPicked] = useState<{ cell: Point; round: number } | null>(null)

  // 換手、悔棋或重玩後，先前選到的格子作廢
  const pending = picked && ctl.phase === Phase.PLAYER && picked.round === ctl.roundCounter ? picked.cell : null

  return (
    <div className="game">
      <header className="top">
        <span className="logo" aria-hidden="true" />
        <h1>Gomoku AI</h1>
        <nav>
          <button type="button" onClick={() => void ctl.toggleRules()}>規則</button>
          <a href={REPO_URL} target="_blank" rel="noreferrer" aria-label="GitHub">
            <svg viewBox="0 0 16 16" width="20" height="20" aria-hidden="true">
              <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
            </svg>
            <span>GitHub</span>
          </a>
        </nav>
      </header>
      <main>
        <Status ctl={ctl} hint={pending && '再點一次同一格落子'} />
        <div className="board">
          <Board
            ctl={ctl}
            pending={pending}
            onPending={(cell) => setPicked(cell && { cell, round: ctl.roundCounter })}
          />
          {ctl.phase === Phase.ROLE_SELECT && <RoleSelect ctl={ctl} />}
        </div>
        <div className="actions">
          <button type="button" className="action" disabled={!ctl.canRestart} onClick={() => void ctl.restart()}>重玩</button>
          <button type="button" className="action" disabled={!ctl.canUndo} onClick={() => void ctl.undo()}>悔棋</button>
        </div>
      </main>
      <RulesDialog open={ctl.showRules} onClose={() => void ctl.toggleRules()} />
    </div>
  )
}

export default function App() {
  const [ctl, setCtl] = useState<GameController | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let engine: Engine | null = null
    let cancelled = false
    Engine.create().then(
      (e) => {
        if (cancelled) return e.terminate()
        engine = e
        setCtl(new GameController(e, e.boardMax))
      },
      (err: Error) => {
        console.error('Engine.create:', err)
        if (!cancelled) setError('引擎載入失敗，請重新整理頁面')
      },
    )
    return () => {
      cancelled = true
      engine?.terminate()
    }
  }, [])

  if (ctl) return <Game ctl={ctl} />
  return <p className="loading" role="status">{error ?? '載入中...'}</p>
}
