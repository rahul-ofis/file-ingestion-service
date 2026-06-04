import type { ReactNode } from "react";
import { badgeToneClasses, toneDotClasses, type BadgeTone } from "@/lib/colors";

type Props = {
  tone: BadgeTone;
  children: ReactNode;
  dot?: boolean;
  className?: string;
};

export function Badge({ tone, children, dot = false, className = "" }: Props) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ring-1 ring-inset ${badgeToneClasses[tone]} ${className}`}
    >
      {dot && (
        <span
          aria-hidden
          className={`h-1.5 w-1.5 rounded-full ${toneDotClasses[tone]}`}
        />
      )}
      {children}
    </span>
  );
}
