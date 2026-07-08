import * as React from "react"
import { cn } from "../../lib/utils"

export interface StatDotProps extends React.HTMLAttributes<HTMLSpanElement> {
  status?: "online" | "offline" | "warning" | "idle"
}

const StatDot = React.forwardRef<HTMLSpanElement, StatDotProps>(
  ({ className, status = "idle", ...props }, ref) => {
    const statuses = {
      online: "bg-green-500",
      offline: "bg-red-500",
      warning: "bg-yellow-500",
      idle: "bg-gray-400 dark:bg-gray-600",
    }

    return (
      <span
        ref={ref}
        className={cn("relative flex h-3 w-3", className)}
        {...props}
      >
        {status === "online" && (
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-green-400 opacity-75"></span>
        )}
        <span className={cn("relative inline-flex rounded-full h-3 w-3", statuses[status])}></span>
      </span>
    )
  }
)
StatDot.displayName = "StatDot"

export { StatDot }
