import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ImageIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.env = dict(os.environ, PYTHONPATH=str(ROOT))

    def cli(self, *args):
        r = subprocess.run([sys.executable, '-c', 'from FATtools.scripts.main import main; main()', *map(str,args)], cwd=self.d, env=self.env, capture_output=True)
        self.assertEqual(r.returncode,0,r.stdout.decode(errors="replace")+r.stderr.decode(errors="replace"))
        return r

    def image(self, name, exfat=False):
        p = self.d / name
        with p.open('wb') as f: f.truncate(128*1024*1024)
        cmd = ['mkfs.exfat', str(p)] if exfat else ['mkfs.fat','-F','32','-s','1',str(p)]
        subprocess.run(cmd, check=True, capture_output=True)
        return p

    def check(self, p, exfat=False):
        r = subprocess.run(['fsck.exfat' if exfat else 'fsck.fat','-n',str(p)], capture_output=True, text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)

    def corpus(self):
        for i in range(20): (self.d / ('F%02d.BIN'%i)).write_bytes(bytes([i])*1048576)

    def digest(self,p): return hashlib.sha256(p.read_bytes()).digest()

    def test_fat32_copy(self):
        self.copy_case(False)

    @unittest.skipUnless(shutil.which('mkfs.exfat') and shutil.which('fsck.exfat'),'exfatprogs required')
    def test_exfat_copy(self):
        self.copy_case(True)

    def copy_case(self, exfat):
        self.corpus()
        src=self.image('source.img',exfat); dst=self.image('target.img',exfat)
        self.cli('cp','F*.BIN',src)
        self.check(src,exfat)
        before=self.digest(src)
        self.cli('cp',str(src)+'/*',dst)
        self.check(dst,exfat)
        self.assertEqual(before,self.digest(src))
        out=self.d/'out'; out.mkdir()
        self.cli('cp',str(dst)+'/*',out)
        self.assertEqual(sorted(p.name for p in out.iterdir()),sorted(p.name for p in self.d.glob('F*.BIN')))
        for p in out.iterdir(): self.assertEqual(self.digest(p),self.digest(self.d/p.name))

    def test_fat32_original_fragmented_source(self):
        source = Path(os.environ.get("FATTOOLS_FRAGMENTED_FIXTURE", "/nonexistent"))
        if not source.is_file(): self.skipTest("optional original fragmented fixture")
        dst = self.image("target.img")
        before = self.digest(source)
        self.cli("cp", str(source)+"/*", dst)
        self.check(dst)
        self.assertEqual(before, self.digest(source))
        out = self.d / "out"; out.mkdir()
        self.cli("cp", str(dst)+"/*", out)
        expected = source.parent / "expected.sha256"
        for line in expected.read_text().splitlines():
            digest, name = line.split(None, 1)
            self.assertEqual(self.digest(out/name).hex(), digest)

    def test_fat32_padded_fat_mirror(self):
        src = self.d / 'large.img'
        with src.open('wb') as f: f.truncate(1024**3)
        subprocess.run(['mkfs.fat','-F','32',str(src)],check=True,capture_output=True)
        self.corpus()
        self.cli('cp','F*.BIN',src)
        self.check(src)

    def test_fat32_multiple_rm(self):
        self.corpus(); src=self.image('source.img')
        self.cli('cp','F*.BIN',src)
        self.cli('rm',str(src)+'/F?0.BIN',str(src)+'/F?2.BIN',str(src)+'/F?4.BIN')
        (self.d/'BIG.BIN').write_bytes(b'Z'*(100*1024*1024))
        self.cli('cp','BIG.BIN',src)
        self.check(src)
        out=self.d/'out'; out.mkdir(); self.cli('cp',str(src)+'/*',out)
        expected={'BIG.BIN'}|{'F%02d.BIN'%i for i in range(20) if i%10 not in (0,2,4)}
        self.assertEqual(set(p.name for p in out.iterdir()),expected)
        for p in out.iterdir(): self.assertEqual(self.digest(p),self.digest(self.d/p.name))
