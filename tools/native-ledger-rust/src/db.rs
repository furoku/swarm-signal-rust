use std::cell::RefCell;
use std::collections::HashMap;
use std::ffi::{CStr,CString,c_void,c_char,c_int};
pub type R<T> = Result<T,String>;
#[cfg_attr(target_os="linux",link(name="libsqlite3.so.0",kind="dylib",modifiers="+verbatim"))]
#[cfg_attr(target_os="macos",link(name="sqlite3"))]
extern "C" {
 fn sqlite3_open_v2(path:*const c_char,db:*mut *mut c_void,flags:c_int,vfs:*const c_char)->i32;
 fn sqlite3_close(db:*mut c_void)->i32;
 fn sqlite3_exec(db:*mut c_void,q:*const c_char,cb:Option<unsafe extern "C" fn(*mut c_void,c_int,*mut *mut c_char,*mut *mut c_char)->i32>,arg:*mut c_void,err:*mut *mut c_char)->i32;
 fn sqlite3_free(ptr:*mut c_void);
 fn sqlite3_prepare_v2(db:*mut c_void,q:*const c_char,n:c_int,stmt:*mut *mut c_void,tail:*mut *const c_char)->i32;
 fn sqlite3_step(stmt:*mut c_void)->i32;
 fn sqlite3_reset(stmt:*mut c_void)->i32;
 fn sqlite3_clear_bindings(stmt:*mut c_void)->i32;
 fn sqlite3_finalize(stmt:*mut c_void)->i32;
 fn sqlite3_bind_int64(stmt:*mut c_void,index:c_int,value:i64)->i32;
 fn sqlite3_bind_text(stmt:*mut c_void,index:c_int,value:*const c_char,n:c_int,destruct:Option<unsafe extern "C" fn(*mut c_void)>)->i32;
 fn sqlite3_column_count(stmt:*mut c_void)->i32;
 fn sqlite3_column_text(stmt:*mut c_void,col:c_int)->*const u8;
 fn sqlite3_column_bytes(stmt:*mut c_void,col:c_int)->i32;
 fn sqlite3_errmsg(db:*mut c_void)->*const c_char;
 fn sqlite3_busy_timeout(db:*mut c_void,ms:c_int)->i32;
 fn sqlite3_last_insert_rowid(db:*mut c_void)->i64;
}
pub struct Db(*mut c_void,RefCell<HashMap<String,*mut c_void>>);
#[derive(Clone,Copy)]
pub(crate) enum Param<'a>{Int(i64),Text(&'a str)}
unsafe extern "C" fn collect(arg:*mut c_void,n:c_int,v:*mut *mut c_char,_:*mut *mut c_char)->i32 {
 let out=&mut*(arg as *mut Vec<Vec<String>>);let mut row=vec![];
 for i in 0..n as usize {let p=*v.add(i);if p.is_null(){return 1} match CStr::from_ptr(p).to_str(){Ok(s)=>row.push(s.to_owned()),Err(_)=>return 1}}
 out.push(row);0
}
pub fn quote(s:&str)->String{format!("'{}'",s.replace('\'',"''"))}
impl Db {
 pub fn open(path:&str)->R<Self>{let p=CString::new(path).map_err(|_|"invalid path".to_owned())?;let mut d=std::ptr::null_mut();let rc=unsafe{sqlite3_open_v2(p.as_ptr(),&mut d,6,std::ptr::null())};if rc!=0{if !d.is_null(){unsafe{sqlite3_close(d);}}return Err(format!("open {rc}"))}let db=Self(d,RefCell::new(HashMap::new()));db.run("PRAGMA busy_timeout=5000")?;if db.query("PRAGMA journal_mode=WAL")?[0][0]!="wal"{return Err("WAL unavailable".into())}db.run("PRAGMA synchronous=FULL")?;Ok(db)}
 pub fn query(&self,q:&str)->R<Vec<Vec<String>>>{let q=CString::new(q).map_err(|_|"invalid SQL".to_owned())?;let mut rows:Vec<Vec<String>>=vec![];let mut err=std::ptr::null_mut();let rc=unsafe{sqlite3_exec(self.0,q.as_ptr(),Some(collect),&mut rows as *mut _ as *mut c_void,&mut err)};if rc!=0{let msg=if err.is_null(){format!("sqlite {rc}")}else{let m=unsafe{CStr::from_ptr(err).to_string_lossy().into_owned()};unsafe{sqlite3_free(err as *mut c_void)};m};return Err(msg)}Ok(rows)}
 pub(crate) fn prepared(&self,q:&str,params:&[Param])->R<Vec<Vec<String>>>{
  let mut cache=self.1.borrow_mut();
  let st=if let Some(&st)=cache.get(q){st}else{
    let sql=CString::new(q).map_err(|_|"invalid SQL".to_owned())?;let mut st=std::ptr::null_mut();
    let rc=unsafe{sqlite3_prepare_v2(self.0,sql.as_ptr(),-1,&mut st,std::ptr::null_mut())};if rc!=0||st.is_null(){return Err(self.error())}
    cache.insert(q.to_owned(),st);st
  };
  let result=(||->R<Vec<Vec<String>>>{
   for (i,v) in params.iter().enumerate(){let index=i32::try_from(i+1).map_err(|_|"parameter count".to_owned())?;
    let rc=match v{Param::Int(n)=>unsafe{sqlite3_bind_int64(st,index,*n)},Param::Text(s)=>{let len=i32::try_from(s.len()).map_err(|_|"text too long".to_owned())?;unsafe{sqlite3_bind_text(st,index,s.as_ptr().cast(),len,None)}}};
    if rc!=0{return Err(self.error())}
   }
   let mut rows=vec![];
   loop{match unsafe{sqlite3_step(st)}{101=>return Ok(rows),100=>{
    let mut row=vec![];for i in 0..unsafe{sqlite3_column_count(st)}{let p=unsafe{sqlite3_column_text(st,i)};let n=unsafe{sqlite3_column_bytes(st,i)};if p.is_null()||n<0{return Err("null column".into())}
     let bytes=unsafe{std::slice::from_raw_parts(p,n as usize)};row.push(std::str::from_utf8(bytes).map_err(|_|"invalid UTF-8".to_owned())?.to_owned());
    }rows.push(row)
   },_=>return Err(self.error())}}
  })();
  // Reset and clear SQLITE_STATIC bindings before their Rust borrows expire.
  unsafe{sqlite3_reset(st);sqlite3_clear_bindings(st);}result
 }
 fn error(&self)->String{unsafe{CStr::from_ptr(sqlite3_errmsg(self.0)).to_string_lossy().into_owned()}}
 pub fn run(&self,q:&str)->R<()>{if matches!(q,"BEGIN IMMEDIATE"|"COMMIT"|"ROLLBACK"){self.prepared(q,&[]).map(|_|())}else{self.query(q).map(|_|())}}
 pub fn set_busy_timeout(&self,ms:i32)->R<()>{if unsafe{sqlite3_busy_timeout(self.0,ms)}==0{Ok(())}else{Err(self.error())}}
 pub fn journal(&self,table:&str,wire:&str)->R<usize>{if !["receipt_journal","route_journal"].contains(&table){return Err("invalid table".into())}self.prepared(&format!("INSERT INTO {table}(wire) VALUES(?)"),&[Param::Text(wire)])?;usize::try_from(unsafe{sqlite3_last_insert_rowid(self.0)}).map_err(|_|"invalid cursor".into())}
 pub fn rows(&self,table:&str,from:usize,limit:Option<usize>)->R<Vec<Vec<String>>>{if !["receipt_journal","route_journal"].contains(&table){return Err("invalid table".into())}let from=i64::try_from(from).map_err(|_|"invalid cursor".to_owned())?;let q=format!("SELECT cursor,wire FROM {table} WHERE cursor>? ORDER BY cursor LIMIT ?");let limit=limit.map(i64::try_from).transpose().map_err(|_|"invalid limit".to_owned())?.unwrap_or(-1);self.prepared(&q,&[Param::Int(from),Param::Int(limit)])}
}
impl Drop for Db{fn drop(&mut self){unsafe{for (_,st) in self.1.get_mut().drain(){sqlite3_finalize(st);}sqlite3_close(self.0);}}}
