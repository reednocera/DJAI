"""Validate the frozen app, including its embedded decoder, before archiving it."""
from pathlib import Path
import subprocess
import sys


def main():
    if sys.platform != 'darwin':
        raise SystemExit('Bundle validation requires macOS.')
    app = Path(sys.argv[1]).resolve()
    executable = app / 'Contents' / 'MacOS' / 'DJAI'
    if not executable.is_file():
        raise SystemExit(f'Missing application executable: {executable}')
    # Do not allow Homebrew or the build venv to mask missing bundled tools.
    import os
    environment = dict(os.environ)
    environment['PATH'] = '/usr/bin:/bin:/usr/sbin:/sbin'
    subprocess.run([str(executable), '--smoke-test'], env=environment, check=True, timeout=90)
    print('Frozen application service, assets and audio decoder passed validation.')


if __name__ == '__main__':
    main()
