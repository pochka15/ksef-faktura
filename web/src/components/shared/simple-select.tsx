import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

type Props = {
  value: string
  onChange: (value: string) => void
  options: [value: string, label: string][]
  className?: string
}

/** Label-aware shadcn Select for plain string choices. */
export const SimpleSelect = ({
  value,
  onChange,
  options,
  className,
}: Props) => (
  <Select
    value={value}
    onValueChange={(v) => onChange(v ?? "")}
    items={options.map(([v, label]) => ({ value: v, label }))}
  >
    <SelectTrigger className={className}>
      <SelectValue />
    </SelectTrigger>
    <SelectContent>
      {options.map(([v, label]) => (
        <SelectItem key={v} value={v}>
          {label}
        </SelectItem>
      ))}
    </SelectContent>
  </Select>
)
