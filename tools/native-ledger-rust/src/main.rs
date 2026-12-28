#[cfg(not(any(target_os="linux",target_os="macos")))]
compile_error!("Native research runtime currently supports Linux and macOS only");
mod auth;
mod completion;
mod certificate;
mod cert_cli;
mod journal;
mod profile;
mod strict_json;
mod transport;
mod demo;
mod db;
mod ledger;
use db::R;
use serde_json::{Value,json};
use std::io::{self,BufRead,Write};
fn run()->R<()>{
 let args:Vec<String>=std::env::args().collect();if args.len()!=2{return Err("usage: swarm-native-ledger-research DB_PATH".into())}
 let mut journal:Option<journal::Journal>=None;let mut ledger:Option<ledger::Ledger>=None;let stdin=io::stdin();let mut out=io::BufWriter::new(io::stdout().lock());
 for line in stdin.lock().lines(){let line=line.map_err(|e|e.to_string())?;
 let res=(||->R<Value>{let req:Value=strict_json::parse(line.as_bytes())?;let op=req["op"].as_str().ok_or("missing operation")?;
 if op=="journal_open"{if journal.is_some(){return Err("already open".into())}journal=Some(journal::Journal::open(&args[1],&req["manifest"],&req["keys"])?);return Ok(json!({"opened":true}))}
 if op=="journal_close"{if journal.take().is_none(){return Err("not open".into())}return Ok(json!({"closed":true}))}
 if op.starts_with("journal_"){return journal.as_ref().ok_or("not open".to_owned())?.call(&req)}
 if op=="completion_audit"{return Ok(completion::call(&req))}
 if op.starts_with("auth_"){return auth::call(&req)}
 if op=="open"{if ledger.is_some(){return Err("already open".into())}let cfg=req.get("spec").filter(|v|!v.is_null()).cloned();ledger=Some(ledger::Ledger::open(&args[1],cfg)?);return Ok(json!({"opened":true}))}
 if op=="close"{if ledger.take().is_none(){return Err("not open".into())}return Ok(json!({"closed":true}))}
 ledger.as_mut().ok_or("not open".to_owned())?.call(&req)})();
 let result=match res {Ok(v)=>json!({"ok":true,"result":v}),Err(e)=>json!({"ok":false,"error":e})};writeln!(out,"{}",result).map_err(|x|x.to_string())?;out.flush().map_err(|x|x.to_string())?;
 }Ok(())
}
fn main(){let args:Vec<String>=std::env::args().collect();if args.get(1).is_some_and(|a|a=="--version"){println!("swarm-native-ledger-research 0.1.0 (private research, not production 1.0.0)");return}
if args.get(1).is_some_and(|a|a=="--help"){println!("Native Swarm Signal research candidate\n  demo --lanes N\n  DB_PATH (JSON-lines operation mode)\n  serve DB MANIFEST_JSON BASE64_KEYS_JSON\n  client MANIFEST_JSON ACTOR_KEY_JSON ACTOR PORT\n  issue/verify --journal DB --manifest MANIFEST --keys KEYS --verifier-key KEY --artifact ART --evidence-dir DIR --certificate FILE [--expected-run ID]");return}
if args.get(1).is_some_and(|a|a=="demo"){let n=if args.len()==2{Some(128)}else if args.len()==4&&args[2]=="--lanes"{args[3].parse::<usize>().ok()}else{None};match n.and_then(|n|demo::run(n).ok()){Some(v)=>{println!("{}",v);return},None=>{eprintln!("Invalid demo arguments");std::process::exit(1)}}}
if args.get(1).is_some_and(|a|a=="client"){if transport::client(&args).is_err(){eprintln!("Transport client failed");std::process::exit(1)}return}if args.get(1).is_some_and(|a|a=="serve"){if transport::serve(&args).is_err(){eprintln!("Transport failed");std::process::exit(1)}return}if args.get(1).is_some_and(|a|a=="issue"||a=="verify"){let ok=cert_cli::run(&args).unwrap_or(false);println!("{}",json!({"status":if ok{"PASS"}else{"BLOCKED"}}));std::process::exit(if ok{0}else{1})}if let Err(e)=run(){eprintln!("{e}");std::process::exit(1)}}
