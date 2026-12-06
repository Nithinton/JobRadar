import type { Metadata } from "next";
import { AuthShell } from "@/components/AuthShell";
import { LoginForm } from "@/components/LoginForm";

export const metadata: Metadata = {
  title: "Sign In",
  description: "Sign in to your JobRadar account to access saved search views and AI job matching.",
};

export default function LoginPage() {
  return (
    <AuthShell title="Welcome back" subtitle="Sign in with your username or email to access saved views">
      <LoginForm />
    </AuthShell>
  );
}
