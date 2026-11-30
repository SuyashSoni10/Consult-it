import Link from 'next/link'

export default function NotFound() {
  return (
    <main className="not-found">
      <span className="eyebrow">404</span>
      <h1>Page not found</h1>
      <p>This page doesn&apos;t exist. Pick a section from the top bar, or go back to the dashboard.</p>
      <Link className="button button-primary" href="/doctor">
        Go to the dashboard
      </Link>
    </main>
  )
}
