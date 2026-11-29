import { useEffect, useMemo, useRef } from "react"

/** An object URL for the blob, valid until the blob changes (then the old one is released). */
export const useObjectUrl = (blob: Blob | undefined) => {
  const url = useMemo(() => (blob ? URL.createObjectURL(blob) : ""), [blob])
  const previous = useRef("")
  useEffect(() => {
    // Released one render late, so the iframe has already switched to the new one.
    const old = previous.current
    previous.current = url
    if (old && old !== url) URL.revokeObjectURL(old)
  }, [url])
  return url
}
