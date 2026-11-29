# No need to use this, just click the bat files independently...
import re, shutil, sys, zipfile
from pathlib import Path
from engines import ENGINES

SRC = Path('/mnt/user-data/uploads/pocket_studio.py').read_text(encoding='utf-8')
BAT = Path('/mnt/user-data/outputs/pocket_pro.bat').read_text(encoding='utf-8').replace('\r\n', '\n')
VBS = Path('/mnt/user-data/uploads/pocket_pro.vbs').read_text(encoding='utf-8')
OUT = Path('/mnt/user-data/outputs/studios')

def rep(s, old, new, count=1):
    assert s.count(old) >= 1, f'anchor missing: {old[:60]!r}'
    return s.replace(old, new, count)

def esc(s):
    return repr(s).replace('\u00b7', '\\u00b7')

def build_py(e):
    s = SRC
    # docstring + header constants
    head_end = s.index("APP_NAME = ")
    s = (f'"""\n{e["script"]}  -  {e["app_name"]}\n\nSame layout as the other Pro studios, tuned for {e["doc"]}\n'
         'Speed is applied by resampling unless the model has a native speed argument.\n"""\n') + s[head_end:]
    s = rep(s, "APP_NAME = 'Pocket Studio Pro'", f"APP_NAME = {esc(e['app_name'])}")
    s = rep(s, "APP_SLUG = 'pocket_pro'", f"APP_SLUG = {esc(e['slug'])}")
    s = rep(s, "MODEL_NAME = 'Pocket TTS'", f"MODEL_NAME = {esc(e['model_name'])}")
    s = re.sub(r"SUBTITLE = .*", lambda m: f"SUBTITLE = {esc(e['subtitle'])}", s, count=1)
    p = e['pal']
    for old, new in [("accent='#2dd4bf'", f"accent='{p['d_acc']}'"), ("accent_hover='#5eead4'", f"accent_hover='{p['d_hov']}'"),
                     ("select='#134e4a'", f"select='{p['d_sel']}'"), ("hl='#123f3b'", f"hl='{p['d_hl']}'"),
                     ("accent='#0d9488'", f"accent='{p['l_acc']}'"), ("accent_hover='#0f766e'", f"accent_hover='{p['l_hov']}'"),
                     ("select='#d5f3ee'", f"select='{p['l_sel']}'"), ("hl='#bdeee5'", f"hl='{p['l_hl']}'")]:
        s = rep(s, old, new)
    # voices / models block
    a = s.index('# Voices\nVOICES = [')
    b = s.index('VOICE_IDS = [x for x, _ in VOICES]')
    voices = 'VOICES = [\n' + ''.join(f'    ({v!r}, {l!r}),\n' for v, l in e['voices']) + ']\n'
    models = 'MODEL_CHOICES = [\n' + ''.join(f'    ({k!r}, {l!r}),\n' for k, l in e['models']) + ']\n'
    block = (f"# Voices\n{voices}MODEL_CFG_KEY = {e['cfg_key']!r}\n{models}"
             f"MODEL_LABEL = {e['model_label']!r}\nNOTE_TEXT = {e['note']!r}\n"
             f"OPT_LABEL = {e['opt']!r}\nCHUNK_CHARS = {e['chunk']}\n")
    s = s[:a] + block + s[b:]
    # GUI hooks
    s = rep(s, "text='Model', style='Card.TLabel'", "text=MODEL_LABEL, style='Card.TLabel'")
    s = rep(s, "text='The small English models are experimental. Speed resamples (pitch shifts slightly).'", "text=NOTE_TEXT")
    s = rep(s, """        ttk.Checkbutton(mrow, text='int8 (faster, needs a newer CPU)', variable=self.int8,
                        style='Card.TCheckbutton', command=self._on_int8).grid(
            row=0, column=2, padx=(14, 0))""",
"""        if OPT_LABEL:
            ttk.Checkbutton(mrow, text=OPT_LABEL, variable=self.int8,
                            style='Card.TCheckbutton', command=self._on_int8).grid(
                row=0, column=2, padx=(14, 0))""")
    s = rep(s, "chunk_text(job.text, 400)", "chunk_text(job.text, CHUNK_CHARS)")
    s = rep(s, "Run pocket_pro.bat to install everything.", f"Run {e['slug']}.bat to install everything.")
    s = rep(s, "#  POCKET TTS BACKEND", f"#  {e['model_name'].upper()} BACKEND")
    # backend: keep generic base, swap engine part
    i = s.index('class Backend:')
    j = s.index('    def _do_load(self):', i)
    k = s.index('# ============================================================\n#  ', j)
    base = s[i:j].replace('class Backend:', 'class BackendBase:')
    base = base.replace("    PIP = 'pocket-tts soundfile numpy pygame'\n", "    PIP = ''\n")
    base = base.replace("    MODULES = ('pocket_tts', 'numpy', 'soundfile', 'pygame')\n", "    MODULES = ()\n")
    s = s[:i] + base.rstrip() + '\n\n\n' + e['backend'] + '\n\n' + s[k:]
    return s

