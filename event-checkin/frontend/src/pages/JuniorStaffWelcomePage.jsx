import {useSearchParams} from 'react-router-dom'
import JuniorStaffOnboarding from '../components/JuniorStaffOnboarding'
export default function JuniorStaffWelcomePage(){const [params]=useSearchParams();const event=params.get('event')||'';return <main style={{background:'#f1f7f6',minHeight:'100vh',padding:'24px clamp(12px,4vw,40px)'}}><JuniorStaffOnboarding eventId={event}/></main>}
