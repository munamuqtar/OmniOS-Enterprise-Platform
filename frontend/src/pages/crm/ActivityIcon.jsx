import { ListTodo, Mail, Phone, Users } from "lucide-react";

export default function ActivityIcon({ type, size = 16 }) {
  if (type === "call") return <Phone size={size} aria-hidden="true" />;
  if (type === "email") return <Mail size={size} aria-hidden="true" />;
  if (type === "meeting") return <Users size={size} aria-hidden="true" />;
  return <ListTodo size={size} aria-hidden="true" />;
}
