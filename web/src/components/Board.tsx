import { useRef, useState, type CSSProperties, type KeyboardEvent, type MouseEvent } from 'react'
import type { GameController } from '../game/controller'
import { BLACK, type Point } from '../game/state'

const COLOUR_CLASS = (player: number) => (player === BLACK ? 'black' : 'white')

const same = (p: Point | null, x: number, y: number) => p !== null && p[0] === x && p[1] === y

interface Props {
  ctl: GameController
  pending: Point | null                       // 觸控第一下選到的格子
  onPending: (cell: Point | null) => void
}

// 開局限制：框出可以下的範圍，範圍外淡化；淡化區往外多畫一點，蓋住木框
function Limit({ n, from, size }: { n: number; from: number; size: number }) {
  const edge = n * 0.0123
  return (
    <>
      <path
        className="shade"
        fillRule="evenodd"
        d={`M${-edge} ${-edge}H${n + edge}V${n + edge}H${-edge}ZM${from} ${from}v${size}h${size}v${-size}Z`}
      />
      <rect className="limit" x={from} y={from} width={size} height={size} />
    </>
  )
}

export function Board({ ctl, pending, onPending }: Props) {
  const n = ctl.state.boardMax
  const mid = ctl.state.midpoint
  const [hover, setHover] = useState<Point | null>(null)
  const [cursor, setCursor] = useState<Point>([mid, mid])   // 鍵盤焦點所在格
  const pointer = useRef('mouse')
  const gridRef = useRef<HTMLDivElement>(null)

  const order = new Map(ctl.state.moves.map(([x, y], i) => [y * n + x, i + 1]))
  const forbidden = new Set(ctl.forbidden.map(([x, y]) => y * n + x))
  const last = ctl.state.lastMove()
  const limit = ctl.limitRadius

  // 手指會遮住格子且沒有懸停，觸控要點兩下才落子；鍵盤觸發的 click 其 detail 為 0
  function select(e: MouseEvent, x: number, y: number) {
    if (!ctl.canPlace(x, y)) return
    const needsConfirm = e.detail !== 0 && pointer.current !== 'mouse'
    if (needsConfirm && !same(pending, x, y)) {
      onPending([x, y])
      return
    }
    onPending(null)
    void ctl.click(x, y)
  }

  function moveCursor(e: KeyboardEvent) {
    const step = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as
      Record<string, readonly [number, number]>)[e.key]
    if (!step) return
    e.preventDefault()
    const x = Math.min(n - 1, Math.max(0, cursor[0] + step[0]))
    const y = Math.min(n - 1, Math.max(0, cursor[1] + step[1]))
    ;(gridRef.current?.children[y * n + x] as HTMLElement | undefined)?.focus()
  }

  const ends = [...ctl.winLine].sort((a, b) => a[0] - b[0] || a[1] - b[1])
  const from = ends[0]
  const to = ends[ends.length - 1]

  const cells = []
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const stone = ctl.state.board[y][x]
      const isForbidden = forbidden.has(y * n + x)
      const isPending = same(pending, x, y)
      const open = ctl.canPlace(x, y)
      const ghost = open && (isPending || same(hover, x, y))
      const content = stone === BLACK ? '黑子' : stone !== 0 ? '白子' : isForbidden ? '禁手' : '空'
      cells.push(
        <button
          key={y * n + x}
          type="button"
          className={isPending ? 'cell pending' : 'cell'}
          aria-label={`第 ${y + 1} 行第 ${x + 1} 列，${content}`}
          aria-disabled={!open}
          tabIndex={same(cursor, x, y) ? 0 : -1}
          onPointerEnter={(e) => { if (e.pointerType === 'mouse') setHover([x, y]) }}
          onFocus={() => setCursor([x, y])}
          onClick={(e) => select(e, x, y)}
        >
          {stone !== 0 && (
            <span className={`stone ${COLOUR_CLASS(stone)}${last && same([last[0], last[1]], x, y) ? ' last' : ''}`}>
              {order.get(y * n + x)}
            </span>
          )}
          {ghost && <span className={`stone ghost ${COLOUR_CLASS(ctl.player!)}`} />}
          {isForbidden && <span className="forbidden" />}
        </button>,
      )
    }
  }

  return (
    <div
      className="frame"
      style={{ '--n': n } as CSSProperties}
      onClick={(e) => { if (e.target === e.currentTarget) void ctl.clickOffBoard() }}
    >
      <div className="surface">
        <svg className="lines" viewBox={`0 0 ${n} ${n}`} aria-hidden="true">
          {Array.from({ length: n }, (_, i) => (
            <path key={i} d={`M.5 ${i + 0.5}H${n - 0.5}M${i + 0.5} .5V${n - 0.5}`} />
          ))}
          {[[mid, mid], [3, 3], [n - 4, 3], [3, n - 4], [n - 4, n - 4]].map(([x, y]) => (
            <circle key={y * n + x} cx={x + 0.5} cy={y + 0.5} r=".13" />
          ))}
          {limit !== null && <Limit n={n} from={mid - limit} size={2 * limit + 1} />}
        </svg>
        <div
          className="cells"
          ref={gridRef}
          role="group"
          aria-label="棋盤，用方向鍵移動，按空白鍵落子"
          onPointerDown={(e) => { pointer.current = e.pointerType }}
          onPointerLeave={() => setHover(null)}
          onKeyDown={moveCursor}
        >
          {cells}
        </div>
        {from && to && (
          <svg className="win" viewBox={`0 0 ${n} ${n}`} aria-hidden="true">
            {['casing', 'core'].map((layer) => (
              <line
                key={layer}
                className={layer}
                pathLength="1"
                x1={from[0] + 0.5}
                y1={from[1] + 0.5}
                x2={to[0] + 0.5}
                y2={to[1] + 0.5}
              />
            ))}
          </svg>
        )}
      </div>
    </div>
  )
}
