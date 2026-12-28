// File-safe cert CLI: raw digest names, non-following regular file reads,
// immutable stat checks and atomic exclusive publication. Linux research only.
use crate::{auth,certificate,journal::Journal,db::R,strict_json};
use serde_json::{Value,json};
use base64::{Engine as _,engine::general_purpose::STANDARD};
use std::{collections::BTreeMap,fs::{self,File,OpenOptions},io::{Read,Write},os::fd::{AsRawFd,FromRawFd},os::unix::fs::{OpenOptionsExt,MetadataExt},path::{Path,PathBuf},ffi::CString};
const MAX:usize=1024*1024;const FAIL:&str="Certificate verification or issuance requirements not met.";
fn need(b:bool)->R<()>{if b{Ok(())}else{Err(FAIL.into())}}
fn read(mut f:File,max:usize)->R<Vec<u8>>{let before=f.metadata().map_err(|_|FAIL)?;need(before.is_file()&&before.len()>0&&before.len()<=max as u64)?;
 let mut out=Vec::with_capacity(before.len() as usize);(&mut f).take(max as u64+1).read_to_end(&mut out).map_err(|_|FAIL)?;
 let after=f.metadata().map_err(|_|FAIL)?;need(out.len() as u64==before.len()&&before.len()==after.len()&&before.mtime()==after.mtime()&&before.mtime_nsec()==after.mtime_nsec()&&before.ctime()==after.ctime()&&before.ctime_nsec()==after.ctime_nsec())?;Ok(out)}
pub(crate) fn open(path:&Path,max:usize)->R<Vec<u8>>{let f=OpenOptions::new().read(true).custom_flags(libc::O_NOFOLLOW|libc::O_NONBLOCK).open(path).map_err(|_|FAIL)?;read(f,max)}
fn hexkey(s:&str)->R<String>{need(s.len()>=64&&s.len()%2==0&&s.bytes().all(|x|x.is_ascii_hexdigit()))?;let bytes=(0..s.len()).step_by(2).map(|i|u8::from_str_radix(&s[i..i+2],16)).collect::<Result<Vec<_>,_>>().map_err(|_|FAIL)?;Ok(STANDARD.encode(bytes))}

#[cfg(target_os="linux")]
fn directory_names(d:&File)->R<Vec<String>>{let fdpath=PathBuf::from(format!("/proc/self/fd/{}",d.as_raw_fd()));let mut v=vec![];for e in fs::read_dir(&fdpath).map_err(|_|FAIL)?{let s=e.map_err(|_|FAIL)?.file_name().into_string().map_err(|_|FAIL)?;need(auth::hex(&json!(s)).is_some())?;v.push(s);need(v.len()<=10000)?;}v.sort();Ok(v)}
// Darwin: enumerate a separate opened descriptor relative to the pinned directory,
// never resolve the original directory path after opening it. Each enumeration starts at offset 0.
#[cfg(target_os="macos")]
fn directory_names(d:&File)->R<Vec<String>>{
 let fd=unsafe{libc::openat(d.as_raw_fd(),b".\0".as_ptr().cast(),libc::O_RDONLY|libc::O_DIRECTORY|libc::O_NOFOLLOW|libc::O_CLOEXEC)};need(fd>=0)?;
 let dir=unsafe{libc::fdopendir(fd)};if dir.is_null(){unsafe{libc::close(fd)};return Err(FAIL.into())}
 struct Guard(*mut libc::DIR);impl Drop for Guard{fn drop(&mut self){unsafe{libc::closedir(self.0)};}}
 let guard=Guard(dir);let mut v=vec![];
 loop{unsafe{*libc::__error()=0};let e=unsafe{libc::readdir(guard.0)};if e.is_null(){need(unsafe{*libc::__error()}==0)?;break}
 let name=unsafe{std::ffi::CStr::from_ptr((*e).d_name.as_ptr())}.to_str().map_err(|_|FAIL)?;
 if name=="."||name==".."{continue}need(auth::hex(&json!(name)).is_some())?;v.push(name.to_owned());need(v.len()<=10000)?;}
 v.sort();Ok(v)
}

