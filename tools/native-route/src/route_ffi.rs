// Numeric-only local C ABI for the immutable rank semantics. No caller-provided
// pointers, no shared writable buffers, no untrusted string input. Existing
// authenticated durable journal remains authoritative. Fail closed on any error.
include!("route.rs");
use std::sync::{Mutex,OnceLock};
use std::panic::{catch_unwind,AssertUnwindSafe};
const MAX_HANDLES:usize=32;
struct Sessions{next:u64,engines:HashMap<u64,Engine>}
static SESSIONS:OnceLock<Mutex<Sessions>>=OnceLock::new();
fn sessions()->&'static Mutex<Sessions>{
 SESSIONS.get_or_init(||Mutex::new(Sessions{next:1,engines:HashMap::new()}))
}
fn state<T>(h:u64, f:impl FnOnce(&mut Engine)->Result<T,&'static str>)->Result<T,&'static str>{
 let mut guard=sessions().lock().map_err(|_|"poisoned")?;
 f(guard.engines.get_mut(&h).ok_or("unknown handle")?)
}
fn guarded(f:impl FnOnce()->Result<i32,&'static str>)->i32{
 match catch_unwind(AssertUnwindSafe(f)){Ok(Ok(v))=>v,Ok(Err(_))=>-1,Err(_)=>-2}
}
#[repr(C)]
pub struct QueryResult{pub status:i32,pub count:u32,pub pending_warning:u64,pub pending_relevant:u64,pub selected:[u64;50]}
impl QueryResult{
 fn failure(status:i32)->Self{Self{status,count:0,pending_warning:0,pending_relevant:0,selected:[0;50]}}
}
#[no_mangle] pub extern "C" fn ss_abi_version()->u32{1}
#[no_mangle] pub extern "C" fn ss_new()->u64{
 match catch_unwind(AssertUnwindSafe(||{
  let mut g=sessions().lock().ok()?;
  if g.engines.len()>=MAX_HANDLES{return None}
  let id=g.next;g.next=id.checked_add(1)?;g.engines.insert(id,Engine::new());Some(id)
 })){Ok(Some(id))=>id,_=>0}
}
#[no_mangle] pub extern "C" fn ss_drop(h:u64)->i32{guarded(||{
 let mut g=sessions().lock().map_err(|_|"poisoned")?;
 g.engines.remove(&h).ok_or("unknown handle")?;Ok(0)
})}
#[no_mangle] pub extern "C" fn ss_profile(h:u64,w:u64,topics:u64,tags:u64)->i32{guarded(||{
 state(h,|e|{e.profile(w as usize,topics,tags)?;Ok(0)})
})}
#[no_mangle] pub extern "C" fn ss_offer(h:u64,id:u64,w:u64,topic:u64,tags:u64,warning:u64)->i32{guarded(||{
 if warning>1{return Err("warning")}
 state(h,|e|Ok(if e.offer(id as usize,Fact{actor:w as usize,topic,tags,warning:warning==1})?{0}else{1}))
})}
#[no_mangle] pub extern "C" fn ss_receipt(h:u64,w:u64,id:u64)->i32{guarded(||{
 state(h,|e|Ok(if e.receipt(w as usize,id as usize)?{0}else{1}))
})}
#[no_mangle] pub extern "C" fn ss_stop(h:u64)->i32{guarded(||{
 state(h,|e|{e.stopped=true;Ok(0)})
})}
#[no_mangle] pub extern "C" fn ss_query(h:u64,w:u64,k:u64)->QueryResult{
 match catch_unwind(AssertUnwindSafe(||state(h,|e|{
  let (ids,warn,pending)=e.query(w as usize,k as usize)?;
  let mut selected=[0u64;50];for (i,id) in ids.iter().enumerate(){selected[i]=*id as u64}
  Ok(QueryResult{status:0,count:ids.len() as u32,pending_warning:warn as u64,pending_relevant:pending as u64,selected})
 }))){
  Ok(Ok(r))=>r,Ok(Err(_))=>QueryResult::failure(-1),Err(_)=>QueryResult::failure(-2)
 }
}
