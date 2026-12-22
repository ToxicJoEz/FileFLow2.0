"""Build the FileFlow installer (FileFlow-Setup-<version>.exe).

Run on Windows with Python 3.11 (64-bit), Node.js and internet access:
    build_scripts\\build_installer.bat
The installer contains everything the app needs, so the PC it is installed on needs nothing else:
  * FileFlow.exe (PyInstaller one-folder build) with the web UI,
  * semantic search: its own portable Python 3.11, ONNX Runtime and the e5 model,
  * Microsoft's WebView2 setup, run only on PCs that do not have it yet (rare on Windows 10/11).

Steps: build UI -> clean build venv -> PyInstaller -> portable semantic runtime -> model files ->
smoke tests -> Inno Setup. Downloads are cached in build/installer/downloads.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
SEMANTIC = ROOT / 'fileflow-semantic'
WORK = APP / 'build' / 'installer'
DOWNLOADS = WORK / 'downloads'
OUTPUT = APP / 'installer'
VERSION = os.environ.get('FILEFLOW_VERSION') or time.strftime('2.0.%Y%m%d')

PYTHON_EMBED = 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip'
WEBVIEW2_SETUP = 'https://go.microsoft.com/fwlink/p/?LinkId=2124703'
# What the semantic worker needs from the model folder (the int8 and torch models are not shipped).
MODEL_FILES = ['onnx/model.onnx', 'tokenizer.json', 'config.json', 'special_tokens_map.json', 'tokenizer_config.json']
WORKER_FILES = ['worker.py', 'embedder.py', 'passage_utils.py']


def step(text):
    print(f'\n=== {text}', flush=True)


LOG = APP / 'build_scripts' / 'build_installer.log'


class _Tee:
    """Sends everything printed to the console and to build_installer.log (plain UTF-8)."""
    def __init__(self, stream, log):
        self.stream, self.log = stream, log

    def write(self, text):
        self.stream.write(text); self.log.write(text); self.log.flush()
        return len(text)

    def flush(self):
        self.stream.flush(); self.log.flush()


def run(command, stdout=None, **kwargs):
    print('  >', ' '.join(str(c) for c in command), flush=True)
    if stdout is subprocess.DEVNULL:
        subprocess.run([str(c) for c in command], check=True, stdout=stdout, **kwargs)
        return
    # Pass the tool's output through print() so it reaches the log as well.
    process = subprocess.Popen([str(c) for c in command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding='utf-8', errors='replace', **kwargs)
    for line in process.stdout:
        print(line, end='', flush=True)
    if process.wait():
        raise SystemExit(f'Step failed (exit code {process.returncode}): {" ".join(str(c) for c in command)}')


def download(url, name, min_bytes):
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    target = DOWNLOADS / name
    if target.is_file() and target.stat().st_size >= min_bytes:
        return target
    print(f'  downloading {name} ...', flush=True)
    request = urllib.request.Request(url, headers={'User-Agent': 'FileFlow-build'})
    with urllib.request.urlopen(request, timeout=120) as response, open(target.with_suffix('.part'), 'wb') as out:
        shutil.copyfileobj(response, out)
    target.with_suffix('.part').replace(target)
    if target.stat().st_size < min_bytes:
        raise SystemExit(f'{name} looks incomplete ({target.stat().st_size} bytes).')
    return target


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def check_build_python():
    if sys.platform != 'win32':
        raise SystemExit('Build the installer on Windows.')
    if sys.version_info[:2] != (3, 11) or sys.maxsize < 2 ** 32:
        raise SystemExit(f'Use 64-bit Python 3.11 to build (this is {sys.version.split()[0]}). Try: py -3.11 build_installer.py')


def build_ui():
    step('1/7  Building the user interface')
    ui = APP / 'ui'
    npm = shutil.which('npm') or shutil.which('npm.cmd')
    if not npm:
        raise SystemExit('Node.js (npm) is needed to build the interface: https://nodejs.org')
    if not (ui / 'node_modules').is_dir():
        run([npm, 'ci'], cwd=ui)
    run([npm, 'run', 'build'], cwd=ui)
    if not (ui / 'dist' / 'index.html').is_file():
        raise SystemExit('The UI build did not produce ui/dist/index.html.')


def build_venv():
    step('2/7  Preparing a clean build environment')
    venv = WORK / 'venv'
    python = venv / 'Scripts' / 'python.exe'
    if not python.is_file():
        run([sys.executable, '-m', 'venv', venv])
    run([python, '-m', 'ensurepip', '--upgrade'], stdout=subprocess.DEVNULL)
    run([python, '-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', APP / 'requirements.txt'])
    # PyMuPDF (AGPL) was used before pypdfium2; remove it from build environments made back then.
    run([python, '-m', 'pip', 'uninstall', '--disable-pip-version-check', '-y', '-q', 'PyMuPDF', 'PyMuPDFb'])
    return python


def build_app(python):
    step('3/7  Packaging FileFlow.exe')
    dist = WORK / 'dist'
    shutil.rmtree(dist, ignore_errors=True)
    run([python, '-m', 'PyInstaller', '--noconfirm', '--clean', '--distpath', dist, '--workpath', WORK / 'pyinstaller',
         APP / 'build_scripts' / 'FileFlow-onedir.spec'], cwd=APP)
    folder = dist / 'FileFlow'
    if not (folder / 'FileFlow.exe').is_file():
        raise SystemExit('PyInstaller did not produce FileFlow.exe.')
    agpl = [p for p in folder.rglob('*') if p.name.lower().startswith(('pymupdf', 'fitz', 'mupdf'))]
    if agpl:
        raise SystemExit(f'AGPL PyMuPDF files ended up in the build: {agpl[:3]}')
    add_pdf_licenses(python, folder)
    add_cad_licenses(python, folder)
    return folder


# PDF to CAD's libraries (all MIT/BSD/Apache, with GEOS inside shapely under LGPL-2.1 as its own DLL):
# their licence files ship with the app.
CAD_LICENSED = ['ezdxf', 'pdfminer.six', 'shapely', 'opencv-python-headless', 'onnxruntime-directml', 'rapidocr', 'scipy',
                'scikit-image', 'pillow', 'pyclipper', 'omegaconf', 'numpy', 'imageio', 'tifffile', 'networkx', 'lazy_loader',
                'fonttools', 'pyparsing', 'PyYAML', 'colorlog', 'protobuf', 'flatbuffers', 'tqdm']


def add_cad_licenses(python, folder):
    script = ('import importlib.metadata as m, json, sys\n'
              'out = {}\n'
              'for name in json.loads(sys.argv[1]):\n'
              '    try:\n'
              '        d = m.distribution(name)\n'
              '    except m.PackageNotFoundError:\n'
              '        continue\n'
              '    out[name] = [str(d.locate_file(f)) for f in (d.files or [])\n'
              '                 if any(k in f.name.upper() for k in ("LICENSE", "LICENCE", "COPYING", "NOTICE"))\n'
              '                 and f.suffix.lower() not in (".xml", ".py", ".pyc")]\n'
              'print(json.dumps(out))\n')
    found = json.loads(subprocess.run([python, '-c', script, json.dumps(CAD_LICENSED)],
                                      capture_output=True, text=True, check=True).stdout)
    for name in CAD_LICENSED:
        target = folder / 'licenses' / name
        shutil.rmtree(target, ignore_errors=True)
        files = [Path(p) for p in found.get(name, []) if Path(p).is_file()]
        if not files:
            print(f'  warning: no licence file found for {name}; add it to the installer by hand.')
            continue
        target.mkdir(parents=True)
        for path in files:
            shutil.copy2(path, target / path.name)


def add_pdf_licenses(python, folder):
    """PDFium's licences (Apache-2.0, BSD and its parts) must ship with the app."""
    found = subprocess.run([python, '-c', 'import importlib.metadata as m, pathlib; '
                            'print(pathlib.Path(m.distribution("pypdfium2")._path))'],
                           capture_output=True, text=True, check=True).stdout.strip()
    source = Path(found) / 'licenses'
    target = folder / 'licenses' / 'pypdfium2'
    shutil.rmtree(target, ignore_errors=True)
    if source.is_dir():
        shutil.copytree(source, target)
    else:
        print('  warning: pypdfium2 licence files not found; add them to the installer by hand.')
    # pypdf (BSD-3-Clause, used to edit what is already in a PDF) needs its licence too.
    found = subprocess.run([python, '-c', 'import importlib.metadata as m; '
                            'd = m.distribution("pypdf"); '
                            'print(next((str(d.locate_file(f)) for f in (d.files or []) if "LICENSE" in f.name.upper()), ""))'],
                           capture_output=True, text=True).stdout.strip()
    target = folder / 'licenses' / 'pypdf'
    shutil.rmtree(target, ignore_errors=True)
    if found and Path(found).is_file():
        target.mkdir(parents=True)
        shutil.copy2(found, target / 'LICENSE')
    else:
        print('  warning: pypdf licence file not found; add it to the installer by hand.')


