import { timingSafeEqual } from 'node:crypto'
import nodemailer from 'nodemailer'

// Only the Render backend knows the relay key. Never return SMTP errors or message data.
export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store')
  if (req.method !== 'POST') return res.status(405).end()
  const { MAIL_RELAY_KEY: key, GMAIL_USER: user, GMAIL_APP_PASSWORD: pass } = process.env
  const actual = Buffer.from(req.headers.authorization ?? '')
  const expected = Buffer.from(`Bearer ${key}`)
  if (
    !key ||
    key.length < 32 ||
    actual.length !== expected.length ||
    !timingSafeEqual(actual, expected)
  ) {
    return res.status(401).end()
  }
  if (!user || !pass) return res.status(503).end()
  const { to, subject, text, verify } = req.body ?? {}
  if (
    verify !== true &&
    (typeof to !== 'string' ||
      !/^[^\s@,;<>]+@[^\s@,;<>]+$/.test(to) ||
      typeof subject !== 'string' ||
      /[\r\n]/.test(subject) ||
      typeof text !== 'string' ||
      !text)
  )
    return res.status(400).end()

  const smtp = nodemailer.createTransport({
    host: 'smtp.gmail.com',
    port: 465,
    secure: true,
    auth: { user, pass },
    connectionTimeout: 8000,
    greetingTimeout: 8000,
    socketTimeout: 15000,
    disableFileAccess: true,
    disableUrlAccess: true,
  })
  try {
    if (verify === true) {
      await smtp.verify()
      return res.status(204).end()
    }
    await smtp.sendMail({
      from: { name: 'CollabEdit', address: user },
      to: { name: '', address: to },
      subject,
      text,
    })
    return res.status(201).end()
  } catch {
    return res.status(502).end()
  } finally {
    smtp.close()
  }
}
