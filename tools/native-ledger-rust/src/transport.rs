// Local-only authenticated NDJSON transport interoperability implementation.
// Eight fixed worker threads, admission before dispatch, one operation/connection.
use crate::{auth,journal::Journal,db::R,strict_json,profile};
use serde_json::{Value,json};
use std::{collections::{BTreeMap,BTreeSet},io::{self,BufRead,Read,Write},net::{TcpListener,TcpStream,SocketAddrV4,Ipv4Addr},sync::{Arc,mpsc,atomic::{AtomicBool,Ordering}},thread,time::{Instant,Duration},fs,os::unix::fs::MetadataExt,path::Path};
const MAX:usize=1024*1024;const WORKERS:usize=8;const ZERO:&str="0000000000000000000000000000000000000000000000000000000000000000";
const FAIL:&str="Invalid transport frame or request.";
const TIMEOUT:Duration=Duration::from_secs(2);
#[cfg(target_os="linux")]
#[link(name="crypto")]
extern "C"{fn RAND_bytes(buf:*mut u8,n:i32)->i32;}
fn need(b:bool)->R<()>{if b{Ok(())}else{Err(FAIL.into())}}
fn remain(deadline:Instant)->R<Duration>{let d=deadline.saturating_duration_since(Instant::now());need(!d.is_zero())?;Ok(d)}
fn recv(sock:&mut TcpStream,deadline:Instant)->R<Value>{
 let mut data=vec![];let mut buf=[0u8;65536];
 loop{let d=remain(deadline)?;sock.set_read_timeout(Some(d)).map_err(|_|FAIL)?;need(data.len()<=MAX)?;
  let want=buf.len().min(MAX+1-data.len());let n=sock.read(&mut buf[..want]).map_err(|_|FAIL)?;need(n>0)?;
  let old=data.len();data.extend_from_slice(&buf[..n]);
  if let Some(i)=data[old..].iter().position(|b|*b==b'\n'){need(old+i==data.len()-1&&data.len()<=MAX)?;break}
 }
 let v=strict_json::parse(&data)?;need(v.is_object())?;auth::canonical(&v)?;Ok(v)
}
fn frame(v:&Value)->R<Vec<u8>>{let mut b=auth::canonical(v)?.into_bytes();b.push(b'\n');need(b.len()<=MAX)?;Ok(b)}
fn send(sock:&mut TcpStream,v:&Value,deadline:Instant)->R<()>{let b=frame(v)?;let mut offset=0;while offset<b.len(){sock.set_write_timeout(Some(remain(deadline)?)).map_err(|_|FAIL)?;let n=sock.write(&b[offset..]).map_err(|_|FAIL)?;need(n>0)?;offset+=n;}Ok(())}
#[cfg(target_os="linux")]
fn challenge()->R<String>{let mut b=[0u8;32];need(unsafe{RAND_bytes(b.as_mut_ptr(),32)}==1)?;Ok(auth::hexd(&b))}

#[cfg(target_os="macos")]
#[link(name="Security",kind="framework")]
extern "C"{static kSecRandomDefault:*const std::ffi::c_void;fn SecRandomCopyBytes(random:*const std::ffi::c_void,count:usize,bytes:*mut std::ffi::c_void)->i32;}
#[cfg(target_os="macos")]
fn challenge()->R<String>{let mut b=[0u8;32];need(unsafe{SecRandomCopyBytes(kSecRandomDefault,b.len(),b.as_mut_ptr().cast())}==0)?;Ok(auth::hexd(&b))}

