// Rust-native recipient cache core. The established authentication/canonical
// digest layer MUST compute scope and digest and verify response MAC first.
// No signing, parsing, sockets, or new cryptographic primitive.
use std::collections::VecDeque;
use std::sync::Arc;
pub type Digest=[u8;32];
const MAX_ENTRIES:usize=1024;
const MAX_BYTES:usize=16*1024*1024;
#[derive(Clone)]
struct Entry{scope:Digest,digest:Digest,body:Arc<[u8]>}
pub struct Cache{entries:VecDeque<Entry>,bytes:usize,max_entries:usize,max_bytes:usize}
impl Cache{
 pub fn new(max_entries:usize,max_bytes:usize)->Result<Self,&'static str>{
  if max_entries==0||max_entries>MAX_ENTRIES||max_bytes==0||max_bytes>MAX_BYTES{return Err("cache bound")}
  Ok(Self{entries:VecDeque::new(),bytes:0,max_entries,max_bytes})
 }
 pub fn insert_verified(&mut self,scope:Digest,digest:Digest,body:Arc<[u8]>,verify:impl Fn(&Digest,&Digest,&[u8])->bool)->Result<bool,&'static str>{
  if !verify(&scope,&digest,&body){return Err("digest mismatch")}
  if body.len()>self.max_bytes{return Ok(false)}
  if let Some(i)=self.entries.iter().position(|e|e.scope==scope){
   let old=self.entries.remove(i).ok_or("cache state")?;self.bytes-=old.body.len();
  }
  self.bytes+=body.len();self.entries.push_back(Entry{scope,digest,body});
  while self.entries.len()>self.max_entries||self.bytes>self.max_bytes {
   let old=self.entries.pop_front().ok_or("cache state")?;self.bytes-=old.body.len();
  }
  Ok(true)
 }
 pub fn hint(&self,scope:&Digest,hint_cost:usize,ref_len:usize)->Option<Digest>{
  let cost=hint_cost.checked_add(ref_len)?;
  self.entries.iter().find(|e|&e.scope==scope&&cost<e.body.len()).map(|e|e.digest)
 }
 pub fn resolve(&self,scope:&Digest,hint:&Digest,reference:&Digest,verify:impl Fn(&Digest,&Digest,&[u8])->bool)->Result<Arc<[u8]>,&'static str>{
  if hint!=reference{return Err("reference differs from hint")}
  let e=self.entries.iter().find(|e|&e.scope==scope&&&e.digest==reference).ok_or("missing reference")?;
  if !verify(scope,reference,&e.body){return Err("cached digest mismatch")}
  Ok(e.body.clone())
 }
 pub fn clear(&mut self){self.entries.clear();self.bytes=0;}
 pub fn payload_bytes(&self)->usize{self.bytes}
}
pub fn choose_reference(hint:Option<&Digest>,actual_digest:&Digest,full_len:usize,hint_cost:usize,ref_len:usize,eligible_success:bool)->bool{
 eligible_success&&hint==Some(actual_digest)&&hint_cost.checked_add(ref_len).is_some_and(|n|n<full_len)
}
#[cfg(test)]
mod tests{
 use super::*;
 const S:Digest=[1;32];const S2:Digest=[2;32];const S3:Digest=[3;32];
 const D:Digest=[4;32];const D2:Digest=[5;32];
 // Test only the delegated verification contract; actual canonical SHA/HMAC
 // is exercised against the existing Python auth_gate by have_delta.py.
 fn verify(scope:&Digest,digest:&Digest,body:&[u8])->bool{
  (*scope==S&&*digest==D&&body==b"public canonical body A")||
  (*scope==S&&*digest==D2&&body==b"public canonical body B")||
  (*scope==S2&&*digest==D&&body==b"public canonical body A")||
  (*scope==S3&&*digest==D&&body==b"public canonical body A")
 }
 fn bytes(s:&[u8])->Arc<[u8]>{Arc::from(s)}
 #[test] fn first_and_repeat(){
  let mut c=Cache::new(2,100).unwrap();
  assert!(c.hint(&S,1,1).is_none());
  assert!(c.insert_verified(S,D,bytes(b"public canonical body A"),verify).unwrap());
  assert_eq!(c.hint(&S,1,1),Some(D));
  assert_eq!(&*c.resolve(&S,&D,&D,verify).unwrap(),b"public canonical body A");
 }
 #[test] fn wrong_scope_and_digest(){
  let mut c=Cache::new(2,100).unwrap();c.insert_verified(S,D,bytes(b"public canonical body A"),verify).unwrap();
  assert!(c.resolve(&S2,&D,&D,verify).is_err());
  assert!(c.resolve(&S,&D,&D2,verify).is_err());
  assert!(c.resolve(&S,&D,&D,|_,_,_|false).is_err());
  assert!(c.insert_verified(S,D2,bytes(b"public canonical body A"),verify).is_err());
  assert_eq!(c.hint(&S,1,1),Some(D));
 }
 #[test] fn changed_response(){
  let mut c=Cache::new(2,100).unwrap();c.insert_verified(S,D,bytes(b"public canonical body A"),verify).unwrap();
  assert!(!choose_reference(Some(&D),&D2,100,10,10,true));
  c.insert_verified(S,D2,bytes(b"public canonical body B"),verify).unwrap();
  assert!(c.resolve(&S,&D,&D,verify).is_err());assert_eq!(c.hint(&S,1,1),Some(D2));
 }
 #[test] fn eviction_and_reset(){
  let mut c=Cache::new(2,100).unwrap();
  for s in [S,S2,S3]{c.insert_verified(s,D,bytes(b"public canonical body A"),verify).unwrap();}
  assert!(c.hint(&S,1,1).is_none());assert_eq!(c.payload_bytes(),2*b"public canonical body A".len());
  c.clear();assert_eq!(c.payload_bytes(),0);assert!(c.resolve(&S2,&D,&D,verify).is_err());
 }
 #[test] fn capacity_and_small(){
  assert!(Cache::new(0,100).is_err());assert!(Cache::new(1025,100).is_err());assert!(Cache::new(1,MAX_BYTES+1).is_err());
  let mut c=Cache::new(1,1).unwrap();assert!(!c.insert_verified(S,D,bytes(b"public canonical body A"),verify).unwrap());
  let mut c=Cache::new(2,100).unwrap();c.insert_verified(S,D,bytes(b"public canonical body A"),verify).unwrap();
  assert!(c.hint(&S,usize::MAX,1).is_none());assert!(c.hint(&S,20,20).is_none());
 }
 #[test] fn stateless_selection(){
  assert!(choose_reference(Some(&D),&D,100,10,10,true));
  assert!(!choose_reference(Some(&D),&D,100,10,10,false));
  assert!(!choose_reference(Some(&D),&D2,100,10,10,true));
  assert!(!choose_reference(None,&D,100,10,10,true));
  assert!(!choose_reference(Some(&D),&D,20,10,10,true));
  assert!(!choose_reference(Some(&D),&D,100,usize::MAX,1,true));
 }
}