def build_semantic(app_folder, build_python):
    step('4/7  Adding semantic search (its own Python and the AI model)')
    component = app_folder / 'components' / 'semantic'
    shutil.rmtree(component, ignore_errors=True)
    runtime = component / 'runtime'
    runtime.mkdir(parents=True)
    with zipfile.ZipFile(download(PYTHON_EMBED, 'python-3.11.9-embed-amd64.zip', 5_000_000)) as archive:
        archive.extractall(runtime)
    # The embeddable Python only sees the paths listed here. '..' is the component folder, so
    # worker.py can import embedder.py and passage_utils.py next to it.
    pth = next(runtime.glob('python*._pth'))
    pth.write_text('python311.zip\n.\nLib\\site-packages\n..\nimport site\n', encoding='ascii')
    site = runtime / 'Lib' / 'site-packages'
    site.mkdir(parents=True)
    run([build_python, '-m', 'pip', 'install', '--disable-pip-version-check', '-q', '--no-compile', '--only-binary=:all:',
         '--target', site, '-r', SEMANTIC / 'requirements.txt'])
    # ONNX Runtime needs the Visual C++ runtime; ship it so PCs without it still work.
    system32 = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32'
    for name in ('msvcp140.dll', 'msvcp140_1.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'concrt140.dll'):
        if (system32 / name).is_file() and not (runtime / name).is_file():
            shutil.copy2(system32 / name, runtime / name)
    for name in WORKER_FILES + ['manifest.json']:
        shutil.copy2(SEMANTIC / name, component / name)
    if (SEMANTIC / 'licenses').is_dir():
        shutil.copytree(SEMANTIC / 'licenses', component / 'licenses', ignore=shutil.ignore_patterns('*README.md'))
    manifest = json.loads((SEMANTIC / 'manifest.json').read_text(encoding='utf-8'))
    for name in MODEL_FILES:
        source = SEMANTIC / 'model' / name
        if not source.is_file():
            raise SystemExit(f'Model file missing: {source}')
        expected = manifest.get('modelFiles', {}).get(name)
        if expected and sha256(source) != expected:
            raise SystemExit(f'Model file {name} does not match its checksum in manifest.json.')
        target = component / 'model' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return component


def smoke_test(app_folder, component):
    step('5/7  Testing the packaged semantic worker')
    python = component / 'runtime' / 'python.exe'
    env = {k: v for k, v in os.environ.items() if not k.startswith('PYTHON')}
    env.update(FILEFLOW_SEMANTIC_DEVICE='auto', FILEFLOW_SEMANTIC_PROBE_FILE=str(WORK / 'probe-test.json'))
    started = time.perf_counter()
    process = subprocess.Popen([python, '-u', component / 'worker.py'], cwd=component, env=env, text=True, encoding='utf-8',
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        ready = json.loads(process.stdout.readline() or '{}')
        if not ready.get('ready'):
            raise SystemExit('Semantic worker did not start:\n' + process.stderr.read()[-3000:])
        print(f"  worker ready in {time.perf_counter() - started:.1f}s: {ready['backend']} on {ready['device']} "
              f"({ready.get('threads')} threads) choice={ready.get('choice')}")
        process.stdin.write(json.dumps({'op': 'query', 'text': 'quarterly tax report'}) + '\n'); process.stdin.flush()
        vectors = json.loads(process.stdout.readline())['vectors']
        if len(vectors[0]) != 384:
            raise SystemExit(f'Unexpected vector size {len(vectors[0])}.')
        text = ' '.join(['FileFlow prepares documents for semantic search on this computer.'] * 40)
        blocks = [{'location': f'Page {i}', 'text': text} for i in range(32)]
        started = time.perf_counter()
        process.stdin.write(json.dumps({'op': 'passages', 'blocks': blocks}) + '\n'); process.stdin.flush()
        reply = json.loads(process.stdout.readline())
        seconds = time.perf_counter() - started
        print(f"  embedded {len(reply['vectors'])} passages in {seconds:.2f}s ({len(reply['vectors']) / seconds:.1f} passages/s)")
    finally:
        process.kill()
    if not (app_folder / '_internal' / 'ui' / 'dist' / 'index.html').is_file():
        raise SystemExit('The packaged app is missing its interface (ui/dist).')
    # The app finds the component next to FileFlow.exe; check that layout.
    if not (app_folder / 'components' / 'semantic' / 'worker.py').is_file():
        raise SystemExit('Semantic component is not next to FileFlow.exe.')
    print('  packaged layout OK')


def find_iscc():
    candidates = [shutil.which('ISCC.exe'), shutil.which('iscc')]
    for base in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA') and str(Path(os.environ['LOCALAPPDATA']) / 'Programs')):
        if base:
            candidates.append(str(Path(base) / 'Inno Setup 6' / 'ISCC.exe'))
    return next((Path(c) for c in candidates if c and Path(c).is_file()), None)


def build_installer(app_folder):
    step('6/7  Getting the WebView2 setup (installed only on PCs that lack it)')
    webview2 = download(WEBVIEW2_SETUP, 'MicrosoftEdgeWebview2Setup.exe', 500_000)
    step('7/7  Building the installer wizard')
    iscc = find_iscc()
    if not iscc and shutil.which('winget'):
        print('  Inno Setup not found; installing it with winget ...')
        subprocess.run(['winget', 'install', '--id', 'JRSoftware.InnoSetup', '-e', '--silent',
                        '--accept-package-agreements', '--accept-source-agreements'], check=False)
        iscc = find_iscc()
    if not iscc:
        raise SystemExit('Inno Setup 6 is needed: https://jrsoftware.org/isdl.php (then run this again).')
    OUTPUT.mkdir(exist_ok=True)
    # Fill the template here instead of passing /D values: the Inno Setup preprocessor failed with
    # "Out of memory" on the /D version, and Windows line endings keep the compiler happy.
    values = {'APPVERSION': VERSION, 'SOURCEDIR': app_folder, 'WEBVIEW2SETUP': webview2, 'OUTPUTDIR': OUTPUT,
              'ICONFILE': APP / 'assets' / 'icon.ico'}
    script = (APP / 'build_scripts' / 'FileFlow.iss').read_text(encoding='utf-8')
    for name, value in values.items():
        script = script.replace(f'@@{name}@@', str(value))
    if '@@' in script:
        raise SystemExit('FileFlow.iss has a placeholder that build_installer.py does not fill.')
    generated = WORK / 'FileFlow.generated.iss'
    generated.write_bytes(('\ufeff' + script.replace('\r\n', '\n').replace('\n', '\r\n')).encode('utf-8'))
    run([iscc, '/Qp', generated])
    setup = OUTPUT / f'FileFlow-Setup-{VERSION}.exe'
    if not setup.is_file():
        raise SystemExit('Inno Setup did not produce the installer.')
    return setup


def main():
    log = open(LOG, 'w', encoding='utf-8')
    sys.stdout = _Tee(sys.stdout, log); sys.stderr = _Tee(sys.stderr, log)
    check_build_python()
    began = time.perf_counter()
    WORK.mkdir(parents=True, exist_ok=True)
    app_folder = WORK / 'dist' / 'FileFlow'
    if '--installer-only' in sys.argv and (app_folder / 'FileFlow.exe').is_file() \
            and (app_folder / 'components' / 'semantic' / 'runtime' / 'python.exe').is_file():
        print('Reusing the app already packaged in build\\installer\\dist (steps 1-5 skipped).')
    else:
        build_ui()
        python = build_venv()
        app_folder = build_app(python)
        component = build_semantic(app_folder, python)
        smoke_test(app_folder, component)
    setup = build_installer(app_folder)
    size = setup.stat().st_size / 1_048_576
    print(f'\nDone in {(time.perf_counter() - began) / 60:.1f} min: {setup} ({size:.0f} MB)')


if __name__ == '__main__':
    main()
