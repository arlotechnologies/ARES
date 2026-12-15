import React,{useEffect,useState,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {ThinkingOrb} from 'thinking-orbs'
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
  const end=useRef(null)
  useTheme(theme)
  const model=models[provider]||''
  const connected=Phone.has(provider)
  const thread=history.slice(start)
  function finish(answer,error=false){
    record([...history,{role:'assistant',content:answer}])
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
    status('Thinking')
    Phone.ask(provider,model.trim(),JSON.stringify([{role:'system',content:'You are ARES on Android. Answer directly in the user’s language in a few natural sentences. Never claim to perform phone actions. Saved facts: '+JSON.stringify(facts)},...next.slice(start).slice(-9)]))
  }
  window.receive=(kind,value)=>{
    if(kind==='cancel')status('')
    else if(kind==='heard')send(value)
    else finish(value,kind==='error')
  }
  window.goBack=()=>page==='Talk'?Phone.minimize():show('Talk')
  useEffect(()=>{end.current?.scrollIntoView()},[history,page,busy])
  function listen(){if(!busy){status('Listening');Phone.listen(lang)}}
  return <main className="mobile">
    <header><strong>ARES</strong><button onClick={()=>Phone.speak('',lang)}>Stop audio</button></header>
    {page==='Talk'?<>
      <section className="feed">
        <button className='sphere compact' disabled={!!busy} onClick={listen}>
          <span className="aura"><ThinkingOrb size={64} state={busy==='Listening'?'listening':busy?'solving':'breathing'} theme={theme}/></span>
          <span>{busy||'Tap to speak'}</span>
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



