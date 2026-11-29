import { Alert } from "@/components/ui/alert"
import { cn, tw } from "@/lib/utils"

const kinds = {
  err: "text-destructive",
  warn: "text-warning",
  ok: "text-positive",
  info: "text-foreground",
} as const

const base = tw`
  rounded-lg border-current/25 bg-current/5 text-sm
`

type Props = {
  kind?: keyof typeof kinds
  /** One message, or one line per entry. Line breaks inside a message are kept. */
  text: string | string[]
  className?: string
}

/** A message from the server: its lines are kept, nothing else is. */
export const Notice = ({ kind = "err", text, className }: Props) => {
  const lines = (Array.isArray(text) ? text : [text]).flatMap((t) =>
    t.split("\n")
  )
  return (
    <Alert className={cn(base, kinds[kind], className)}>
      {lines.map((line, i) => (
        <div key={i}>{line}</div>
      ))}
    </Alert>
  )
}
