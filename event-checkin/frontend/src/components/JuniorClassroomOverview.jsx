import {classroomCounts} from './juniorClassroomCounts.mjs'
import './JuniorReports.css'
export default function JuniorClassroomOverview({children=[],classrooms=[],onOpen,onReports}){
 const rows=classroomCounts(children,classrooms)
 return <section className="jp-classrooms-overview" aria-label="Live classroom headcounts"><header><div><span className="jp-eyebrow">Live headcounts</span><h2>In each classroom</h2><p>Children physically in class now. Select a room to see their names.</p></div>{onReports&&<button type="button" className="jp-primary" onClick={onReports}>JP Reports & downloads</button>}</header>
  {!rows.length?<p>Add classrooms in Settings to start tracking room headcounts.</p>:<div className="jp-classroom-count-grid">{rows.map(r=><button type="button" className="jp-classroom-count" key={r.room} aria-label={'View '+r.label+' · '+r.present+' currently in class'} onClick={()=>onOpen(r.room)}><span>{r.label}</span><strong>{r.present}<small>in classroom</small></strong><span className="jp-classroom-count-meta">{r.assigned} assigned · {r.away} temporarily away</span>{r.previousOpen>0&&<span className="jp-warning">{r.previousOpen} previous-day records need review</span>}<b>View children →</b></button>)}</div>}
 </section>
}
