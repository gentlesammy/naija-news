import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  agentRules: false,
  // Resolve resource metadata before streaming so missing public resources return 404.
  htmlLimitedBots: /.*/,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
