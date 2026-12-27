// Vercel reads this file at deployment time. Vite uses the same origin for live edits.
const socket = process.env.VITE_WS_URL
if (!socket || !/^wss:\/\/(?:[a-z0-9-]+\.)+[a-z]{2,}\/?$/i.test(socket)) {
  throw new Error('Set VITE_WS_URL to your own API origin, e.g. wss://your-service.onrender.com')
}

const host = new URL(socket).hostname
if (host !== 'collabedit-sumit253-api.onrender.com') {
  throw new Error('VITE_WS_URL must match the Render host in the API rewrite.')
}
if (process.env.VITE_API_URL && process.env.VITE_API_URL !== '/api') {
  throw new Error('Leave VITE_API_URL unset or use /api for same-origin session cookies.')
}

export const config = {
  rewrites: [
    // Vercel validates Git deployments before evaluating computed destinations.
    {
      source: '/api/:path*',
      destination: 'https://collabedit-sumit253-api.onrender.com/api/:path*',
    },
    { source: '/(.*)', destination: '/index.html' },
  ],
}
