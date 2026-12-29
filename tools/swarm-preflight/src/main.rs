use std::{
    env, io::Read, path::PathBuf, process::{Command, ExitStatus, Stdio},
    thread, time::{Duration, Instant},
};
const BRIDGE: &str = include_str!("../bridge.py");
const MANIFEST: &str = include_str!("../integrated-scripts.sha256");
const NATIVE_MANIFEST: &str = include_str!("../native-source.sha256");
const MANIFEST_SHA256: &str = "606b426253fb7d464d6cc0de9af07c8084d2cdc185b7a7a00dc62d56bab3fca0";
const SOURCE_COUNT: usize = 149;
const SELF_TEST_COUNT: u32 = 56;
fn child(python: &str, root: &str, mode: &str, args: &[&str], timeout: u64) -> Result<(ExitStatus, String), ()> {
    let mut c = Command::new(python)
        .env_clear().env("PATH", "/usr/bin:/bin")
        .args(["-I", "-B", "-c", BRIDGE, root, MANIFEST, mode, NATIVE_MANIFEST])
        .args(args).stdin(Stdio::null()).stderr(Stdio::null()).stdout(Stdio::piped())
        .spawn().map_err(|_| ())?;
    let pipe = c.stdout.take().ok_or(())?;
    let reader = thread::spawn(move || {
        let mut b = Vec::new(); pipe.take(4097).read_to_end(&mut b).ok()?;
        if b.len() > 4096 { return None; } String::from_utf8(b).ok()
    });
    let start = Instant::now();
    let status = loop {
        match c.try_wait() {
            Ok(Some(s)) => break s,
            Ok(None) if start.elapsed() < Duration::from_secs(timeout) => thread::sleep(Duration::from_millis(10)),
            _ => { let _ = c.kill(); let _ = c.wait(); return Err(()); }
        }
    };
    let output = reader.join().map_err(|_| ())?.ok_or(())?;
    Ok((status, output))
}
fn usage() -> ! {
    eprintln!("Usage: swarm-preflight [--scripts PATH | --release-scripts PATH] [--python ABS_PATH] [--self-test] [--ledger PATH --worker ID] [--requested 4..100] [--observed-slots N] [--credential-status unknown|present|missing]");
    std::process::exit(2)
}
fn adjacent_scripts() -> Option<PathBuf> {
    // Only the documented installed Cargo target layout; arbitrary relocated
    // binaries must be given --scripts explicitly.
    let exe=env::current_exe().ok()?;
    let release=exe.parent()?; let target=release.parent()?; let tool=target.parent()?;
    let tools=tool.parent()?; let root=tools.parent()?;
    if release.file_name()?.to_str()? != "release" || target.file_name()?.to_str()? != "target"
        || tool.file_name()?.to_str()? != "swarm-preflight" || tools.file_name()?.to_str()? != "tools" { return None; }
    Some(root.join("skills/swarm-signal/scripts"))
}
fn native_enum(s:&str)->&'static str{
    match s.trim(){
        "unsupported_platform"=>"unsupported_platform",
        "source_missing_or_mismatch"=>"source_missing_or_mismatch",
        "not_built"=>"not_built",
        "manifest_or_artifact_mismatch"=>"manifest_or_artifact_mismatch",
        "local_hashes_match_unloaded"=>"local_hashes_match_unloaded",
        _=>"unknown"
    }
}
fn main() {
    let args:Vec<String>=env::args().skip(1).collect(); let mut root=None;
    let mut python="python3".to_owned(); let mut selftest=false; let mut ledger=None; let mut worker=None;
    let mut requested=4u32; let mut slots=None; let mut credential="unknown".to_owned();
    let mut seen=std::collections::BTreeSet::new(); let mut i=0;
    while i<args.len(){
        let k=args[i].as_str(); if !seen.insert(k){usage()}
        if k=="--self-test"{selftest=true;i+=1;continue}
        if i+1>=args.len(){usage()} let v=args[i+1].clone();
        match k {
            "--scripts" | "--release-scripts"=>{if root.is_some(){usage()} root=Some(PathBuf::from(v));},
            "--python"=>{if !PathBuf::from(&v).is_absolute(){usage()} python=v},
            "--ledger"=>ledger=Some(v), "--worker"=>worker=Some(v),
            "--requested"=>requested=v.parse().unwrap_or_else(|_|usage()),
            "--observed-slots"=>slots=Some(v.parse::<u32>().unwrap_or_else(|_|usage())),
            "--credential-status"=>{if !["unknown","present","missing"].contains(&v.as_str()){usage()}credential=v},
            _=>usage()
        } i+=2;
    }
    if !(4..=100).contains(&requested)||ledger.is_some()!=worker.is_some(){usage()}
    let root=root.or_else(adjacent_scripts).unwrap_or_else(||usage());
    let root=match std::fs::canonicalize(root){Ok(v)=>v,Err(_)=>PathBuf::from("/nonexistent")};
    let root=root.to_str().unwrap_or_else(||usage());
    let baseline=child(&python,root,"check",&[],10);
    let (release,version,native)=match baseline {
        Ok((s,o)) if s.success()=>{
            let fields:Vec<_>=o.split_whitespace().collect();
            if fields.len()==3 && fields[1]==MANIFEST_SHA256 && fields[2].parse::<usize>()==Ok(SOURCE_COUNT)
                && native_enum(fields[0])!="unknown" {
                ("exact_scripts_verified","compatible",native_enum(fields[0]))
            } else {("pinned_manifest_mismatch","compatible","unknown")}
        },
        Ok((s,_)) if s.code()==Some(10)=>("unknown","unsupported","unknown"),
        Ok((s,_)) if s.code()==Some(11)=>("missing_or_mismatch","compatible","unknown"),
        _=>("unknown","unavailable_or_failed","unknown")
    };
    let verified=release=="exact_scripts_verified";
    let mut test_state="not_requested";let mut count="null".to_owned();let mut route="unknown";
    let mut cursor="null".to_owned();let mut ready="null";let mut warning="null";
    let mut unreceived="null".to_owned();let mut receipts="null".to_owned();
    if selftest {
        test_state="blocked";
        if verified {if let Ok((s,o))=child(&python,root,"selftest",&[],90){
            if s.success(){if let Ok(n)=o.trim().parse::<u32>(){if n==SELF_TEST_COUNT{test_state="pass";count=n.to_string()}}}
        }}
    }
    if let (Some(db),Some(w))=(ledger,worker){
        route="blocked";
        if verified {if let Ok((s,o))=child(&python,root,"route",&[&db,&w],15){
            if s.success(){
                let a:Vec<_>=o.split_whitespace().collect();
                if a.len()==5 {if let (Ok(c),Ok(u),Ok(r))=(a[0].parse::<u64>(),a[3].parse::<u64>(),a[4].parse::<u64>()){
                    if ["0","1"].contains(&a[1])&&["0","1"].contains(&a[2]){
                        route="local_observed";cursor=c.to_string();ready=if a[1]=="1"{"true"}else{"false"};
                        warning=if a[2]=="1"{"true"}else{"false"};unreceived=u.to_string();receipts=r.to_string()
                    }
                }}
            }
        }}
    }
    let slots_json=slots.map(|x|x.to_string()).unwrap_or("null".to_owned());
    let capacity=match slots {Some(x) if x>=requested=>"declared_sufficient",Some(_)=>"declared_insufficient",None=>"unknown"};
    let status=if !verified||test_state=="blocked"||route=="blocked"||credential=="missing"||capacity=="declared_insufficient"{"BLOCKED"}else{"LOCAL_DIAGNOSIS_ONLY"};
    println!("{{\"status\":\"{status}\",\"python\":\"{version}\",\"release\":\"{release}\",\"source_profile\":\"integrated_candidate\",\"source_manifest_sha256\":\"{MANIFEST_SHA256}\",\"source_files\":{SOURCE_COUNT},\"native_route\":\"{native}\",\"native_execution_verified\":false,\"self_test\":\"{test_state}\",\"self_test_count\":{count},\"self_test_path\":\"python_default_only\",\"requested_workers\":{requested},\"declared_observed_slots\":{slots_json},\"capacity\":\"{capacity}\",\"credential_declaration\":\"{credential}\",\"route\":\"{route}\",\"cursor\":{cursor},\"ready\":{ready},\"warning\":{warning},\"unreceived\":{unreceived},\"receipts\":{receipts},\"authenticated_remote_host\":null,\"actual_authenticated_slots\":null,\"certificate\":null,\"external_network_probed\":false}}");
    if status=="BLOCKED"{std::process::exit(1)}
}

