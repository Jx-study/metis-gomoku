import { useEffect, useRef } from 'react'
import { RULES_TEXT } from '../game/rules_text'

const URL_PATTERN = /(https?:\/\/\S+)/

function RuleLine({ text }: { text: string }) {
  return (
    <p>
      {text.split(URL_PATTERN).map((part, i) =>
        URL_PATTERN.test(part) ? <a key={i} href={part} target="_blank" rel="noreferrer">{part}</a> : part)}
    </p>
  )
}

export function RulesDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (open) ref.current?.showModal()
    else ref.current?.close()
  }, [open])

  // Esc 會先觸發 cancel，攔下來改由控制器關閉，兩邊狀態才一致
  return (
    <dialog ref={ref} className="rules" aria-labelledby="rules-title" onCancel={(e) => { e.preventDefault(); onClose() }}>
      <h2 id="rules-title">遊戲規則</h2>
      <div className="rules-text" tabIndex={0}>
        {RULES_TEXT.map((line, i) => (line === '' ? <hr key={i} /> : <RuleLine key={i} text={line} />))}
      </div>
      <button type="button" className="action" onClick={onClose}>關閉</button>
    </dialog>
  )
}
