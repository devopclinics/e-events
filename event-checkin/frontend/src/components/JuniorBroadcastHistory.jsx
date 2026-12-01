import {useEffect,useState} from 'react'
import JuniorHistoryList from './JuniorHistoryList'
export default function JuniorBroadcastHistory({call,audience}){
 const [data,setData]=useState(null),[error,setError]=useState('')
 async function load(){try{setData(await call('/broadcasts/history?audience='+audience));setError('')}catch(e){setError(e.message)}}
 useEffect(()=>{let active=true;call('/broadcasts/history?audience='+audience).then(d=>{if(active)setData(d)}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[call,audience])
 if(error)return <p role="alert">{error}</p>
 if(!data)return <p>Loading delivery history…</p>
 return <><button type="button" onClick={load}>Refresh delivery history</button><p>Queued is waiting. Accepted means provider accepted, not confirmed delivery. Delivered requires a receipt. Practice deliveries stay paused.</p><JuniorHistoryList items={data.items} initialCursor={data.next_cursor} path={'/broadcasts/history?audience='+audience} call={(path,...args)=>call(path.replace('?before_id','&before_id'),...args)} buttonLabel="Load older broadcast deliveries" renderItems={rows=>rows.length?<div>{rows.map(r=><details key={r.id}><summary>{r.recipient_name} · {r.channel.toUpperCase()} · {r.status.replaceAll('_',' ')}</summary><p>{r.recipient} · {r.created_at}</p><p>{r.body}</p>{r.error&&<p>{r.error}</p>}</details>)}</div>:<p>No broadcast deliveries yet.</p>}/></>
}
