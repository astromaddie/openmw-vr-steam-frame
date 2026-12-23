"""Build shim/no_trace_marker.c and load it into a small program that opens files."""
from pathlib import Path
import os
import platform
import shutil
import subprocess
import tempfile
import unittest

SHIM = Path(__file__).parents[1] / 'shim/no_trace_marker.c'
OPENER = r'''
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
int main(int argc, char **argv)
{
    int create = !strcmp(argv[2], "create");
    int flags = create ? O_WRONLY | O_CREAT | O_EXCL : !strcmp(argv[2], "write") ? O_WRONLY : O_RDONLY;
    int fd;
    if (!strcmp(argv[1], "openat"))
        fd = create ? openat(AT_FDCWD, argv[3], flags, 0640) : openat(AT_FDCWD, argv[3], flags);
    else
        fd = create ? open(argv[3], flags, 0640) : open(argv[3], flags);
    printf(fd < 0 ? "refused %d" : "opened", errno);
    return 0;
}
'''


@unittest.skipUnless(platform.system() == 'Linux' and shutil.which('cc'), 'needs Linux and a C compiler')
class ShimTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.shim = cls.root / 'shim.so'
        subprocess.run(['cc', '-O2', '-fPIC', '-shared', '-Wall', '-Wextra', '-Werror', '-o', cls.shim, SHIM], check=True)
        source = cls.root / 'opener.c'
        source.write_text(OPENER)
        subprocess.run(['cc', '-O0', '-o', cls.root / 'plain', source], check=True)
        # A fortified 64-bit build goes through open64 and __open64_2 instead.
        subprocess.run(['cc', '-O2', '-D_FILE_OFFSET_BITS=64', '-U_FORTIFY_SOURCE', '-D_FORTIFY_SOURCE=2', '-o',
                        cls.root / 'fortified', source], check=True)
        for name in ('trace_marker', 'trace_marker_raw', 'my_trace_marker'):
            (cls.root / name).write_text('data')

    def run_opener(self, program, call, mode, path, shim=True):
        env = {**os.environ, **({'LD_PRELOAD': str(self.shim)} if shim else {})}
        return subprocess.check_output([self.root / program, call, mode, path], env=env, text=True)

    def test_only_the_trace_marker_is_refused(self):
        for program in ('plain', 'fortified'):
            for call in ('open', 'openat'):
                with self.subTest(program=program, call=call):
                    marker = self.root / 'trace_marker'
                    self.assertEqual(self.run_opener(program, call, 'write', marker), 'refused 13')
                    self.assertEqual(self.run_opener(program, call, 'write', marker, shim=False), 'opened')
                    for name in ('trace_marker_raw', 'my_trace_marker'):
                        self.assertEqual(self.run_opener(program, call, 'write', self.root / name), 'opened')
                    self.assertEqual(self.run_opener(program, call, 'read', self.root / 'missing'), 'refused 2')
                    created = self.root / (program + call)
                    self.assertEqual(self.run_opener(program, call, 'create', created), 'opened')
                    umask = os.umask(0)
                    os.umask(umask)
                    self.assertEqual(created.stat().st_mode & 0o777, 0o640 & ~umask)


if __name__ == '__main__':
    unittest.main()
