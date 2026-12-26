import type { NextConfig } from "next";

const config: NextConfig = {
  reactStrictMode: true, devIndicators: false,
  // Stop `next dev` from writing its own AGENTS.md. CLAUDE.md holds this project's rules.
  agentRules: false, experimental: { agentUpgrade: false },
};
export default config;
