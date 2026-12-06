import type { Metadata } from "next";
import { OnboardingForm } from "@/components/OnboardingForm";

export const metadata: Metadata = {
  title: "Career Onboarding",
  description: "Set your target roles, skills, and work preferences for personalized JobRadar AI matching.",
};

export default function OnboardingPage() {
  return <OnboardingForm />;
}
