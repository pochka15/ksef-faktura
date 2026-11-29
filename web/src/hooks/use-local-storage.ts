import { useEffect, useState } from "react"

/** String state mirrored to localStorage; every access is guarded (private windows, blocked storage). */
export const useLocalStorage = (key: string, initial = "") => {
  const [value, setValue] = useState(() => {
    try {
      return localStorage.getItem(key) ?? initial
    } catch {
      return initial
    }
  })
  useEffect(() => {
    try {
      localStorage.setItem(key, value)
    } catch {
      // storage unavailable: the value just isn't remembered
    }
  }, [key, value])
  return [value, setValue] as const
}
