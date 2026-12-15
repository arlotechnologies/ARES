import React,{useEffect,useState,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import './public/assets/speaking-orb.js'
import {command,team} from './phoneFlow.mjs'
import {useTheme} from './src/Look'
import '@fontsource/instrument-serif/400.css'
import '@fontsource-variable/jost'
import './src/styles.css'
import './mobile.css'

const defaults={groq:'openai/gpt-oss-120b',openai:'gpt-4o-mini',gemini:'gemini-2.5-flash',deepseek:'deepseek-chat',mistral:'mistral-small-latest'}
function saved(key,initial){
  const [value,set]=useState(()=>JSON.parse(localStorage.getItem(key)??'null')??initial)
  return [value,next=>{localStorage.setItem(key,JSON.stringify(next));set(next)}]
}
function Mobile({providers,wake}){
  const [page,show]=useState('Talk')
  const [history,record]=saved('history',[])
  const [facts,remember]=saved('memory',[])
  const [provider,choose]=saved('provider','groq')
  const [models,change]=saved('models',defaults)
  const [lang,language]=saved('language','en-IN')
  const [spoken,toggle]=saved('speak',true)
  const [theme,appearance]=saved('theme','dark')
  const [text,type]=useState('')
  const [secret,enter]=useState('')
  const [message,notice]=useState('')
  const [busy,status]=useState('')
  const [start,reset]=saved('start',0)
  const [setup,done]=saved('onboard2',false)
  const [offline,setOffline]=saved('offline',true)
  const [awake,setAwake]=useState(Phone.enabled())
  const flow=useRef(null)
  const worker=useRef(null)
  const end=useRef(null)
  useTheme(theme)
  const model=models[provider]||''
  const connected=Phone.has(provider)
  const thread=history.slice(start)
  function finish(answer,error=false){
    record([...JSON.parse(localStorage.getItem("history")||"[]"),{role:'assistant',content:answer}])
    status('')
    if(spoken&&!error)Phone.speak(answer.replace(/https?:\/\/\S+|[*#_]/g,'').slice(0,1500),lang)
  }
  function send(raw){
    const content=raw.trim()
    if(!content)return
    type('')
    const next=[...history,{role:'user',content}]
    record(next)
    function reply(answer){
      record([...next,{role:'assistant',content:answer}])
      status('')
      if(spoken) Phone.speak(answer,lang)
    }
    const t=content.replace(new RegExp('^'+wake+'(?:[ ,.!?]+|$)','i'),'').replace(/[.?!]+$/,'').trim()
    if(/^confirm send$/i.test(t)){
      status('Checking draft')
      Phone.action('sendDraft','')
      return
    }
    Phone.clearDraft()
    const result=command(t,flow.current)
    if(result){
      flow.current=result.next||null
      if(result.action){
        status('Working')
        Phone.action(result.action,result.arg)
      }else{
        reply(result.reply)
        Phone.progress(result.reply)
        if(result.next)Phone.follow()
      }
      return
    }
    let m
    if(!t||/^(hi|hello|hey)$/i.test(t))return reply('Hi, how can I help?')
    if(/^stop$/i.test(t)){Phone.speak('',lang);status('');return}
    if(/^(what time is it|time|what.s the time|time kya hai|టైం ఎంత)$/i.test(t))return reply(new Date().toLocaleTimeString(lang,{hour:'numeric',minute:'2-digit'}))
    if(/^(date|today.s date|what.s the date)$/i.test(t))return reply(new Date().toLocaleDateString(lang,{dateStyle:'full'}))
    if((m=t.match(/^(?:remember that|remember|take a note|note) (.+)/i))){
      remember([...facts,m[1]].slice(-40));return reply('Saved on this phone.')
    }
    if(/^(what do you know about me|my notes|read my notes)$/i.test(t))return reply(facts.join('. ')||'No notes saved yet.')
    status('Working')
    if((m=t.match(/^(?:open|launch) (.+)$/i)))return Phone.action(/^(camera|settings)$/i.test(m[1])?m[1].toLowerCase():'app',m[1])
    if((m=t.match(/^(?:set )?(?:a )?timer (?:for )?(\d+) (seconds?|minutes?|hours?)$/i))){
      const seconds=Number(m[1])*({s:1,m:60,h:3600}[m[2][0].toLowerCase()])
      if(seconds>0&&seconds<86400)return Phone.action('timer',String(seconds))
      return reply('Choose a timer under 24 hours.')
    }
    if((m=t.match(/^(?:set )?volume (?:to )?(\d{1,3})%?$/i))&&Number(m[1])<=100)return Phone.action('volume',m[1])
    if((m=t.match(/^(?:call|dial) ([+\d -]+)$/i)))return Phone.action('call',m[1])
    for(const [pattern,action] of [[/^play (.+?)(?: on youtube)?$/i,'youtube'],[/^(?:directions to|navigate to|map) (.+)/i,'map'],[/^(?:google|search for|search) (.+)/i,'search'],[/^(?:add event|schedule) (.+)/i,'calendar'],[/^draft message (.+)/i,'message']]){
      if((m=t.match(pattern)))return Phone.action(action,m[1])
    }
    if(!connected||!model.trim())return reply('For AI answers, choose a model and save your API key in Settings.')
    if(/^ask (?:the )?team /i.test(t)){
      status('Consulting team')
      team(t,(prompt,callback)=>{
        worker.current=callback
        Phone.ask(provider,model.trim(),JSON.stringify([{role:'system',content:prompt},{role:'user',content:t}]))
      },finish)
      return
    }
    status('Thinking')
    Phone.ask(provider,model.trim(),JSON.stringify([{role:'system',content:'You are ARES on Android. Answer directly in the user’s language in a few natural sentences. Never claim to perform phone actions. Saved facts: '+JSON.stringify(facts)},...next.slice(start).slice(-9)]))
  }
  window.receive=(kind,value)=>{
    if(kind==='wakeState'){setAwake(value==='on');if(value==='off'&&busy==='Listening')status('');return}
    if(kind==='ready'){status('Listening');return}
    if(kind==='error'){worker.current=null;flow.current=null;notice(value)}
    if(kind==='reply'&&worker.current){
      const callback=worker.current
      worker.current=null
      callback(value)
      return
    }
    if(kind==='cancel')status('')
    else if(kind==='heard'){if(!busy||busy==='Listening')send(value)}
    else {Phone.progress(value.slice(0,90));finish(value,kind==='error')}
  }
  window.goBack=()=>page==='Talk'?Phone.minimize():show('Talk')
  useEffect(()=>{end.current?.scrollIntoView()},[history,page,busy])
  function listen(){if(!busy){status('Listening');if(offline||awake)Phone.offline(false,lang);else Phone.listen(lang)}}
  const permissions=<div className="options">
    <label className="switch">Offline Whisper<input type="checkbox" checked={offline} disabled={awake} onChange={()=>setOffline(!offline)}/></label>
    <p className="hint">Whisper transcribes locally. AI answers use your provider.</p>
    <label className="switch">Listen for Hey ARES<input type="checkbox" checked={awake} onChange={()=>awake?Phone.disable():Phone.offline(true,lang)}/></label>
    <p className="hint">Uses the microphone while unlocked, even over other apps. Stop from the notification or here. Listening uses battery.</p>
    {Object.entries({notifications:'Show listening notification',overlay:'Show floating orb and captions',camera:'Allow flashlight access',brightness:'Allow brightness changes',controls:'Enable voice controls'}).map(([id,name])=>
      <button key={id} className="btn" onClick={()=>Phone.permit(id)}>{name}</button>)}
    <p className="hint">Optional accessibility access reads screen elements and taps controls for commands in WhatsApp, YouTube and Chrome. Review drafts before sending. Captions can appear over other apps.</p>
  </div>
  if(!setup)return <main className="mobile"><section className="feed setup">
    <speaking-orb state="listening" particles="900"/>
    <h1>Meet ARES</h1><p>Talk or type. Choose permissions now or later in Settings.</p>
    {permissions}
    {message&&<p>{message}</p>}</section>
    <button className="btn primary begin" onClick={()=>done(true)}>Continue to ARES</button></main>
  return <main className="mobile">
    <header><strong>ARES</strong><button onClick={()=>Phone.speak('',lang)}>Stop audio</button></header>
    {page==='Talk'?<>
      <section className="feed">
        <button className='sphere compact' disabled={!!busy} onClick={listen}>
          <speaking-orb particles="1200" state={busy&&busy!=='Listening'?'thinking':'listening'} level={busy?'0.8':'0.22'}/>
          <span>{busy||(awake?'Listening for Hey ARES':'Tap to speak')}</span>
        </button>
        {!thread.length&&<div className="welcome"><h1>How can I help?</h1>{!connected&&<button className="link" onClick={()=>show('Settings')}>Connect an AI provider</button>}</div>}
        {thread.map((m,i)=><div key={i} className={'msg '+(m.role==='user'?'you':'ares')}><div className="bubble bubble-text">{m.content}</div></div>)}
        {busy&&<p role="status" className="hint">{busy}…</p>}<div ref={end}/>
      </section>
      <form className="prompt" onSubmit={e=>{e.preventDefault();if(!busy)send(text)}}>
        <input aria-label="Message ARES" maxLength={4000} placeholder="Message ARES" value={text} onChange={e=>type(e.target.value)}/>
        <button disabled={!!busy} className="btn primary" type="button" onClick={()=>text.trim()?send(text):listen()}>{text.trim()?'Send':'Speak'}</button>
      </form>
    </>:<section className="feed"><h1>{page}</h1>
      {page==='Settings'?<>
        {permissions}
        <label>AI provider<select value={provider} onChange={e=>{choose(e.target.value);enter('');notice('')}}>{Object.entries(providers).map(([id,p])=><option key={id} value={id}>{p.label}</option>)}</select></label>
        <label>Model ID<input value={model} onChange={e=>change({...models,[provider]:e.target.value})}/></label>
        <label>API key<input type="password" autoComplete="off" value={secret} placeholder={connected?'Key stored on device':'Paste your provider key'} onChange={e=>enter(e.target.value)}/></label>
        <p className="hint">AI questions send recent messages and saved notes to this provider. Android’s speech service may process audio online.</p>
        <div className="row">{[false,true].map(remove=><button key={String(remove)} className="btn" disabled={remove?!connected:!secret.trim()} onClick={()=>{
          const ok=Phone.save(provider,remove?'':secret.trim());enter('');notice(ok?(remove?'Key removed':'Key saved. Send a question to test it.'):'Unable to save key.')
        }}>{remove?'Remove key':'Save key'}</button>)}</div><p role="status">{message}</p>
        <label>Speech language<select value={lang} onChange={e=>language(e.target.value)}><option value="en-IN">English · India</option><option value="en-US">English · US</option><option value="hi-IN">हिन्दी</option><option value="te-IN">తెలుగు</option></select></label>
        <label className="switch">Speak replies<input type="checkbox" checked={spoken} onChange={()=>toggle(!spoken)}/></label>
        <label className="switch">Dark mode<input type="checkbox" checked={theme==='dark'} onChange={()=>appearance(theme==='dark'?'light':'dark')}/></label>
      </>:<>
        <button className="btn" disabled={!!busy} onClick={()=>{reset(history.length);show('Talk')}}>New conversation</button>
        <h3>Saved notes</h3>{facts.map((f,i)=><p key={i}>{f} <button className="link" onClick={()=>remember(facts.filter((_,j)=>j!==i))}>Forget</button></p>)}
        <h3>Messages</h3>{history.map((m,i)=><p key={i}><b>{m.role==='user'?'You':'ARES'}</b> {m.content}</p>)}
        <button className="btn" disabled={!!busy||!history.length} onClick={()=>{if(confirm('Clear chat history?')){record([]);reset(0)}}}>Clear history</button>
      </>}
    </section>}
    <footer>{['Talk','History','Settings'].map(p=><button key={p} aria-current={page===p} onClick={()=>{enter('');notice('');show(p)}}>{p}</button>)}</footer>
  </main>
}
fetch('/config.json').then(r=>r.json()).then(config=>createRoot(document.getElementById('root')).render(<Mobile {...config}/>))



