import { CheckSquare, Mail, Phone, Users } from "lucide-react";

/** Phone for a call, envelope for an email, people for a meeting, check for a to-do. */

export default function ActivityIcon({ type, size = 16 }) {
  if (type === "call") return <Phone size={size} aria-hidden="true" />;
  if (type === "email") return <Mail size={size} aria-hidden="true" />;
  if (type === "meeting") return <Users size={size} aria-hidden="true" />;
  return <CheckSquare size={size} aria-hidden="true" />;
}
