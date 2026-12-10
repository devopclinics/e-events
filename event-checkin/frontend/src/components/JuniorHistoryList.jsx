import {useEffect, useRef, useState} from 'react'

export default function JuniorHistoryList({items, initialCursor, path, call, title, buttonLabel, renderItems}) {
  const [older,setOlder]=useState([]),[cursor,setCursor]=useState(undefined)
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const mounted=useRef(true),loading=useRef(false)
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false}},[])
  useEffect(()=>{
    setOlder(previous=>[...new Map([...previous,...items].map(row=>[row.id,row])).values()])
  },[items])
  const next=cursor===undefined?initialCursor:cursor
  // New live rows take precedence, while already loaded older pages survive
  // the workspace's regular refresh. Cursors are stable timestamp/ID positions.
  const rows=[...new Map([...older,...items].map(row=>[row.id,row])).values()]
    .sort((a,b)=>{
      const first=a.occurred_at||a.created_at,second=b.occurred_at||b.created_at
      return first===second?(a.id<b.id?1:a.id>b.id?-1:0):first<second?1:-1
    })
  async function more(){
    if(!next||loading.current)return
    loading.current=true;setBusy(true);setError('')
    try{
      const page=await call(path+'?before_id='+encodeURIComponent(next)+'&limit=100')
      if(mounted.current){setOlder(previous=>[...previous,...page.items]);setCursor(page.next_cursor)}
    }catch(err){if(mounted.current)setError(err.message||'Unable to load older records. Try again.')}
    finally{loading.current=false;if(mounted.current)setBusy(false)}
  }
  const content=<>{renderItems(rows)}{next&&<button type="button" className="jp-primary" disabled={busy} onClick={more}>{busy?'Loading older records…':buttonLabel}</button>}{error&&<p role="alert" className="jp-error">{error}</p>}</>
  return title?<details><summary>{title} ({rows.length}{next?'+':''})</summary>{content}</details>:<section aria-label="Guardian notification history">{content}</section>
}
