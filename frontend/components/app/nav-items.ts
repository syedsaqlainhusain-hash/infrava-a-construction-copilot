import {
  LayoutDashboard,
  MessagesSquare,
  FileSearch,
  ClipboardList,
  Scale,
  BadgeCheck,
  type LucideIcon,
} from "lucide-react";

export type NavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  hint: string;
};

export const NAV: NavItem[] = [
  {
    href: "/app",
    label: "Overview",
    icon: LayoutDashboard,
    hint: "Today across your projects",
  },
  {
    href: "/app/copilot",
    label: "Copilot",
    icon: MessagesSquare,
    hint: "Ask the coordinator",
  },
  {
    href: "/app/documents",
    label: "Documents",
    icon: FileSearch,
    hint: "Cited answers from drawings and BOQ",
  },
  {
    href: "/app/reports",
    label: "Daily reports",
    icon: ClipboardList,
    hint: "DPR drafts from site",
  },
  {
    href: "/app/materials",
    label: "Materials",
    icon: Scale,
    hint: "Issued vs theoretical consumption",
  },
  {
    href: "/app/approvals",
    label: "Approvals",
    icon: BadgeCheck,
    hint: "Nothing leaves without a person",
  },
];
