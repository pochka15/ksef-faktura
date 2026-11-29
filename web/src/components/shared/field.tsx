import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"

type Props = {
  label: string
  value: string
  onChange: (value: string) => void
  /** Set by the user (highlighted); otherwise `value` is the server's default. */
  set?: boolean
  reset?: () => void
  type?: string
  mono?: boolean
  placeholder?: string
  className?: string
}

/** A labelled input showing either the user's value or the server's default; "auto" brings the default back. */
export const Field = ({
  label,
  value,
  onChange,
  set,
  reset,
  type,
  mono,
  placeholder,
  className,
}: Props) => (
  <div className={cn("grid gap-1.5", className)}>
    <Label className="justify-between">
      {label}
      {set && reset && (
        <button
          type="button"
          className="text-xs text-primary hover:underline"
          onClick={reset}
        >
          auto
        </button>
      )}
    </Label>
    <Input
      type={type}
      value={value}
      placeholder={placeholder}
      className={cn(set && "border-primary", mono && "font-mono")}
      onChange={(e) => onChange(e.target.value)}
    />
  </div>
)
