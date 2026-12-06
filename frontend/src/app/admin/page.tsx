import type { Metadata } from "next";
import { AdminDashboard } from "@/components/AdminDashboard";

export const metadata: Metadata = {
  title: "Admin & Scraper Dashboard",
  description: "Monitor background workers, control scrapers, inspect errors, and manage JobRadar data.",
};

export default function AdminPage() {
  return <AdminDashboard />;
}
