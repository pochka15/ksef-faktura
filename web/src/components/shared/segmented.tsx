import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

type Props<T extends string> = {
  value: T | null
  onChange: (value: T) => void
  options: [value: T, label: string][]
  label: string
}

/** One of a few choices as a row of buttons; picking the chosen one again does nothing. */
export const Segmented = <T extends string>({
  value,
  onChange,
  options,
  label,
}: Props<T>) => (
  <ToggleGroup
    variant="outline"
    spacing={0}
    aria-label={label}
    value={value ? [value] : []}
    onValueChange={(v) => {
      if (v[0]) onChange(v[0] as T)
    }}
  >
    {options.map(([v, text]) => (
      <ToggleGroupItem key={v} value={v}>
        {text}
      </ToggleGroupItem>
    ))}
  </ToggleGroup>
)
