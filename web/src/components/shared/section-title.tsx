import type { ReactNode } from "react"

/** A small uppercase caption above a block. */
export const Eyebrow = ({ children }: { children: ReactNode }) => (
  <div className="text-xs font-medium tracking-widest text-muted-foreground uppercase">
    {children}
  </div>
)
