import type { Metadata } from "next";
import { AuthShell } from "@/components/AuthShell";
import { SignupForm } from "@/components/SignupForm";

export const metadata: Metadata = {
  title: "Create Account",
  description: "Sign up for JobRadar to save multi-value job search views and match career postings with AI.",
};

export default function SignupPage() {
  return (
    <AuthShell title="Create your account" subtitle="Save custom search views and track matching roles across career sites">
      <SignupForm />
    </AuthShell>
  );
}
