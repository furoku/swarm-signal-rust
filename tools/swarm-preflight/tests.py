import hashlib,json,os,pathlib,shutil,subprocess,sys,tempfile,unittest
HERE=pathlib.Path(__file__).resolve().parent
BIN=HERE/'target/release/swarm-preflight'
RELEASE=pathlib.Path(os.environ.get('SS_RELEASE',HERE.parents[1]/'skills/swarm-signal/scripts')).resolve()
class Tests(unittest.TestCase):
    def run_cli(self,*args,release=RELEASE,rc=0):
        x=subprocess.run([str(BIN),'--release-scripts',str(release),*args],capture_output=True,text=True,timeout=100)
        self.assertEqual(x.returncode,rc,x.stdout+x.stderr)
        return json.loads(x.stdout)
    def test_default_unknown_not_zero(self):
        x=self.run_cli();self.assertEqual(x['release'],'exact_scripts_verified')
        self.assertIsNone(x['unreceived']);self.assertIsNone(x['receipts']);self.assertIsNone(x['authenticated_remote_host']);self.assertIsNone(x['certificate']);self.assertIsNone(x['actual_authenticated_slots']);self.assertEqual(x['source_profile'],'integrated_candidate');self.assertEqual(x['source_files'],149);self.assertFalse(x['native_execution_verified']);self.assertEqual(x['self_test_path'],'python_default_only')
    def test_declared_capacity(self):
        x=self.run_cli('--requested','100','--observed-slots','20',rc=1);self.assertEqual(x['capacity'],'declared_insufficient')
        x=self.run_cli('--requested','50','--observed-slots','100');self.assertEqual(x['capacity'],'declared_sufficient');self.assertIsNone(x['authenticated_remote_host'])
    def test_credential_missing_and_never_print_env(self):
        os.environ['OPENAI_API_KEY']='CANARY_NEVER_OUTPUT'
        x=self.run_cli('--credential-status','missing',rc=1);self.assertNotIn('CANARY',str(x))
    def test_missing_python(self):
        self.assertEqual(self.run_cli('--python','/definitely-missing-python',rc=1)['python'],'unavailable_or_failed')
    def test_mismatch(self):
        with tempfile.TemporaryDirectory() as t:
            dest=pathlib.Path(t);shutil.copytree(RELEASE,dest/'r',ignore=shutil.ignore_patterns('__pycache__'))
            p=dest/'r'/'auth_gate.py';p.write_text(p.read_text()+'\n#changed\n')
            self.assertEqual(self.run_cli(release=dest/'r',rc=1)['release'],'missing_or_mismatch')
    def fake_interpreter(self,folder,digest,count,reported_tests):
        # Trusted explicit interpreter is a prerequisite, but inconsistent
        # source/build metadata or test count must fail closed.
        path=pathlib.Path(folder)/'fake-python'
        path.write_text('#!/bin/sh\ncase "$7" in\ncheck) printf "%s\\n" "not_built '+digest+' '+str(count)+'";;\nselftest) printf "%s\\n" "'+str(reported_tests)+'";;\nesac\n')
        path.chmod(0o700);return str(path)
    def test_manifest_hash_and_count_mismatch(self):
        expected='606b426253fb7d464d6cc0de9af07c8084d2cdc185b7a7a00dc62d56bab3fca0'
        with tempfile.TemporaryDirectory() as t:
            for digest,count in [('0'*64,149),(expected,148)]:
                fake=self.fake_interpreter(t,digest,count,56)
                x=self.run_cli('--python',fake,rc=1)
                self.assertEqual(x['release'],'pinned_manifest_mismatch')
                self.assertEqual(x['native_route'],'unknown')
    def test_false_self_test_count_blocked(self):
        expected='606b426253fb7d464d6cc0de9af07c8084d2cdc185b7a7a00dc62d56bab3fca0'
        with tempfile.TemporaryDirectory() as t:
            for count in [1,55,57]:
                fake=self.fake_interpreter(t,expected,149,count)
                x=self.run_cli('--python',fake,'--self-test',rc=1)
                self.assertEqual(x['release'],'exact_scripts_verified')
                self.assertEqual(x['self_test'],'blocked');self.assertIsNone(x['self_test_count'])
    def test_extra_python_rejected_but_pyc_ignored(self):
        with tempfile.TemporaryDirectory() as t:
            dest=pathlib.Path(t)/'r';shutil.copytree(RELEASE,dest,ignore=shutil.ignore_patterns('__pycache__'))
            (dest/'extra.pyc').write_bytes(b'not a source')
            self.assertEqual(self.run_cli(release=dest)['release'],'exact_scripts_verified')
            (dest/'extra.py').write_text('print("unexpected")')
            self.assertEqual(self.run_cli(release=dest,rc=1)['release'],'missing_or_mismatch')
    def test_native_status_only_and_source_mismatch(self):
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t);scripts=root/'skills/swarm-signal/scripts'
            shutil.copytree(RELEASE,scripts,ignore=shutil.ignore_patterns('__pycache__'))
            native=root/'tools/native-route'
            src=RELEASE.parents[2]/'tools/native-route'
            for name in ('build.sh','src/have_cache.rs','src/route.rs','src/route_ffi.rs'):
                dst=native/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src/name,dst)
            self.assertEqual(self.run_cli(release=scripts)['native_route'],'not_built')
            (native/'build').mkdir();(native/'build/manifest.json').write_text('{"abi_version": 1}')
            x=self.run_cli(release=scripts);self.assertEqual(x['native_route'],'manifest_or_artifact_mismatch');self.assertFalse(x['native_execution_verified'])
            (native/'src/route.rs').write_text('different')
            self.assertEqual(self.run_cli(release=scripts)['native_route'],'source_missing_or_mismatch')
    def test_adjacent_default(self):
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t);scripts=root/'skills/swarm-signal/scripts'
            shutil.copytree(RELEASE,scripts,ignore=shutil.ignore_patterns('__pycache__'))
            dest=root/'tools/swarm-preflight/target/release/swarm-preflight';dest.parent.mkdir(parents=True)
            shutil.copy2(BIN,dest)
            x=subprocess.run([str(dest)],capture_output=True,text=True,timeout=100)
            self.assertEqual(x.returncode,0,x.stdout+x.stderr)
            self.assertEqual(json.loads(x.stdout)['release'],'exact_scripts_verified')
    def test_real_route_and_warning(self):
        sys.path.insert(0,str(RELEASE));from route_ledger import RoutedReceiptLedger
        with tempfile.TemporaryDirectory() as t:
            path=pathlib.Path(t)/'r.db'
            spec=dict(workers=['a','b'],verifiers=['v'],profiles={'a':dict(topics=['t'],tags=['x']),'b':dict(topics=['t'],tags=['x'])})
            r=RoutedReceiptLedger(path,spec)
            r.hypothesis('a',1,'independent A');r.hypothesis('b',1,'independent B')
            args=('--ledger',str(path),'--worker','b')
            zero=self.run_cli(*args);self.assertEqual(zero['unreceived'],0);self.assertFalse(zero['warning'])
            r.offer('a',2,'f','t','SECRET_CLAIM','proof',hashlib.sha256(b'new').hexdigest(),tags=['other'],priority='warning')
            x=self.run_cli(*args);self.assertTrue(x['ready']);self.assertTrue(x['warning']);self.assertEqual(x['unreceived'],1);self.assertNotIn('SECRET_CLAIM',str(x))
            r.pull('b',2)
            x=self.run_cli(*args);self.assertFalse(x['ready']);self.assertEqual(x['receipts'],1);self.assertEqual(x['unreceived'],0)
            r.close()
            before=path.read_bytes()
            self.run_cli(*args)
            self.assertEqual(before,path.read_bytes())
    def test_no_missing_db_created(self):
        with tempfile.TemporaryDirectory() as t:
            path=pathlib.Path(t)/'missing'
            x=self.run_cli('--ledger',str(path),'--worker','b',rc=1);self.assertIsNone(x['unreceived']);self.assertFalse(path.exists())
    def test_selftest(self):
        x=self.run_cli('--self-test');self.assertEqual(x['self_test'],'pass');self.assertEqual(x['self_test_count'],56)
if __name__=='__main__': unittest.main()