fn mac(key:&[u8],mh:&str,actor:&str,ch:&str,kind:&str,body:&Value)->R<String>{
 let mut obj=json!({"domain":format!("swarm-signal/transport/{kind}/v1"),"manifest_sha256":mh,"actor":actor,"challenge":ch});obj[kind]=body.clone();Ok(auth::hexd(&auth::mac(key,auth::canonical(&obj)?.as_bytes())?))
}
fn scope(mh:&str,a:&str)->R<String>{auth::hash(&json!({"domain":"swarm-signal/recipient-feed/v1","manifest_sha256":mh,"actor":a}))}
fn offset(mh:&str,a:&str,cur:&Value)->R<(usize,String)>{
 if cur.is_null(){return Ok((0,ZERO.into()))}
 let s=cur.as_str().ok_or(FAIL)?;let p:Vec<_>=s.split(':').collect();need(p.len()==3&&p[0]==scope(mh,a)?&&p[1].len()<=5&&p[1].bytes().all(|b|b.is_ascii_digit()))?;
 let n=p[1].parse::<usize>().map_err(|_|FAIL)?;need(n<=10000&&n.to_string()==p[1]&&auth::hex(&json!(p[2])).is_some()&&(n!=0||p[2]==ZERO))?;Ok((n,p[2].into()))
}
fn cursor(mh:&str,a:&str,n:usize,anchor:&str)->R<String>{Ok(format!("{}:{n}:{anchor}",scope(mh,a)?))}
fn advance(anchor:&str,events:&[Value])->R<String>{
 need(auth::hex(&json!(anchor)).is_some())?;let mut state=[0u8;32];
 for i in 0..32{state[i]=u8::from_str_radix(&anchor[i*2..i*2+2],16).map_err(|_|FAIL)?;}
 for e in events{let digest=auth::sha(auth::canonical(e)?.as_bytes())?;let mut b=[0;64];b[..32].copy_from_slice(&state);b[32..].copy_from_slice(&digest);state=auth::sha(&b)?;}Ok(auth::hexd(&state))
}
fn shape(r:&Value)->R<&str>{let op=r["op"].as_str().ok_or(FAIL)?;
 match op{"append"=>need(auth::keys(r,&["op","envelope"])&&r["envelope"].is_object())?,
 "events"=>need(auth::keys(r,&["op","cursor","limit"])&&r["cursor"].as_u64().is_some()&&r["limit"].as_u64().is_some_and(|x|x>=1&&x<=100))?,
 "feed"=>need(auth::keys(r,&["op","cursor","limit"])&&(r["cursor"].is_null()||r["cursor"].as_str().is_some_and(|s|s.len()<=135))&&r["limit"].as_u64().is_some_and(|x|x>=1&&x<=100))?,_=>return Err(FAIL.into())}Ok(op)
}
struct Config{path:String,identity:(u64,u64),manifest:Value,wire:Value,keys:BTreeMap<String,Vec<u8>>,mh:String}
impl Config{
 fn check(&self)->R<()>{let s=fs::metadata(&self.path).map_err(|_|FAIL)?;need((s.dev(),s.ino())==self.identity)}
 fn signed(&self,a:&str,ch:&str,r:&Value)->R<Value>{Ok(json!({"response":r,"mac":mac(&self.keys[a],&self.mh,a,ch,"response",r)?}))}
 fn page(&self,a:&str,ch:&str,events:&[Value],start:usize,anchor:Option<&str>)->R<Value>{
  let _t=profile::time(&profile::TRANSPORT_PAGE);
  let fit=|n:usize|->R<Option<Value>>{let cur=if let Some(ank)=anchor{json!(cursor(&self.mh,a,start+n,&advance(ank,&events[..n])?)?)}else{json!(start+n)};let r=json!({"status":"OK","events":events[..n],"cursor":cur});Ok(if self.signed(a,ch,&r).and_then(|x|frame(&x)).is_ok(){Some(r)}else{None})};
  if let Some(r)=fit(events.len())?{return Ok(r)}
  let mut lo=1;let mut hi=events.len().saturating_sub(1);let mut best=None;
  while lo<=hi{let n=(lo+hi)/2;if let Some(r)=fit(n)?{best=Some(r);lo=n+1;}else{hi=n-1;}}
  Ok(best.unwrap_or(json!({"status":"REJECTED"})))
 }
 fn operate(&self,j:&Journal,a:&str,ch:&str,r:&Value)->R<Value>{
  let op=shape(r)?;self.check()?;let _t=profile::time(if op=="append"{&profile::WRITE_OPERATE}else{&profile::READ_OPERATE});
  if op=="append"{need(r["envelope"]["event"]["actor"].as_str()==Some(a))?;return j.call(&json!({"op":"journal_append","envelope":r["envelope"]}))}
  if op=="feed"{let (n,anchor)=offset(&self.mh,a,&r["cursor"])?;
   let v=j.call(&json!({"op":"journal_feed","actor":a,"cursor":n,"limit":r["limit"],"anchor":anchor}))?;
   let e=v[1].as_array().ok_or(FAIL)?;self.page(a,ch,e,n,Some(&anchor))
  }else{let n=r["cursor"].as_u64().and_then(|n|usize::try_from(n).ok()).ok_or(FAIL)?;
   let v=j.call(&json!({"op":"journal_page","cursor":n,"limit":r["limit"]}))?;let e=v[1].as_array().ok_or(FAIL)?;self.page(a,ch,e,n,None)}
 }
 fn handle(&self,j:&Journal,mut sock:TcpStream)->R<()>{
  let deadline=Instant::now()+TIMEOUT;let ch=challenge()?;send(&mut sock,&json!({"challenge":ch}),deadline)?;
  let q=recv(&mut sock,deadline)?;need(auth::keys(&q,&["actor","challenge","request","mac"])&&q["challenge"]==ch)?;
  let a=q["actor"].as_str().ok_or(FAIL)?;let k=self.keys.get(a).ok_or(FAIL)?;let sig=auth::hex(&q["mac"]).ok_or(FAIL)?;
  need(auth::eq(sig,&mac(k,&self.mh,a,&ch,"request",&q["request"])?))?;
  j.set_deadline(Some(deadline));let r=self.operate(j,a,&ch,&q["request"]).unwrap_or(json!({"status":"REJECTED"}));j.set_deadline(None);send(&mut sock,&self.signed(a,&ch,&r)?,deadline)
 }
}
fn file_json(path:&str)->R<Value>{
 // Reuse cert CLI's nonfollowing bounded file reader for synthetic/private keys.
 strict_json::parse(&crate::cert_cli::open(Path::new(path),16*MAX)?)
}
pub fn serve(args:&[String])->R<()>{
 need(args.len()==5)?;let path=std::path::absolute(Path::new(&args[2])).map_err(|_|FAIL)?.to_str().ok_or(FAIL)?.to_owned();
 let m=file_json(&args[3])?;let wire=file_json(&args[4])?;let keys_obj=wire.as_object().ok_or(FAIL)?;let roles=auth::roles(&m)?;
 let mut keys=BTreeMap::new();let mut effective=BTreeSet::new();need(keys_obj.len()==roles.len()&&keys_obj.keys().all(|a|roles.contains(a)))?;
 for (a,k) in keys_obj{let k=auth::key(k)?;need(effective.insert(auth::effective(&k)?))?;keys.insert(a.clone(),k);}
 let j=Journal::open(&path,&m,&wire)?;drop(j);let meta=fs::metadata(&path).map_err(|_|FAIL)?;
 let cfg=Arc::new(Config{path,identity:(meta.dev(),meta.ino()),mh:auth::hash(&m)?,manifest:m,wire,keys});
 let listener=TcpListener::bind(SocketAddrV4::new(Ipv4Addr::LOCALHOST,0)).map_err(|_|FAIL)?;
 let addr=listener.local_addr().map_err(|_|FAIL)?;let (ready_tx,ready_rx)=mpsc::channel::<usize>();
 let mut slots=vec![];let mut threads=vec![];
 for i in 0..WORKERS{let (tx,rx)=mpsc::sync_channel::<TcpStream>(0);slots.push(tx);let cfg=cfg.clone();let ready=ready_tx.clone();
  threads.push(thread::spawn(move||{let mut j=match Journal::open(&cfg.path,&cfg.manifest,&cfg.wire){Ok(j)=>j,Err(_)=>return};j.set_cache_limit(2*MAX);
   while ready.send(i).is_ok(){match rx.recv(){Ok(s)=>{let _=cfg.handle(&j,s);},Err(_)=>break}}
  }));
 }
 drop(ready_tx);
 let mut initially_idle:Vec<usize>=vec![];for _ in 0..WORKERS{match ready_rx.recv_timeout(Duration::from_secs(8)){Ok(i)=>initially_idle.push(i),Err(_)=>{drop(slots);for h in threads{let _=h.join();}return Err(FAIL.into())}}}
 let stop=Arc::new(AtomicBool::new(false));let flag=stop.clone();
 let recent=std::env::var_os("SWARM_RESEARCH_IDLE").is_some_and(|x|x=="recent");
 let t=thread::spawn(move||{for s in listener.incoming(){if flag.load(Ordering::Acquire){break}if let Ok(s)=s{
  let _t=profile::time(&profile::DISPATCH);
  // Drain only currently ready workers. Each worker sends readiness exactly once per job.
  // When recent mode is off, preserve the original selection order exactly.
  let selected=if recent{while let Ok(i)=ready_rx.try_recv(){initially_idle.push(i);}initially_idle.pop()}else{initially_idle.pop().or_else(||ready_rx.try_recv().ok())};
  if let Some(i)=selected{let _=slots[i].send(s);}else{drop(s)}
 }}});
 println!("{}",json!({"status":"READY","host":"127.0.0.1","port":addr.port()}));io::stdout().flush().map_err(|_|FAIL)?;
 // EOF or a stop line controls shutdown. No public listener or unbounded jobs.
 let mut line=String::new();let _=io::stdin().lock().read_line(&mut line);
 stop.store(true,Ordering::Release);let _=TcpStream::connect(addr);let _=t.join();for h in threads{let _=h.join();}profile::emit();Ok(())
}