fn evidence(path:&Path)->R<Value>{
 let d=OpenOptions::new().read(true).custom_flags(libc::O_DIRECTORY|libc::O_NOFOLLOW).open(path).map_err(|_|FAIL)?;
 // Read the pinned directory descriptor, not a later path replacement.
 let names=||directory_names(&d);
 let expected=names()?;let mut total=0usize;let mut data=BTreeMap::new();
 for s in &expected{let n=CString::new(s.as_str()).map_err(|_|FAIL)?;let fd=unsafe{libc::openat(d.as_raw_fd(),n.as_ptr(),libc::O_RDONLY|libc::O_NOFOLLOW|libc::O_NONBLOCK|libc::O_CLOEXEC)};need(fd>=0)?;let f=unsafe{File::from_raw_fd(fd)};let b=read(f,MAX)?;total=total.checked_add(b.len()).ok_or(FAIL)?;need(total<=16*MAX)?;data.insert(s.clone(),STANDARD.encode(b));}
 need(names()?==expected)?;Ok(json!(data))
}
fn normalized(p:&Path)->R<PathBuf>{if p.exists(){return fs::canonicalize(p).map_err(|_|FAIL.into())}let parent=p.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));Ok(fs::canonicalize(parent).map_err(|_|FAIL)?.join(p.file_name().ok_or(FAIL)?))}
fn distinct(cert:&Path,inputs:&[PathBuf],ev:&Path)->R<PathBuf>{
 let c=normalized(cert)?;let e=fs::canonicalize(ev).map_err(|_|FAIL)?;need(!c.starts_with(&e))?;
 let cm=fs::metadata(cert).ok();
 for f in inputs{need(c!=normalized(f)?)?;if let (Some(a),Ok(b))=(&cm,fs::metadata(f)){need((a.dev(),a.ino())!=(b.dev(),b.ino()))?;}}
 if let Some(a)=cm{for f in fs::read_dir(ev).map_err(|_|FAIL)?{if let Ok(b)=f.map_err(|_|FAIL)?.metadata(){need((a.dev(),a.ino())!=(b.dev(),b.ino()))?;}}}
 Ok(c)
}
fn publish(cert:&Path,value:&Value)->R<()>{need(fs::symlink_metadata(cert).is_err())?;let dir=cert.parent().ok_or(FAIL)?;let mut tmp=None;
 for n in 0..64{let path=dir.join(format!(".swarm-cert-{}-{n}",std::process::id()));if let Ok(f)=OpenOptions::new().write(true).create_new(true).mode(0o600).open(&path){tmp=Some((path,f));break}}
 let (path,mut f)=tmp.ok_or(FAIL)?;
 let result=(||->R<()>{f.write_all(auth::canonical(value)?.as_bytes()).map_err(|_|FAIL)?;f.write_all(b"\n").map_err(|_|FAIL)?;f.sync_all().map_err(|_|FAIL)?;fs::hard_link(&path,cert).map_err(|_|FAIL)?;Ok(())})();let _=fs::remove_file(&path);result
}
pub fn run(args:&[String])->R<bool>{
 let op=args.get(1).ok_or(FAIL)?;need(matches!(op.as_str(),"issue"|"verify"))?;
 let mut a=BTreeMap::new();let allowed=["--journal","--manifest","--keys","--verifier-key","--artifact","--evidence-dir","--certificate","--expected-run"];
 need((args.len()-2)%2==0)?;for pair in args[2..].chunks_exact(2){need(allowed.contains(&pair[0].as_str())&&a.insert(pair[0].as_str(),pair[1].as_str()).is_none())?;}
 let p=|n:&str|->R<PathBuf>{Ok(PathBuf::from(*a.get(n).ok_or(FAIL)?))};
 let db=p("--journal")?;need(db.is_file())?;let mf=p("--manifest")?;let kf=p("--keys")?;let vf=p("--verifier-key")?;let af=p("--artifact")?;let ev=p("--evidence-dir")?;let cert=p("--certificate")?;
 let resolved=fs::canonicalize(&db).map_err(|_|FAIL)?;let mut paths=vec![db.clone(),mf.clone(),kf.clone(),vf.clone(),af.clone()];for s in ["-wal","-shm","-journal"]{let mut x=resolved.as_os_str().to_owned();x.push(s);paths.push(x.into());}
 let dest=distinct(&cert,&paths,&ev)?;
 if op=="issue"{need(fs::symlink_metadata(&cert).is_err()&&fs::symlink_metadata(&dest).is_err())?;}
 let m=strict_json::parse(&open(&mf,16*MAX)?)?;let keys=strict_json::parse(&open(&kf,16*MAX)?)?;
 let mut wire=BTreeMap::new();for (actor,key) in keys.as_object().ok_or(FAIL)?{wire.insert(actor.clone(),hexkey(key.as_str().ok_or(FAIL)?)?);}
 let key_bytes=open(&vf,16*MAX)?;need(key_bytes.is_ascii())?;
 let vk=hexkey(std::str::from_utf8(&key_bytes).map_err(|_|FAIL)?.trim_matches(|c:char|c.is_whitespace()||matches!(c,'\u{1c}'..='\u{1f}')))?;
 let artifact=STANDARD.encode(open(&af,MAX)?);let evdata=evidence(&ev)?;
 let j=Journal::open(db.to_str().ok_or(FAIL)?,&m,&json!(wire))?;
 if op=="issue"{let result=certificate::call(&j,&json!({"op":"journal_cert_issue","artifact":artifact,"evidence":evdata,"verifier_key":vk}))?;publish(&dest,&result)?;Ok(true)}
 else{let run=a.get("--expected-run").ok_or(FAIL)?;let result=certificate::call(&j,&json!({"op":"journal_cert_verify","artifact":artifact,"evidence":evdata,"verifier_key":vk,"certificate":strict_json::parse(&open(&cert,MAX)?)?,"expected_run_id":run}))?;Ok(result["status"]=="PASS")}
}
