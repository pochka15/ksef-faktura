import { Moon, Plus, Sun } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { useTheme } from "@/components/theme-provider"
import type { State } from "@/lib/types"
import { cn, tw } from "@/lib/utils"

const tabs = [
  ["", "Invoices"],
  ["ksef", "KSeF"],
] as const

const linkStyles = tw`
  rounded-md px-3 py-1.5 text-sm text-muted-foreground transition-colors
  hover:bg-accent hover:text-accent-foreground
`

type Props = { st: State | undefined; page: string }

export const AppHeader = ({ st, page }: Props) => {
  const { setTheme } = useTheme()
  // The invoice, editor and correction screens all belong to the Invoices tab.
  const current = page === "ksef" ? "ksef" : ""
  const toggle = () =>
    setTheme(
      document.documentElement.classList.contains("dark") ? "light" : "dark"
    )
  return (
    <header className="sticky top-0 z-10 border-b bg-background/85 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-2">
        <div className="mr-2 flex items-center gap-2 text-lg font-bold tracking-tight">
          <span className="grid size-7 place-items-center rounded-lg bg-foreground">
            <span className="h-3 w-1 rounded-full bg-primary" />
          </span>
          ksef
        </div>
        <nav className="flex gap-1">
          {tabs.map(([path, label]) => (
            <a
              key={path}
              href={`#/${path}`}
              className={cn(
                linkStyles,
                current === path &&
                  "bg-accent font-medium text-accent-foreground"
              )}
            >
              {label}
            </a>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          {st && (
            <span className="hidden text-sm text-muted-foreground sm:inline">
              {st.seller.name}
            </span>
          )}
          {st && st.envs.length > 1 && (
            <span className="hidden gap-1 sm:flex">
              {st.envs.map((env) => (
                <Badge
                  key={env}
                  variant={st.tokens[env] ? "default" : "outline"}
                  title={st.tokens[env] ? "token stored" : "no token"}
                >
                  {env}
                </Badge>
              ))}
            </span>
          )}
          <Button render={<a href="#/new" />} nativeButton={false} size="sm">
            <Plus />
            <span className="hidden sm:inline">New invoice</span>
            <span className="sm:hidden">New</span>
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label="Toggle theme"
            onClick={toggle}
          >
            <Sun className="hidden dark:block" />
            <Moon className="dark:hidden" />
          </Button>
        </div>
      </div>
    </header>
  )
}
