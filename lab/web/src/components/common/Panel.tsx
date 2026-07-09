import * as React from "react"
import { cn } from "../../lib/utils"

export interface PanelProps extends Omit<React.HTMLAttributes<HTMLDivElement>, 'title'> {
  title?: React.ReactNode
  description?: React.ReactNode
  action?: React.ReactNode
}

const Panel = React.forwardRef<HTMLDivElement, PanelProps>(
  ({ className, title, description, action, children, ...props }, ref) => (
    <div
      ref={ref}
      className={cn("rounded-lg border border-border bg-surface shadow-sm", className)}
      {...props}
    >
      {(title || description || action) && (
        <div className="flex flex-col space-y-1.5 border-b border-border p-4 sm:flex-row sm:items-center sm:justify-between sm:space-y-0">
          <div>
            {title && <h3 className="font-semibold leading-none tracking-tight">{title}</h3>}
            {description && <p className="text-sm text-text-muted mt-1.5">{description}</p>}
          </div>
          {action && <div className="flex shrink-0 items-center">{action}</div>}
        </div>
      )}
      <div className="p-4">{children}</div>
    </div>
  )
)
Panel.displayName = "Panel"

export { Panel }
