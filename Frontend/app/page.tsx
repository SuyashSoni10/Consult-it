import { redirect } from 'next/navigation'

// The clinic dashboard is the home page.
export default function Home() {
  redirect('/doctor')
}