struct Client{addr:SocketAddrV4,mh:String,actor:String,key:Vec<u8>,timeout:Duration}
impl Client{
 fn call(&self,r:&Value)->R<Value>{
  let op=shape(r)?;let deadline=Instant::now()+self.timeout;
  let mut sock=TcpStream::connect_timeout(&self.addr.into(),remain(deadline)?).map_err(|_|FAIL)?;
  let c=recv(&mut sock,deadline)?;need(auth::keys(&c,&["challenge"]))?;let ch=auth::hex(&c["challenge"]).ok_or(FAIL)?;
  let req=json!({"actor":self.actor,"challenge":ch,"request":r,"mac":mac(&self.key,&self.mh,&self.actor,ch,"request",r)?});
  send(&mut sock,&req,deadline)?;let v=recv(&mut sock,deadline)?;
  need(auth::keys(&v,&["response","mac"])&&v["response"].is_object())?;
  let sig=auth::hex(&v["mac"]).ok_or(FAIL)?;let response=&v["response"];
  need(auth::eq(sig,&mac(&self.key,&self.mh,&self.actor,ch,"response",response)?))?;
  if response["status"]=="REJECTED"{return Ok(json!({"status":"REJECTED"}))}
  if op=="append"{need(auth::keys(response,&["status"])&&matches!(response["status"].as_str(),Some("ACCEPTED"|"DUPLICATE"|"GAP")))?;}
  else{
   need(auth::keys(response,&["status","events","cursor"])&&response["status"]=="OK")?;
   let events=response["events"].as_array().ok_or(FAIL)?;need(events.len()<=r["limit"].as_u64().ok_or(FAIL)? as usize)?;
   if op=="feed"{let (off,anchor)=offset(&self.mh,&self.actor,&r["cursor"])?;let c=cursor(&self.mh,&self.actor,off+events.len(),&advance(&anchor,events)?)?;need(response["cursor"]==c)?;}
   else{let cur=r["cursor"].as_u64().ok_or(FAIL)?;need(response["cursor"].as_u64()==cur.checked_add(events.len() as u64))?;}
  }
  remain(deadline)?;Ok(response.clone())
 }
}
pub fn client(args:&[String])->R<()>{
 need(args.len()==6)?;let m=file_json(&args[2])?;let k=file_json(&args[3])?;let actor=args[4].clone();let roles=auth::roles(&m)?;need(roles.contains(&actor))?;let key=auth::key(&k)?;
 let port=args[5].parse::<u16>().map_err(|_|FAIL)?;need(port>0)?;
 let c=Client{addr:SocketAddrV4::new(Ipv4Addr::LOCALHOST,port),mh:auth::hash(&m)?,actor,key,timeout:TIMEOUT};
 let mut stdout=io::BufWriter::new(io::stdout().lock());
 for l in io::stdin().lock().lines(){let line=l.map_err(|_|FAIL)?;let r=match strict_json::parse(line.as_bytes()){
 Ok(q) if shape(&q).is_ok()=>c.call(&q).unwrap_or_else(|_|json!({"status":"UNKNOWN","reason":"UNVERIFIED_TRANSPORT_OUTCOME"})),
 _=>json!({"status":"REJECTED"})
};writeln!(stdout,"{}",r).map_err(|_|FAIL)?;stdout.flush().map_err(|_|FAIL)?;}Ok(())
}
