import { useEffect, useState } from "react"

/** The value, `ms` after it last changed. */
export const useDebounced = <T>(value: T, ms: number) => {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return debounced
}
