import { Badge } from "@/components/ui/badge"

/** `sent` maps environment to KSeF number, e.g. `{ prod: "5265877635-20261031-…" }`. */
export const SentBadges = ({ sent }: { sent: Record<string, string> }) => {
  const envs = Object.keys(sent)
  if (!envs.length) return <Badge variant="outline">local only</Badge>
  return (
    <span className="flex gap-1.5">
      {envs.map((env) => (
        <Badge
          key={env}
          variant={env === "prod" ? "default" : "secondary"}
          title={sent[env]}
        >
          {env === "prod" ? "in KSeF" : env}
        </Badge>
      ))}
    </span>
  )
}
