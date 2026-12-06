import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], display: "swap" });

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  title: {
    default: "JobRadar — AI-Powered Career Site Job Search & Saved Views",
    template: "%s | JobRadar",
  },
  description:
    "Discover and semantically match engineering and tech roles across company career sites with AI-normalized filters, embeddings, and saved search views.",
  keywords: [
    "job search",
    "semantic job search",
    "AI job matching",
    "career sites",
    "software engineering jobs",
    "remote tech jobs",
  ],
  openGraph: {
    type: "website",
    url: siteUrl,
    siteName: "JobRadar",
    title: "JobRadar — AI-Powered Career Site Job Search",
    description:
      "Filter and semantically match jobs across company career sites using unified AI-extracted attributes and embeddings.",
  },
  twitter: {
    card: "summary_large_image",
    title: "JobRadar — AI-Powered Career Site Job Search",
    description:
      "Semantic & structured job discovery across direct company career portals.",
  },
  robots: {
    index: true,
    follow: true,
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={inter.className} suppressHydrationWarning>
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased dark:bg-slate-950 dark:text-slate-100">
        {children}
      </body>
    </html>
  );
}
