import { afterEach, expect, it, vi } from 'vitest'

afterEach(() => {
  vi.unstubAllEnvs()
  vi.resetModules()
})

it('routes API calls to the live editing host before falling back to the app', async () => {
  vi.stubEnv('VITE_WS_URL', 'wss://collabedit-sumit253-api.onrender.com/')
  vi.stubEnv('VITE_API_URL', '/api')
  const { config } = await import('./vercel')
  expect(config.rewrites).toEqual([
    {
      source: '/api/:path*',
      destination: 'https://collabedit-sumit253-api.onrender.com/api/:path*',
    },
    { source: '/(.*)', destination: '/index.html' },
  ])
})

it.each([
  undefined,
  'wss://editor.example.org',
  'ws://editor.example.org',
  'wss://editor.example.org/api',
  'wss://collabedit-api.onrender.com',
])('rejects a missing, incorrect or upstream deployment origin (%s)', async (url) => {
  vi.stubEnv('VITE_WS_URL', url)
  await expect(import('./vercel')).rejects.toThrow('VITE_WS_URL')
})

it('rejects a separate browser API origin that would bypass the session proxy', async () => {
  vi.stubEnv('VITE_WS_URL', 'wss://collabedit-sumit253-api.onrender.com')
  vi.stubEnv('VITE_API_URL', 'https://different.example.org/api')
  await expect(import('./vercel')).rejects.toThrow('VITE_API_URL')
})
