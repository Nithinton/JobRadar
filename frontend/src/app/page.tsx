import type { Metadata } from "next";
import { JobRadarWorkspace } from "@/components/JobRadarWorkspace";

export const metadata: Metadata = {
  title: "Job Feed & Semantic Search",
  description:
    "Browse AI-normalized jobs from direct company career sites with multi-value filters, semantic similarity matching, and saved search views.",
};

export default function HomePage() {
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "WebSite",
    name: "JobRadar",
    description: "AI-powered career site job search and saved views",
  };

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
      />
      <JobRadarWorkspace />
    </>
  );
}
