import type { ReactNode } from "react";
import { ArrowUpRight } from "lucide-react";

/**
 * A section whose controls still live on another page: one plain line and the button
 * that opens that page. Sections replace this with their own controls as they move in.
 */
export default function ElsewhereCard({
  href,
  action,
  children,
}: {
  href: string;
  action: string;
  children: ReactNode;
}) {
  return (
    <section className="page-card settings-card">
      <div className="settings-row settings-elsewhere">
        <p className="settings-elsewhere-text">{children}</p>
        <a className="button" href={href}>
          {action}
          <ArrowUpRight size={14} />
        </a>
      </div>
    </section>
  );
}
