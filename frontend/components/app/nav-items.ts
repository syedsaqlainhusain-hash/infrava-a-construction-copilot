import {
  LayoutDashboard,
  MessagesSquare,
  FileSearch,
  ClipboardList,
  Scale,
  BadgeCheck,
  Settings2,
  Inbox,
  type LucideIcon,
} from "lucide-react";

export type NavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  hint: string;
  /** Shown only to the people who run Infrava. */
  ownerOnly?: boolean;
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
  {
    href: "/app/setup",
    label: "Project setup",
    icon: Settings2,
    hint: "Your project, team and plan",
  },
  {
    href: "/app/pilots",
    label: "Pilot requests",
    icon: Inbox,
    hint: "Who asked, and who gets a company",
    ownerOnly: true,
  },
];
