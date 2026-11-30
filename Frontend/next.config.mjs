/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone', // self-contained server for the Docker image
  images: {
    unoptimized: true,
  },
}

export default nextConfig
