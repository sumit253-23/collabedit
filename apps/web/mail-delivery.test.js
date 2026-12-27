import { afterEach, expect, it, vi } from 'vitest'
import nodemailer from 'nodemailer'
import handler from './api/mail-delivery.mjs'

vi.mock('nodemailer', () => ({ default: { createTransport: vi.fn() } }))
afterEach(() => {
  vi.unstubAllEnvs()
  vi.resetAllMocks()
})

const key = 'x'.repeat(48)
const body = { to: 'ada@example.org', subject: 'Confirm', text: 'https://example.org/#token=abc' }
async function post(payload, token = key) {
  vi.stubEnv('MAIL_RELAY_KEY', key)
  vi.stubEnv('GMAIL_USER', 'sender@example.org')
  vi.stubEnv('GMAIL_APP_PASSWORD', 'fixture')
  const res = { setHeader: vi.fn(), status: vi.fn().mockReturnThis(), end: vi.fn() }
  await handler(
    { method: 'POST', headers: { authorization: 'Bearer ' + token }, body: payload },
    res,
  )
  return res.status.mock.calls[0][0]
}

it('rejects invalid keys, unsafe recipients and header injection before SMTP', async () => {
  expect(await post(body, 'y'.repeat(48))).toBe(401)
  expect(await post({ ...body, to: 'a@example.org,b@example.org' })).toBe(400)
  expect(await post({ ...body, subject: 'a\r\nBcc: b@example.org' })).toBe(400)
  expect(nodemailer.createTransport).not.toHaveBeenCalled()
})

it('checks authentication without sending and only confirms accepted messages', async () => {
  const smtp = { sendMail: vi.fn(), verify: vi.fn(), close: vi.fn() }
  nodemailer.createTransport.mockReturnValue(smtp)
  expect(await post({ verify: true })).toBe(204)
  expect(smtp.sendMail).not.toHaveBeenCalled()
  expect(await post(body)).toBe(201)
  expect(smtp.sendMail).toHaveBeenCalledWith(
    expect.objectContaining({ text: body.text, to: { address: body.to, name: '' } }),
  )
  smtp.sendMail.mockRejectedValueOnce(new Error('provider error'))
  expect(await post(body)).toBe(502)
})
