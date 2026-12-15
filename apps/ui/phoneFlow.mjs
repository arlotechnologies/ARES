export function address(text){
  return text.toLowerCase().trim().replace(/\b(?:at the rate(?: of)?|at sign|at)\b/g,'@')
    .replace(/\bdot\b/g,'.').replace(/\bunderscore\b/g,'_').replace(/\b(?:dash|hyphen)\b/g,'-')
    .replace(/\s/g,'').replace(/\.$/,'')
}

export function command(text,flow){
  if(/^(cancel|stop|never mind)$/i.test(text))return {reply:'Cancelled.'}
  if(flow?.kind==='mail'){
    if(!flow.to){
      const to=address(text)
      if(!/^[\w.+-]+@[\w.-]+\.[a-z]{2,}$/i.test(to))return {next:flow,reply:'Please repeat the email address.'}
      return {next:{...flow,to},reply:'To '+to+'. What is the subject?'}
    }
    if(!flow.subject)return {next:{...flow,subject:text},reply:'What should the email say?'}
    if(!flow.body)return {next:{...flow,body:text},reply:'To '+flow.to+'. Subject: '+flow.subject+'. '+text+'. Say open draft or cancel.'}
    if(/^(open draft|yes|send(?: it)?)$/i.test(text))return {action:'mail',arg:JSON.stringify(flow)}
    return {next:flow,reply:'Say open draft or cancel.'}
  }
  if(flow?.kind==='whatsapp'){
    return {action:'whatsapp',arg:JSON.stringify({...flow,body:text})}
  }
  let m
  if((m=text.match(/^(?:open )?youtube[ ,]*(?:and )?(?:search(?: for)?|find) (.+)$/i)))
    return {action:'youtube',arg:m[1].trim()}
  if(/^(?:open gmail.*(?:write|compose|mail to)|(?:write|compose|send) (?:an? )?(?:email|mail)\b)/i.test(text))
    return {next:{kind:'mail'},reply:'What is the email address?'}
  if((m=text.match(/^(?:open )?whats\s?app[ ,]*(?:and )?(?:search(?: for)?|message) (.+)$/i))){
    const [name,body]=m[1].split(/(?:[ ,.]+(?:and )?(?:write|type|send)(?: a)?(?: message)?(?: saying)?[ ,:]+)/i)
    const draft={kind:'whatsapp',name:name.replace(/(?:[ ,.]+(?:and )?open (?:the )?chat).*$/i,'').trim(),
      body:body?.replace(/[, ]+and send(?: the message| it)?$/i,'').trim()||''}
    if(!draft.name)return {reply:'Please give the contact name.'}
    return {action:'whatsapp',arg:JSON.stringify(draft),next:draft.body?null:draft}
  }
  const shortcuts={'play it':'play','play the first result':'play','go back':'back','go home':'home',
    'open notification bar':'notifications','open notifications':'notifications','show notifications':'notifications',
    'recent apps':'recents','close the tab':'close','close tab':'close'}
  if(Object.prototype.hasOwnProperty.call(shortcuts,text.toLowerCase()))return {action:'control',arg:shortcuts[text.toLowerCase()]}
  if((m=text.match(/^(increase|decrease|raise|lower) (?:the )?(brightness|volume)$/i)))
    return {action:m[2].toLowerCase()==='volume'?'adjust':'brightness',arg:/increase|raise/i.test(m[1])?'1':'-1'}
  if((m=text.match(/^turn (on|off) (?:the )?(?:flash(?:light)?|torch)$/i)))return {action:'torch',arg:m[1].toLowerCase()}
  if(/^turn (?:on|off) (?:mobile )?data$/i.test(text))return {action:'data',arg:''}
}

export function team(question,ask,complete){
  const notes=[]
  const askPart=()=>{
    if(parts.length){
      const part=parts.shift()
      ask('Answer this part briefly. '+part,answer=>{notes.push(part+'\n'+answer);askPart()})
    }else{
      const findings=notes.join('\n')
      ask('Critique these findings for mistakes, gaps and risks.\n'+findings,review=>
        ask('Combine the findings and critique in three to five sentences.\n'+findings+'\n'+review,complete))
    }
  }
  let parts=[]
  ask('Plan two independent research questions. Output one per line, without introduction.',plan=>{
    parts=plan.split('\n').filter(s=>s.trim()).slice(0,2)
    if(!parts.length)parts.push(question)
    askPart()
  })
}
