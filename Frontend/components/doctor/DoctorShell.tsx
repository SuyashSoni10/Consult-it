'use client'

import { createContext, useContext, useEffect, useState } from 'react'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { Bell, ChevronRight, HeartPulse, ListChecks, Mic, Plus, Search, Users, X } from 'lucide-react'
import { ROUTES, useApp } from '@/components/app-shell'
import { useVoiceCapture } from '@/hooks/useVoiceCapture'

/** State shared by the doctor pages (search box and voice notice live in the top bar). */
interface DoctorState {
  query: string
  filter: string
  setFilter: (value: string) => void
  voiceNotice: string
  setVoiceNotice: (value: string) => void
}

const DoctorContext = createContext<DoctorState | null>(null)

export function useDoctor(): DoctorState {
  const ctx = useContext(DoctorContext)
  if (!ctx) throw new Error('useDoctor must be used inside <DoctorShell>')
  return ctx
}

export function DoctorShell({ children }: { children: React.ReactNode }) {
  const { capabilities, patients, escalations, backendError } = useApp()
  const pathname = usePathname()
  const router = useRouter()

  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('All')
  const [voiceNotice, setVoiceNotice] = useState('')
  const [mobileNav, setMobileNav] = useState(false)
  const doctorVoice = useVoiceCapture('en', 'browser')

  // Close the mobile menu whenever the page changes.
  useEffect(() => setMobileNav(false), [pathname])

  const caseCode = pathname.startsWith('/doctor/patients/')
    ? decodeURIComponent(pathname.slice('/doctor/patients/'.length))
    : null
  const crumb =
    pathname === ROUTES.enrol
      ? 'Enrol patient'
      : pathname === ROUTES.alerts
        ? 'Live escalations'
        : caseCode
          ? (patients.find((p) => p.code === caseCode)?.name ?? caseCode)
          : 'Patients'

  const navItems = [
    { href: ROUTES.doctor, icon: Users, label: 'Patients', active: pathname === ROUTES.doctor || !!caseCode },
    { href: ROUTES.enrol, icon: Plus, label: 'Enrol patient', active: pathname === ROUTES.enrol },
    { href: ROUTES.alerts, icon: Bell, label: 'Live escalations', active: pathname === ROUTES.alerts },
  ]
  const openEscalationsCount = escalations.filter((e) => e.status === 'open').length

  const handleDoctorVoiceCommand = async () => {
    if (!doctorVoice.isListening) {
      await doctorVoice.start()
      setVoiceNotice('Listening: say "Enrol patient", "Show alerts", or a patient name / ID…')
      return
    }
    const res = await doctorVoice.stop()
    const spoken = (res.text || doctorVoice.liveText).toLowerCase()
    if (spoken.includes('new') || spoken.includes('consult') || spoken.includes('enrol')) {
      router.push(ROUTES.enrol)
      setVoiceNotice('Voice command: Opened Enrol Patient.')
    } else if (spoken.includes('alert') || spoken.includes('escalat')) {
      router.push(ROUTES.alerts)
      setVoiceNotice('Voice command: Opened Live Escalations.')
    } else {
      const matched = patients.find(
        (p) => spoken.includes(p.code.toLowerCase()) || spoken.includes(p.name.split(' ')[0].toLowerCase()),
      )
      if (matched) {
        router.push(ROUTES.patientCase(matched.code))
        setVoiceNotice(`Voice command: Opened ${matched.name} (${matched.code}).`)
      } else {
        setVoiceNotice(
          spoken
            ? `Heard "${spoken}". Try "Show alerts", "Enrol patient", or a patient name.`
            : 'No speech detected. Try "Show alerts" or "Enrol patient".',
        )
      }
    }
  }

  return (
    <DoctorContext.Provider value={{ query, filter, setFilter, voiceNotice, setVoiceNotice }}>
      <div className="doctor-layout">
        <aside className={`sidebar ${mobileNav ? 'nav-open' : ''}`}>
          <div className="sidebar-brand">
            <span className="brand-mark">
              <HeartPulse size={18} />
            </span>
            <div>
              <b>Consult-it Clinic</b>
              <small>{capabilities?.hospital_name ?? 'CARE WORKSPACE'}</small>
            </div>
            <button className="icon-btn mobile-menu-close" onClick={() => setMobileNav(false)} aria-label="Close menu">
              <X size={17} />
            </button>
          </div>

          <div className="side-label">WORKSPACE</div>
          <nav className="side-nav">
            {navItems.map(({ href, icon: Icon, label, active }) => (
              <Link key={href} href={href} className={active ? 'active' : ''} aria-current={active ? 'page' : undefined}>
                <Icon size={17} />
                {label}
                {href === ROUTES.doctor && <span className="nav-count">{patients.length}</span>}
                {href === ROUTES.alerts && openEscalationsCount > 0 && (
                  <span className="live-count">{openEscalationsCount}</span>
                )}
              </Link>
            ))}
          </nav>

          <div className="sidebar-spacer" />

          <div className="doctor-profile">
            <div className="avatar">CT</div>
            <div>
              <b>Care Team</b>
              <small>{capabilities?.llm_provider?.toUpperCase() ?? 'FASTAPI'}</small>
            </div>
          </div>
          <div className="sidebar-foot">
            <span className="online-dot" /> {backendError ? 'Backend offline' : 'Connected to FastAPI'}
          </div>
        </aside>

        <main className="doctor-main">
          <div className="doctor-topbar">
            <button className="icon-btn mobile-menu-open" onClick={() => setMobileNav(!mobileNav)} aria-label="Open menu">
              <ListChecks size={20} />
            </button>
            <div className="breadcrumb">
              <Link href={ROUTES.doctor}>Care workspace</Link>
              {caseCode && (
                <>
                  <ChevronRight size={14} />
                  <Link href={ROUTES.doctor}>Patients</Link>
                </>
              )}
              <ChevronRight size={14} />
              <b>{crumb}</b>
            </div>
            <div className="topbar-actions">
              <label className="searchbox">
                <Search size={16} />
                <input
                  aria-label="Search patients"
                  placeholder="Search patients or PT code..."
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value)
                    // Searching only makes sense on the patient list.
                    if (pathname !== ROUTES.doctor) router.push(ROUTES.doctor)
                  }}
                />
              </label>
              <button
                className={`button button-quiet voice-command ${doctorVoice.isListening ? 'text-red-600' : ''}`}
                onClick={() => void handleDoctorVoiceCommand()}
              >
                <Mic size={16} /> {doctorVoice.isListening ? 'Listening…' : 'Voice command'}
              </button>
              <Link className="button button-primary top-new" href={ROUTES.enrol}>
                <Plus size={16} /> Enrol patient
              </Link>
            </div>
          </div>

          {children}
        </main>
      </div>
    </DoctorContext.Provider>
  )
}
