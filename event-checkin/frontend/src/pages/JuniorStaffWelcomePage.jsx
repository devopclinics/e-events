import {useSearchParams} from 'react-router-dom'
import JuniorStaffOnboarding from '../components/JuniorStaffOnboarding'
import JuniorVolunteerGuide from '../components/JuniorVolunteerGuide'
import './JuniorStaffWelcomePage.css'
export default function JuniorStaffWelcomePage(){
 const [params]=useSearchParams();const event=params.get('event')||''
 const workspace=tab=>'/juniors/?'+new URLSearchParams({...(event?{event}:{}),tab}).toString()
 return <main className="junior-public-handbook">
 <header className="junior-handbook-intro"><span>FESTIO JUNIORS · A–Z</span><h1>Your complete step-by-step handbook</h1><p>Start with access, then follow the numbered instructions for your station. Search a task or jump to a chapter below. Available tools depend on your role and event setup.</p><nav><a href="#complete-guide">Browse all 20 chapters ↓</a><a href={workspace('welcome')}>Open your JP workspace →</a></nav><p className="junior-handbook-note">For administrators: start with event setup and team planning. For teachers and volunteers: start with sign-in, My shifts and your assigned child-care tasks. Practise only in a separate training event.</p></header>
 <details className="junior-handbook-start"><summary>First time here? Open the sign-in and first-shift walkthrough</summary><JuniorStaffOnboarding eventId={event}/></details>
 <div id="complete-guide"><JuniorVolunteerGuide eventId={event} onNavigate={tab=>{window.location.href=workspace(tab)}}/></div>
 </main>
}
