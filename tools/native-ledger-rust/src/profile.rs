// Private diagnostic counters only. Disabled unless explicitly requested by local research harness.
// Aggregated counts/timings, no event bodies or actor/key material.
use std::{sync::{OnceLock,atomic::{AtomicU64,Ordering}},time::Instant};
use serde_json::{Value,json};
static ENABLE:OnceLock<bool>=OnceLock::new();
fn enabled()->bool{*ENABLE.get_or_init(||std::env::var_os("SWARM_RESEARCH_PROFILE").is_some_and(|x|x=="1"))}
pub struct Metric{count:AtomicU64,ns:AtomicU64}
impl Metric{const fn new()->Self{Self{count:AtomicU64::new(0),ns:AtomicU64::new(0)}}fn value(&self)->Value{json!({"count":self.count.load(Ordering::Relaxed),"ns":self.ns.load(Ordering::Relaxed)})}}
pub struct Timer{metric:&'static Metric,start:Option<Instant>}
impl Drop for Timer{fn drop(&mut self){if let Some(s)=self.start {self.metric.count.fetch_add(1,Ordering::Relaxed);self.metric.ns.fetch_add(s.elapsed().as_nanos().min(u64::MAX as u128) as u64,Ordering::Relaxed);}}}
pub fn time(metric:&'static Metric)->Timer{Timer{metric,start:enabled().then(Instant::now)}}
pub fn count(metric:&'static Metric){if enabled(){metric.count.fetch_add(1,Ordering::Relaxed);}}
macro_rules! metrics {($($id:ident),+) => {$(pub static $id:Metric=Metric::new();)+ pub fn result()->Value{json!({$(stringify!($id):$id.value()),+})}}}
metrics!(WINDOW,VERSION,CACHED_READ,CACHE_HIT,CACHE_MISS,CACHE_INELIGIBLE,PIN_MANIFEST,SNAPSHOT,SNAPSHOT_ELIGIBILITY,FEED_INDEX,FEED_HIT,FEED_MISS,SCOPED,ANCHOR,TRANSPORT_PAGE,READ_OPERATE,WRITE_OPERATE,DISPATCH);
pub fn emit(){if enabled(){eprintln!("SWARM_RESEARCH_PROFILE {}",result());}}
