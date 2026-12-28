// Validate that JSON objects have no duplicate decoded keys before parsing.
use crate::db::R;
use serde_json::Value;
use std::collections::HashSet;
struct Scan<'a>{b:&'a[u8],p:usize}
impl Scan<'_>{
 fn ws(&mut self){while self.p<self.b.len()&&matches!(self.b[self.p],b' '|b'\r'|b'\n'|b'\t'){self.p+=1}}
 fn get(&mut self,c:u8)->R<()>{self.ws();if self.b.get(self.p)==Some(&c){self.p+=1;Ok(())}else{Err("Invalid JSON".into())}}
 fn string(&mut self)->R<String>{self.ws();let start=self.p;self.get(b'"')?;
  while self.p<self.b.len(){let c=self.b[self.p];self.p+=1;if c==b'\\'{if self.p>=self.b.len(){return Err("Invalid escape".into())}self.p+=1;}
  else if c==b'"'{return serde_json::from_slice(&self.b[start..self.p]).map_err(|_|"Invalid JSON string".into())}}
  Err("Unclosed JSON string".into())
 }
 fn value(&mut self,d:usize)->R<()>{if d>64{return Err("JSON depth exceeds limit".into())}self.ws();match self.b.get(self.p).copied(){
 Some(b'{')=>{self.p+=1;let mut seen=HashSet::new();self.ws();if self.b.get(self.p)==Some(&b'}'){self.p+=1;return Ok(())}loop{let k=self.string()?;if !seen.insert(k){return Err("Duplicate JSON key".into())}self.get(b':')?;self.value(d+1)?;self.ws();match self.b.get(self.p){Some(b',')=>self.p+=1,Some(b'}')=>{self.p+=1;break},_=>return Err("Invalid JSON object".into())}}Ok(())},
 Some(b'[')=>{self.p+=1;self.ws();if self.b.get(self.p)==Some(&b']'){self.p+=1;return Ok(())}loop{self.value(d+1)?;self.ws();match self.b.get(self.p){Some(b',')=>self.p+=1,Some(b']')=>{self.p+=1;break},_=>return Err("Invalid JSON array".into())}}Ok(())},
 Some(b'"')=>{self.string()?;Ok(())},
 Some(_)=>{let start=self.p;while self.p<self.b.len()&&!matches!(self.b[self.p],b','|b']'|b'}'|b' '|b'\t'|b'\r'|b'\n'){self.p+=1}if self.p==start{return Err("Invalid scalar".into())}let _:Value=serde_json::from_slice(&self.b[start..self.p]).map_err(|_|"Invalid scalar".to_owned())?;Ok(())},
 None=>Err("Missing JSON value".into())
 }}
}
pub fn parse(bytes:&[u8])->R<Value>{let mut s=Scan{b:bytes,p:0};s.value(0)?;s.ws();if s.p!=bytes.len(){return Err("Trailing JSON".into())}serde_json::from_slice(bytes).map_err(|_|"Invalid JSON".into())}
