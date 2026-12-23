import { useEffect, useState, useSyncExternalStore } from 'react'
import { Board } from './components/Board'
import { RoleSelect } from './components/RoleSelect'
import { RulesDialog } from './components/RulesDialog'
import { Status } from './components/Status'
import { GameController, Phase } from './game/controller'
import { Engine } from './game/engine'
import type { Point } from './game/state'

function Game({ ctl }: { ctl: GameController }) {
  useSyncExternalStore(ctl.subscribe, ctl.getVersion)
  const [picked, setPicked] = useState<{ cell: Point; round: number } | null>(null)

  // 換手、悔棋或重玩後，先前選到的格子作廢
  const pending = picked && ctl.phase === Phase.PLAYER && picked.round === ctl.roundCounter ? picked.cell : null

  return (
    <main className="game">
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
        <button type="button" className="action" onClick={() => void ctl.toggleRules()}>規則</button>
      </div>
      <RulesDialog open={ctl.showRules} onClose={() => void ctl.toggleRules()} />
    </main>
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
