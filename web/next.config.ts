import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Keep large multipart uploads working smoothly
  experimental: {
    serverActions: {
      bodySizeLimit: "100mb",
    },
  },
};

export default nextConfig;