def build_bat(e):
    s = BAT
    s = rep(s, 'set "APP=Pocket Studio Pro"', f'set "APP={e["app_name"]}"')
    s = rep(s, 'set "SCRIPT=pocket_studio.py"', f'set "SCRIPT={e["script"]}"')
    s = re.sub(r'set "PIP_PKGS=.*"', lambda m: f'set "PIP_PKGS={e["pip"]}"', s, count=1)
    s = re.sub(r'set "CHECK=.*"', lambda m: f'set "CHECK={e["check"]}"\nset "PIP_OPT={e["pip_opt"]}"\nset "OPT_CHECK={e["opt_check"]}"\nset "HINT={e["hint"]}"', s, count=1)
    s = rep(s, 'echo [X] Dependency install failed. Scroll up for details.',
            'echo [X] Dependency install failed. Scroll up for details.\n        if defined HINT echo     %HINT%')
    opt = '''REM ---------- 4a. Optional packages (failure is OK) ----------
if defined PIP_OPT (
    "%PY%" -c "%OPT_CHECK%" >nul 2>&1
    if errorlevel 1 (
        echo [*] Installing optional speed-up packages, failure here is OK...
        "%PY%" -m pip install %PIP_OPT%
        "%PY%" -c "%OPT_CHECK%" >nul 2>&1
        if errorlevel 1 (echo [!] Optional packages not available, the app will use its fallback.) else (echo [*] Optional packages installed.)
    )
)

'''
    s = rep(s, 'REM Setup is done:', opt + 'REM Setup is done:')
    s = s.replace('pocket_pro.vbs', f'{e["slug"]}.vbs').replace('pocket_pro.bat', f'{e["slug"]}.bat')
    s = s.replace('(First launch: the model and voices download from Hugging Face on first launch)',
                  '(Models and voices were pre-downloaded, so first launch should be quick)')
    return s.replace('\n', '\r\n')

def build_vbs(e):
    s = VBS.replace('Pocket Studio Pro', e['app_name']).replace('pocket_pro.bat', f'{e["slug"]}.bat')
    return s

PREFETCH_HEAD = '''"""
Pre-download every model/voice for %(app)s so the app never waits on the network.

  python prefetch_voices.py           do the downloads (skips if already done)
  python prefetch_voices.py --check   exit 0 if done, 1 if not (instant)
"""
import ast, hashlib, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE / %(script)r
MARK = HERE / 'venv' / '.voices_ok'


def read_lists():
    tree = ast.parse(APP.read_text(encoding='utf-8'))
    found = {}
    for n in tree.body:
        if (isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                and n.targets[0].id in ('VOICES', 'MODEL_CHOICES')):
            try:
                found[n.targets[0].id] = ast.literal_eval(n.value)
            except Exception:
                pass
    return [v[0] for v in found.get('VOICES', [])], [m[0] for m in found.get('MODEL_CHOICES', [])]


def signature(voices, models):
    return hashlib.sha1(repr((voices, models)).encode()).hexdigest()

'''
PREFETCH_TAIL = '''

def main():
    voices, models = read_lists()
    sig = signature(voices, models)
    done = MARK.exists() and MARK.read_text().strip() == sig
    if '--check' in sys.argv:
        sys.exit(0 if done else 1)
    if done:
        print('[*] Already cached.')
        return
    t0 = time.time()
    bad = run(voices, models, lambda m: print(m, flush=True))
    print(f'\\n[*] Finished in {time.time() - t0:.0f}s.')
    if bad:
        print(f'[!] {len(bad)} item(s) failed (offline?). Will retry next visible run.')
        sys.exit(1)
    MARK.write_text(sig)
    print('[*] Everything cached.')


if __name__ == '__main__':
    main()
'''

def readme(e):
    return (f"# {e['app_name']}\n\n{e['doc']}\n\n1. Put this folder anywhere, double-click `{e['slug']}.bat` once "
            "(creates the venv, installs packages, downloads models and voices).\n"
            f"2. From then on double-click `{e['slug']}.vbs` (no console window).\n\n"
            "Delete `venv\\\\.setup_ok` or `venv\\\\.voices_ok` to force setup or the download step again.\n")

if OUT.exists():
    shutil.rmtree(OUT)
for e in ENGINES:
    d = OUT / e['folder']
    d.mkdir(parents=True)
    (d / e['script']).write_text(build_py(e), encoding='utf-8')
    (d / f"{e['slug']}.bat").write_text(build_bat(e), encoding='utf-8', newline='')
    (d / f"{e['slug']}.vbs").write_text(build_vbs(e), encoding='utf-8', newline='')
    (d / 'prefetch_voices.py').write_text(PREFETCH_HEAD % dict(app=e['app_name'], script=e['script']) + e['prefetch'] + PREFETCH_TAIL, encoding='utf-8')
    (d / 'README.md').write_text(readme(e), encoding='utf-8')
shutil.copy('/home/claude/gen/build.py', OUT / 'build_studios.py')
shutil.copy('/home/claude/gen/engines.py', OUT / 'engines.py')
print('built', [e['folder'] for e in ENGINES])
