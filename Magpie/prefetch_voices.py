"""
Pre-download every model/voice for Magpie Studio Pro so the app never waits on the network.

  python prefetch_voices.py           do the downloads (skips if already done)
  python prefetch_voices.py --check   exit 0 if done, 1 if not (instant)
"""
import ast, hashlib, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE / 'magpie_studio.py'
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


def run(voices, models, log):
    from huggingface_hub import snapshot_download
    bad = []
    for repo in ('nvidia/magpie_tts_multilingual_357m',
                 'nvidia/nemo-nano-codec-22khz-1.89kbps-21.5fps'):
        log(f'    downloading {repo} ...')
        try:
            snapshot_download(repo)
        except Exception as e:
            log(f'    FAILED {repo}: {e}')
            bad.append(repo)
    return bad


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
    print(f'\n[*] Finished in {time.time() - t0:.0f}s.')
    if bad:
        print(f'[!] {len(bad)} item(s) failed (offline?). Will retry next visible run.')
        sys.exit(1)
    MARK.write_text(sig)
    print('[*] Everything cached.')


if __name__ == '__main__':
    main()
