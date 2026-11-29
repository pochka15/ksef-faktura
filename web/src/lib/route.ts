import { useSyncExternalStore } from "react"

// Tiny hash router: #/, #/new, #/edit/<slug>, #/correct/<slug>, #/invoice/<slug>, #/ksef

export type Route = { page: string; slug: string }

const subscribe = (onChange: () => void) => {
  window.addEventListener("hashchange", onChange)
  return () => window.removeEventListener("hashchange", onChange)
}

const parse = (hash: string): Route => {
  const [page = "", slug = ""] = hash.replace(/^#\/?/, "").split("/")
  return { page, slug: decodeURIComponent(slug) }
}

/** The hash as text, so React sees a stable snapshot. */
export const useHash = () =>
  useSyncExternalStore(subscribe, () => window.location.hash)

export const useRoute = (): Route => parse(useHash())

export const navigate = (path: string) => {
  window.location.hash = `#${path}`
}
