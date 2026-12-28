// Local untrusted numeric projection worker; never an authentication boundary.
// Existing journal must verify and commit the selected receipt IDs.
use std::collections::{HashMap, HashSet};
use std::io::{self, BufRead, Read, Write};
use std::time::Instant;
const MAX_WORKERS:usize=1000;
const MAX_FACTS:usize=100_000;
const MAX_POSTINGS:usize=2_000_000;
const MAX_RECEIPTS:usize=2_000_000;
const MAX_LINE:usize=128;
const MAX_TIMINGS:usize=100_000;
#[derive(Clone,Copy,PartialEq,Eq)]
struct Fact { actor:usize, topic:u64, tags:u64, warning:bool }
#[derive(Default)]
struct Profile { topic:u64,tags:u64, bucket:[Vec<usize>;17], total:usize }
struct Worker { profile:usize, own:usize, own_warn:usize, received:HashSet<usize>, received_warn:usize }
fn score(p:&Profile,f:Fact)->Option<usize>{
 if p.topic&f.topic==0{return None}
 if f.warning{return Some(0)}
 let s=(p.tags&f.tags).count_ones() as usize;
 if s==0{None}else{Some(s)}
}
struct Engine {
 p:Vec<Profile>, d:HashMap<(u64,u64),usize>, w:Vec<Worker>,
 f:Vec<Fact>, posts:usize, receipts:usize, stopped:bool, started:bool
}
impl Engine {
 fn new()->Self{Self{p:Vec::new(),d:HashMap::new(),w:Vec::new(),f:Vec::new(),posts:0,receipts:0,stopped:false,started:false}}
 fn profile(&mut self,id:usize,topics:u64,tags:u64)->Result<(),&'static str>{
  if self.started||self.stopped||id!=self.w.len()||id>=MAX_WORKERS||topics==0||tags==0||topics.count_ones()>16||tags.count_ones()>16{return Err("profile")}
  let pi=if let Some(&i)=self.d.get(&(topics,tags)){i}else{
   let i=self.p.len();self.p.push(Profile{topic:topics,tags,..Default::default()});self.d.insert((topics,tags),i);i};
  self.w.push(Worker{profile:pi,own:0,own_warn:0,received:HashSet::new(),received_warn:0});Ok(())
 }
 fn offer(&mut self,id:usize,f:Fact)->Result<bool,&'static str>{
  if self.stopped||self.w.len()<2||f.actor>=self.w.len()||f.topic.count_ones()!=1||f.tags==0||f.tags.count_ones()>16{return Err("offer")}
  if id<self.f.len(){return if self.f[id]==f{Ok(false)}else{Err("conflicting replay")}}
  if id!=self.f.len()||id>=MAX_FACTS{return Err("gap/limit")}
  let n=self.p.iter().filter(|p|score(p,f).is_some()).count();
  if self.posts+n>MAX_POSTINGS{return Err("posting limit")}
  self.started=true;self.f.push(f);
  for p in &mut self.p {if let Some(s)=score(p,f){p.bucket[s].push(id);p.total+=1;self.posts+=1;}}
  let w=&mut self.w[f.actor];if score(&self.p[w.profile],f).is_some(){w.own+=1;if f.warning{w.own_warn+=1;}}
  Ok(true)
 }
 fn receipt(&mut self,w:usize,id:usize)->Result<bool,&'static str>{
  if self.stopped||w>=self.w.len()||id>=self.f.len(){return Err("receipt")}
  let f=self.f[id];let worker=&mut self.w[w];
  if f.actor==w||score(&self.p[worker.profile],f).is_none(){return Err("ineligible")}
  if worker.received.contains(&id){return Ok(false)}
  if self.receipts>=MAX_RECEIPTS{return Err("receipt limit")}
  worker.received.insert(id);self.receipts+=1;
  if f.warning{worker.received_warn+=1}
  Ok(true)
 }
 fn query(&self,w:usize,k:usize)->Result<(Vec<usize>,usize,usize),&'static str>{
  if w>=self.w.len()||k==0||k>50{return Err("query")}
  let worker=&self.w[w];let p=&self.p[worker.profile];
  let pending=p.total-worker.own-worker.received.len();
  let warnings=p.bucket[0].len()-worker.own_warn-worker.received_warn;
  let mut got=Vec::with_capacity(k);let mut selected_warn=0;
  for s in [0,16,15,14,13,12,11,10,9,8,7,6,5,4,3,2,1] {
   for id in &p.bucket[s] {
    if self.f[*id].actor!=w&&!worker.received.contains(id){
     got.push(*id);if s==0{selected_warn+=1}
     if got.len()==k{break}
    }
   }
   if got.len()==k{break}
  }
  let pending_relevant=pending-got.len();
  Ok((got,warnings-selected_warn,pending_relevant))
 }
}
fn num<T:std::str::FromStr>(s:&str)->Result<T,&'static str>{
 if s.is_empty()||!s.bytes().all(|b|b.is_ascii_digit())||s.len()>20{return Err("number")}
 s.parse().map_err(|_|"number")
}
fn handle(e:&mut Engine,s:&str)->Result<Option<String>,&'static str>{
 let x:Vec<_>=s.split_ascii_whitespace().collect();
 match x.as_slice(){
  ["P",w,t,g]=>{e.profile(num(w)?,num(t)?,num(g)?)?;Ok(None)}
  ["O",id,w,t,g,warning]=>{let flag=match *warning{"0"=>false,"1"=>true,_=>return Err("flag")};e.offer(num(id)?,Fact{actor:num(w)?,topic:num(t)?,tags:num(g)?,warning:flag})?;Ok(None)}
  ["R",w,id]=>{e.receipt(num(w)?,num(id)?)?;Ok(None)}
  ["Q",w,k]=>{let (got,warning,pending)=e.query(num(w)?,num(k)?)?;let mut out=format!("Q {} {}",warning,pending);for id in got{out.push(' ');out.push_str(&id.to_string())}Ok(Some(out))}
  ["S"]=>{e.stopped=true;Ok(None)}
  _=>Err("shape")
 }
}
fn main()->io::Result<()>{
 let stdin=io::stdin();let mut input=stdin.lock();let stdout=io::stdout();let mut output=io::BufWriter::new(stdout.lock());let mut e=Engine::new();
 let mut line=Vec::with_capacity(MAX_LINE);let mut times=Vec::<u128>::new();let mut queries=0usize;
 loop {
  line.clear();
  // Bound allocation: read_until on arbitrary input would be unbounded.
  let read=(&mut input).take((MAX_LINE+1) as u64).read_until(b'\n',&mut line)?;
  if read==0{break}
  if line.len()>MAX_LINE||line.last()!=Some(&b'\n'){writeln!(output,"ERR line")?;break}
  let s=match std::str::from_utf8(&line){Ok(s)=>s,Err(_)=>{writeln!(output,"ERR utf8")?;output.flush()?;continue}};
  let start=Instant::now();
  match handle(&mut e,s){
   Ok(Some(x))=>{queries=queries.saturating_add(1);if times.len()<MAX_TIMINGS{times.push(start.elapsed().as_nanos())}writeln!(output,"{}",x)?;output.flush()?}
   Ok(None)=>{}
   Err(err)=>{writeln!(output,"ERR {}",err)?;output.flush()?}
  }
 }
 times.sort_unstable();
 let rss_kib=std::fs::read_to_string("/proc/self/status").ok().and_then(|data|data.lines().find(|line|line.starts_with("VmHWM:")).and_then(|line|line.split_whitespace().nth(1)).and_then(|n|n.parse::<usize>().ok())).unwrap_or(0);
 if !times.is_empty(){let n=times.len();eprintln!("{{\"queries\":{},\"p50_ns\":{},\"p95_ns\":{},\"postings\":{},\"facts\":{},\"receipts\":{},\"rss_kib\":{}}}",queries,times[(n-1)/2],times[(n-1)*95/100],e.posts,e.f.len(),e.receipts,rss_kib)}
 output.flush()
}
