import type { NextConfig } from "next";

const config: NextConfig = {
  poweredByHeader: false,
  turbopack: { root: __dirname },
  async headers() {
    // These addresses hold the reader's token: keep them out of search engines and away from the outlets we link to.
    const headers = [{ key: "Referrer-Policy", value: "no-referrer" }, { key: "X-Robots-Tag", value: "noindex" }];
    return ["/n/:path*", "/desafio/:path*", "/api/:path*"].map((source) => ({ source, headers }));
  },
};

export default config;
