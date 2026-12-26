import type { Metadata } from "next";
import { Baloo_2, Mukta } from "next/font/google";
import "./globals.css";

const display = Baloo_2({ subsets: ["latin"], weight: ["600", "700"], variable: "--display" });
const body = Mukta({ subsets: ["latin"], weight: ["400", "500", "700"], variable: "--body" });

export const metadata: Metadata = {
  title: "Food Stori",
  description: "A Swiggy multi-agent system for food orders, groceries and dining out. Say what you want, see real options, approve exactly what you pay for.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${display.variable} ${body.variable}`}>
      <body>{children}</body>
    </html>
  );
}
