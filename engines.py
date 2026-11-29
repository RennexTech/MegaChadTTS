# Engine specs: voices, models, palette, backend code, prefetch code, bat variables.
import textwrap

def D(s):
    return textwrap.dedent(s).strip('\n') + '\n'

XTTS_SPEAKERS = """Claribel Dervla|Daisy Studious|Gracie Wise|Tammie Ema|Alison Dietlinde|Ana Florence|Annmarie Nele|Asya Anara|Brenda Stern|Gitta Nikolina|Henriette Usha|Sofia Hellen|Tammy Grit|Tanja Adelina|Vjollca Johnnie|Andrew Chipper|Badr Odhiambo|Dionisio Schuyler|Royston Min|Viktor Eka|Abrahan Mack|Adde Michal|Baldur Sanjin|Craig Gutsy|Damien Black|Gilberto Mathias|Ilkin Urbano|Kazuhiko Atallah|Ludvig Milivoj|Suad Qasim|Torcull Diarmuid|Viktor Menelaos|Zacharie Aimilios|Nova Hogarth|Maja Ruoho|Uta Obando|Lidiya Szekeres|Chandra MacFarland|Szofi Granger|Camilla Holmstr\u00f6m|Lilya Stainthorpe|Zofija Kendrick|Narelle Moon|Barbora MacLean|Alexandra Hisakawa|Alma Mar\u00eda|Rosemary Okafor|Ige Behringer|Filip Traverse|Damjan Chapman|Wulf Carlevaro|Aaron Dreschner|Kumar Dahl|Eugenio Matarac\u0131|Ferran Simen|Xavier Hayasaka|Luis Moray|Marcos Rudaski""".split('|')

PARLER_SPEAKERS = "Laura Gary Jon Lea Karen Rick Brenda David Eileen Jordan Mike Yann Joy James Eric Lauren Rose Will Jason Aaron Naomie Alisa Patrick Jerry Tina Jenna Bill Tom Carol Barbara Rebecca Anna Bruce Emily".split()

BARK_LANGS = [('en','English'),('de','German'),('es','Spanish'),('fr','French'),('hi','Hindi'),
              ('it','Italian'),('ja','Japanese'),('ko','Korean'),('pl','Polish'),('pt','Portuguese'),
              ('ru','Russian'),('tr','Turkish'),('zh','Chinese')]
BARK_VOICES = [(f'v2/{c}_speaker_{n}', f'{name} {n}') for c, name in BARK_LANGS for n in range(10)]

XTTS_LANGS = [('en','English'),('es','Spanish'),('fr','French'),('de','German'),('it','Italian'),
              ('pt','Portuguese'),('pl','Polish'),('tr','Turkish'),('ru','Russian'),('nl','Dutch'),
              ('cs','Czech'),('ar','Arabic'),('zh-cn','Chinese'),('hu','Hungarian'),('ko','Korean'),
              ('ja','Japanese'),('hi','Hindi')]

MAGPIE_LANGS = [('en','English'),('es','Spanish'),('de','German'),('fr','French'),('it','Italian'),
                ('vi','Vietnamese'),('zh','Chinese'),('hi','Hindi'),('ja','Japanese')]

# ------------------------------------------------------------------ QWEN
QWEN_BACKEND = D('''
class Backend(BackendBase):
    NAME = MODEL_NAME
    PIP = 'qwen-tts torch soundfile numpy pygame'
    MODULES = ('qwen_tts', 'torch', 'numpy', 'soundfile', 'pygame')

    def _do_load(self):
        import torch
        from qwen_tts import Qwen3TTSModel
        self._spk = {}
        repo = self.app.cfg.get(MODEL_CFG_KEY, MODEL_CHOICES[0][0])
        low_ram = bool(self.app.cfg.get('pocket_int8', False))
        dtype = torch.bfloat16 if low_ram else torch.float32
        try:
            torch.set_num_threads(max(1, (os.cpu_count() or 4)))
        except Exception:
            pass
        try:
            model = Qwen3TTSModel.from_pretrained(repo, device_map='cpu', dtype=dtype)
        except TypeError:
            model = Qwen3TTSModel.from_pretrained(repo, device_map='cpu', torch_dtype=dtype)
        self.tts = model
        self.sample_rate = 24000
        self.has_speed = False
        try:
            self._spk = {str(s).lower(): s for s in model.get_supported_speakers()}
        except Exception:
            self._spk = {}
        self.note = ', bfloat16' if low_ram else ', float32'

    def _speaker(self, voice):
        if not self._spk:
            return voice
        got = self._spk.get(voice.lower())
        if got is None:
            raise RuntimeError(f"Voice '{voice}' is not in this model. Available: "
                               + ', '.join(sorted(self._spk.values())))
        return got

    def _do_synth(self, text, voice, speed):
        kw = dict(text=text, language='Auto', speaker=self._speaker(voice))
        instruct = str(self.app.cfg.get('qwen_instruct', '') or '').strip()
        if instruct:
            kw['instruct'] = instruct
        try:
            wavs, sr = self.tts.generate_custom_voice(**kw)
        except TypeError:
            kw.pop('instruct', None)
            wavs, sr = self.tts.generate_custom_voice(**kw)
        self.sample_rate = int(sr)
        return wavs[0] if isinstance(wavs, (list, tuple)) else wavs
''')

QWEN_PREFETCH = '''
def run(voices, models, log):
    from huggingface_hub import snapshot_download
    bad = []
    for m in models:
        log(f'    downloading {m} ...')
        try:
            snapshot_download(m)
        except Exception as e:
            log(f'    FAILED {m}: {e}')
            bad.append(m)
    return bad
'''

# ------------------------------------------------------------------ ORPHEUS
ORPHEUS_BACKEND = D('''
ORPHEUS_SNAC_BASE = 128256 + 10          # first speech-code token id
ORPHEUS_STOP = 128258                    # end of speech
ORPHEUS_REPO_GGUF = 'unsloth/orpheus-3b-0.1-ft-GGUF'


def orpheus_codes_to_layers(token_ids):
    """Raw LM token ids -> the 3 SNAC code layers (7 tokens per frame)."""
    codes = []
    for t in token_ids:
        c = t - ORPHEUS_SNAC_BASE - (len(codes) % 7) * 4096
        if 0 <= c < 4096:
            codes.append(c)
    n = len(codes) // 7
    l0, l1, l2 = [], [], []
    for i in range(n):
        b = 7 * i
        l0.append(codes[b])
        l1 += [codes[b + 1], codes[b + 4]]
        l2 += [codes[b + 2], codes[b + 3], codes[b + 5], codes[b + 6]]
    return l0, l1, l2


def orpheus_find_gguf(repo, quant):
    from huggingface_hub import list_repo_files, hf_hub_download
    files = [f for f in list_repo_files(repo) if f.lower().endswith('.gguf')]
    pick = [f for f in files if quant.lower() in f.lower()]
    if not pick:
        raise RuntimeError(f'No {quant} file in {repo}. Files there: ' + ', '.join(files))
    return hf_hub_download(repo, pick[0])


class Backend(BackendBase):
    NAME = MODEL_NAME
    PIP = 'snac torch transformers huggingface_hub soundfile numpy pygame'
    MODULES = ('snac', 'torch', 'huggingface_hub', 'numpy', 'soundfile', 'pygame')
    MAX_TOKENS = 2400

    def _do_load(self):
        import torch
        from snac import SNAC
        self.llm = self.hf = self.tok = None
        spec = self.app.cfg.get(MODEL_CFG_KEY, MODEL_CHOICES[0][0])
        kind, _, rest = spec.partition(':')
        self.snac = SNAC.from_pretrained('hubertsiuzdak/snac_24khz').eval()
        self.sample_rate = 24000
        self.has_speed = False
        if kind == 'gguf':
            repo, _, quant = rest.rpartition(':')
            try:
                from llama_cpp import Llama
            except Exception:
                Llama = None
            if Llama is not None:
                path = orpheus_find_gguf(repo, quant)
                self.llm = Llama(model_path=path, n_ctx=4096, n_threads=os.cpu_count() or 4,
                                 n_gpu_layers=0, verbose=False)
                self.tts = self.llm
                self.note = f', llama.cpp {quant}'
                return
            self.note = ', llama.cpp missing -> bf16 fallback'
            rest = 'canopylabs/orpheus-3b-0.1-ft'
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.tok = AutoTokenizer.from_pretrained(rest)
        self.hf = AutoModelForCausalLM.from_pretrained(rest, torch_dtype=torch.bfloat16).eval()
        self.tts = self.hf
        self.note = self.note or ', transformers bf16'

    def _gen_llama(self, voice, text):
        ids = self.llm.tokenize(f'{voice}: {text}'.encode('utf-8'), add_bos=True, special=False)
        prompt = [128259] + ids + [128009, 128260]
        out = []
        for t in self.llm.generate(prompt, top_k=40, top_p=0.9, temp=0.6,
                                   repeat_penalty=1.1, reset=True):
            if t == ORPHEUS_STOP or t == self.llm.token_eos() or len(out) >= self.MAX_TOKENS:
                break
            out.append(t)
        return out

    def _gen_hf(self, voice, text):
        import torch
        ids = self.tok(f'{voice}: {text}').input_ids
        prompt = torch.tensor([[128259] + ids + [128009, 128260]])
        with torch.no_grad():
            out = self.hf.generate(input_ids=prompt, attention_mask=torch.ones_like(prompt),
                                   max_new_tokens=self.MAX_TOKENS, do_sample=True, temperature=0.6,
                                   top_p=0.9, repetition_penalty=1.1,
                                   eos_token_id=ORPHEUS_STOP, pad_token_id=128263)
        return out[0][prompt.shape[1]:].tolist()

    def _do_synth(self, text, voice, speed):
        import torch
        toks = self._gen_llama(voice, text) if self.llm is not None else self._gen_hf(voice, text)
        l0, l1, l2 = orpheus_codes_to_layers(toks)
        if not l0:
            raise RuntimeError('Orpheus returned no audio tokens for this text. Try rewording it.')
        mk = lambda x: torch.tensor(x, dtype=torch.long).unsqueeze(0)
        with torch.no_grad():
            audio = self.snac.decode([mk(l0), mk(l1), mk(l2)])
        return audio.squeeze().float().cpu().numpy()
''')

ORPHEUS_PREFETCH = '''
def run(voices, models, log):
    from huggingface_hub import snapshot_download, list_repo_files, hf_hub_download
    bad = []
    log('    downloading SNAC codec ...')
    try:
        snapshot_download('hubertsiuzdak/snac_24khz')
    except Exception as e:
        log(f'    FAILED snac: {e}')
        bad.append('snac')
    for m in models:
        kind, _, rest = m.partition(':')
        if kind != 'gguf':
            log(f'    skipping {m} (downloads on first use, about 7 GB)')
            continue
        repo, _, quant = rest.rpartition(':')
        log(f'    downloading {repo} {quant} ...')
        try:
            files = [f for f in list_repo_files(repo) if f.lower().endswith('.gguf')]
            pick = [f for f in files if quant.lower() in f.lower()]
            if not pick:
                raise RuntimeError('no matching .gguf; repo has: ' + ', '.join(files))
            hf_hub_download(repo, pick[0])
        except Exception as e:
            log(f'    FAILED {m}: {e}')
            bad.append(m)
    return bad
'''

# ------------------------------------------------------------------ XTTS
XTTS_BACKEND = D('''
class Backend(BackendBase):
    NAME = MODEL_NAME
    PIP = 'coqui-tts torch torchaudio soundfile numpy pygame'
    MODULES = ('TTS', 'torch', 'numpy', 'soundfile', 'pygame')
    _CACHE = {}

    def _do_load(self):
        os.environ['COQUI_TOS_AGREED'] = '1'
        if 'xtts' not in Backend._CACHE:
            from TTS.api import TTS
            Backend._CACHE['xtts'] = TTS('tts_models/multilingual/multi-dataset/xtts_v2').to('cpu')
        self.tts = Backend._CACHE['xtts']
        self.sample_rate = 24000
        self.has_speed = False
        try:
            self._names = list(self.tts.speakers or [])
        except Exception:
            self._names = []

    def _speaker(self, voice):
        if not self._names or voice in self._names:
            return voice
        low = {n.lower(): n for n in self._names}
        if voice.lower() in low:
            return low[voice.lower()]
        raise RuntimeError(f"Voice '{voice}' is not in this XTTS build. Available: "
                           + ', '.join(self._names[:12]) + ' ...')

    def _do_synth(self, text, voice, speed):
        lang = self.app.cfg.get(MODEL_CFG_KEY, MODEL_CHOICES[0][0])
        return self.tts.tts(text=text, speaker=self._speaker(voice), language=lang)
''')

XTTS_PREFETCH = '''
def run(voices, models, log):
    os.environ['COQUI_TOS_AGREED'] = '1'
    try:
        from TTS.api import TTS
        log('    downloading XTTS-v2 (about 2 GB) ...')
        tts = TTS('tts_models/multilingual/multi-dataset/xtts_v2')
        names = list(tts.speakers or [])
        miss = [v for v in voices if names and v not in names]
        if miss:
            log('    note: not found in model: ' + ', '.join(miss))
        return []
    except Exception as e:
        log(f'    FAILED: {e}')
        return ['xtts']
'''

# ------------------------------------------------------------------ PARLER
PARLER_BACKEND = D('''
class Backend(BackendBase):
    NAME = MODEL_NAME
    PIP = ('https://github.com/huggingface/parler-tts/archive/refs/heads/main.zip '
           'transformers torch soundfile numpy pygame')
    MODULES = ('parler_tts', 'transformers', 'torch', 'numpy', 'soundfile', 'pygame')
    SEED = 1234

    def _do_load(self):
        import torch
        from parler_tts import ParlerTTSForConditionalGeneration
        from transformers import AutoTokenizer
        repo = self.app.cfg.get(MODEL_CFG_KEY, MODEL_CHOICES[0][0])
        low_ram = bool(self.app.cfg.get('pocket_int8', False))
        dtype = torch.bfloat16 if low_ram else torch.float32
        self.model = ParlerTTSForConditionalGeneration.from_pretrained(repo, torch_dtype=dtype).eval()
        self.tok = AutoTokenizer.from_pretrained(repo)
        self.tts = self.model
        self.sample_rate = int(self.model.config.sampling_rate)
        self.has_speed = False
        self.note = ', bfloat16' if low_ram else ', float32'

    def _do_synth(self, text, voice, speed):
        import torch
        style = str(self.app.cfg.get('parler_style', '') or
                    'clear and natural in delivery, at a moderate speed and pitch')
        desc = (f"{voice}'s voice is {style}, with a very close recording "
                "that almost has no background noise.")
        ids = self.tok(desc, return_tensors='pt').input_ids
        pids = self.tok(text, return_tensors='pt').input_ids
        torch.manual_seed(self.SEED)          # same seed -> steadier voice between sentences
        with torch.no_grad():
            gen = self.model.generate(input_ids=ids, prompt_input_ids=pids)
        return gen.float().cpu().numpy().squeeze()
''')

HF_SNAPSHOT_PREFETCH = '''
def run(voices, models, log):
    from huggingface_hub import snapshot_download
    bad = []
    for m in models:
        log(f'    downloading {m} ...')
        try:
            snapshot_download(m)
        except Exception as e:
            log(f'    FAILED {m}: {e}')
            bad.append(m)
    return bad
'''

# ------------------------------------------------------------------ BARK
BARK_BACKEND = D('''
class Backend(BackendBase):
    NAME = MODEL_NAME
    PIP = 'transformers torch scipy soundfile numpy pygame'
    MODULES = ('transformers', 'torch', 'numpy', 'soundfile', 'pygame')
    SEED = 4321

    def _do_load(self):
        import torch
        from transformers import AutoProcessor, BarkModel
        repo = self.app.cfg.get(MODEL_CFG_KEY, MODEL_CHOICES[0][0])
        low_ram = bool(self.app.cfg.get('pocket_int8', False))
        dtype = torch.bfloat16 if low_ram else torch.float32
        self.proc = AutoProcessor.from_pretrained(repo)
        self.model = BarkModel.from_pretrained(repo, torch_dtype=dtype).eval()
        self.tts = self.model
        self.sample_rate = int(self.model.generation_config.sample_rate)
        self.has_speed = False
        self.note = ', bfloat16' if low_ram else ', float32'

    def _do_synth(self, text, voice, speed):
        import torch
        try:
            inputs = self.proc(text, voice_preset=voice, return_tensors='pt')
        except Exception as e:
            raise RuntimeError(f"Voice preset '{voice}' could not be loaded ({e}).")
        torch.manual_seed(self.SEED)
        with torch.no_grad():
            audio = self.model.generate(**inputs, do_sample=True)
        return audio.float().cpu().numpy().squeeze()
''')

# ------------------------------------------------------------------ MAGPIE
MAGPIE_BACKEND = D('''
MAGPIE_SPEAKERS = {'John': 0, 'Sofia': 1, 'Aria': 2, 'Jason': 3, 'Leo': 4}


class Backend(BackendBase):
    NAME = MODEL_NAME
    PIP = 'nemo_toolkit[tts] soundfile numpy pygame'
    MODULES = ('nemo', 'torch', 'numpy', 'soundfile', 'pygame')
    _CACHE = {}

    def _do_load(self):
        if 'm' not in Backend._CACHE:
            from nemo.collections.tts.models import MagpieTTSModel
            repo = 'nvidia/magpie_tts_multilingual_357m'
            try:
                m = MagpieTTSModel.from_pretrained(repo, map_location='cpu')
            except TypeError:
                m = MagpieTTSModel.from_pretrained(repo)
            Backend._CACHE['m'] = m.cpu().eval()
        self.tts = Backend._CACHE['m']
        self.sample_rate = 22050
        self.has_speed = False

    def _do_synth(self, text, voice, speed):
        import torch
        lang = self.app.cfg.get(MODEL_CFG_KEY, MODEL_CHOICES[0][0])
        if voice not in MAGPIE_SPEAKERS:
            raise RuntimeError(f"Unknown Magpie voice '{voice}'.")
        with torch.no_grad():
            audio, alen = self.tts.do_tts(text, language=lang, apply_TN=False,
                                          speaker_index=MAGPIE_SPEAKERS[voice])
        return audio[0, :int(alen[0])].float().cpu().numpy()
''')

MAGPIE_PREFETCH = '''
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
'''

ENGINES = [
 dict(key='qwen', folder='QwenTTS', slug='qwen_pro', script='qwen_studio.py',
      app_name='Qwen Studio Pro', model_name='Qwen3-TTS',
      subtitle='0.6B + 1.7B  \u00b7  Alibaba  \u00b7  CPU  \u00b7  9 voices  \u00b7  10 languages',
      doc='Qwen3-TTS CustomVoice by Alibaba (0.6B and 1.7B, 9 built-in voices, 10 languages, runs on CPU).',
      pal=dict(d_acc='#a78bfa', d_hov='#c4b5fd', d_sel='#3b2a6b', d_hl='#2e2155',
               l_acc='#7c3aed', l_hov='#6d28d9', l_sel='#e9ddff', l_hl='#d6c3ff'),
      voices=[('ryan','ryan  -  English, male'),('aiden','aiden  -  English, male'),
              ('vivian','vivian  -  Chinese, female'),('serena','serena  -  Chinese, female'),
              ('uncle_fu','uncle_fu  -  Chinese, male'),('dylan','dylan  -  Beijing dialect, male'),
              ('eric','eric  -  Sichuan dialect, male'),('ono_anna','ono_anna  -  Japanese, female'),
              ('sohee','sohee  -  Korean, female')],
      cfg_key='qwen_model', model_label='Model',
      models=[('Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice','Small  -  0.6B  (faster, lighter)'),
              ('Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice','Big  -  1.7B  (best quality, style control)')],
      note='Voices speak best in their native language. Optional style prompt: set "qwen_instruct" in the settings json (1.7B).',
      opt='bfloat16 (half the RAM, needs a newer CPU)', chunk=300,
      backend=QWEN_BACKEND, prefetch=QWEN_PREFETCH,
      pip='qwen-tts torch soundfile numpy pygame',
      check='from qwen_tts import Qwen3TTSModel; import torch, soundfile, numpy, pygame',
      pip_opt='', opt_check='', hint=''),
 dict(key='orpheus', folder='OrpheusTTS', slug='orpheus_pro', script='orpheus_studio.py',
      app_name='Orpheus Studio Pro', model_name='Orpheus 3B',
      subtitle='3B  \u00b7  Canopy Labs  \u00b7  llama.cpp CPU  \u00b7  8 voices  \u00b7  emotion tags',
      doc='Orpheus 3B by Canopy Labs (8 built-in voices, emotion tags like <laugh>, GGUF via llama.cpp on CPU).',
      pal=dict(d_acc='#fb7185', d_hov='#fda4af', d_sel='#5a1f2b', d_hl='#4a1722',
               l_acc='#e11d48', l_hov='#be123c', l_sel='#ffe0e6', l_hl='#ffc7d1'),
      voices=[('tara','tara  -  female, conversational'),('leah','leah  -  female, warm'),
              ('jess','jess  -  female, energetic'),('leo','leo  -  male, authoritative'),
              ('dan','dan  -  male, friendly'),('mia','mia  -  female, professional'),
              ('zac','zac  -  male, enthusiastic'),('zoe','zoe  -  female, calm')],
      cfg_key='orpheus_model', model_label='Model',
      models=[('gguf:unsloth/orpheus-3b-0.1-ft-GGUF:Q4_K_M','Q4_K_M  -  about 2.4 GB  (default, fastest)'),
              ('gguf:unsloth/orpheus-3b-0.1-ft-GGUF:Q8_0','Q8_0  -  about 4 GB  (best quality)'),
              ('hf:canopylabs/orpheus-3b-0.1-ft','Full bf16 via transformers  -  about 7 GB RAM  (fallback)')],
      note='Emotion tags work inside the text: <laugh> <chuckle> <sigh> <cough> <sniffle> <groan> <yawn> <gasp>.',
      opt=None, chunk=280,
      backend=ORPHEUS_BACKEND, prefetch=ORPHEUS_PREFETCH,
      pip='snac torch transformers huggingface_hub soundfile numpy pygame',
      check='import snac, torch, huggingface_hub, soundfile, numpy, pygame',
      pip_opt='llama-cpp-python --prefer-binary --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu',
      opt_check='import llama_cpp',
      hint=''),
 dict(key='xtts', folder='XTTS', slug='xtts_pro', script='xtts_studio.py',
      app_name='XTTS Studio Pro', model_name='XTTS-v2',
      subtitle='XTTS-v2  \u00b7  Coqui  \u00b7  CPU  \u00b7  58 voices  \u00b7  17 languages',
      doc='XTTS-v2 (Coqui / idiap fork): 58 built-in studio voices, 17 languages. Weights are non-commercial (CPML).',
      pal=dict(d_acc='#38bdf8', d_hov='#7dd3fc', d_sel='#0c4a6e', d_hl='#0b3b57',
               l_acc='#0284c7', l_hov='#0369a1', l_sel='#d4eefc', l_hl='#b4e2fa'),
      voices=[(n, n) for n in XTTS_SPEAKERS],
      cfg_key='xtts_lang', model_label='Language', models=XTTS_LANGS,
      note='Any voice can read any language. Keep sentences short for best results. Weights are CPML (non-commercial).',
      opt=None, chunk=220,
      backend=XTTS_BACKEND, prefetch=XTTS_PREFETCH,
      pip='coqui-tts torch torchaudio soundfile numpy pygame',
      check='from TTS.api import TTS; import torch, soundfile, numpy, pygame',
      pip_opt='', opt_check='',
      hint='XTTS needs Python 3.12 or older. Install 3.12 from python.org and delete the venv folder.'),
 dict(key='parler', folder='ParlerTTS', slug='parler_pro', script='parler_studio.py',
      app_name='Parler Studio Pro', model_name='Parler-TTS',
      subtitle='Mini 880M + Large 2.3B  \u00b7  Hugging Face  \u00b7  CPU  \u00b7  34 voices',
      doc='Parler-TTS Mini and Large v1 (34 named speakers, style controlled by a text description, CPU).',
      pal=dict(d_acc='#a3e635', d_hov='#bef264', d_sel='#3f5212', d_hl='#33420e',
               l_acc='#65a30d', l_hov='#4d7c0f', l_sel='#e4f5c6', l_hl='#d0eba0'),
      voices=[(n, n) for n in PARLER_SPEAKERS],
      cfg_key='parler_model', model_label='Model',
      models=[('parler-tts/parler-tts-mini-v1','Mini  -  880M  (faster)'),
              ('parler-tts/parler-tts-large-v1','Large  -  2.3B  (better, much slower)')],
      note='Change the delivery with "parler_style" in the settings json, e.g. "warm and slow, a little sad".',
      opt='bfloat16 (half the RAM, needs a newer CPU)', chunk=250,
      backend=PARLER_BACKEND, prefetch=HF_SNAPSHOT_PREFETCH,
      pip='https://github.com/huggingface/parler-tts/archive/refs/heads/main.zip transformers torch soundfile numpy pygame',
      check='import parler_tts, transformers, torch, soundfile, numpy, pygame',
      pip_opt='', opt_check='', hint=''),
 dict(key='bark', folder='Bark', slug='bark_pro', script='bark_studio.py',
      app_name='Bark Studio Pro', model_name='Bark',
      subtitle='Small + Full  \u00b7  Suno  \u00b7  CPU  \u00b7  130 voice presets  \u00b7  13 languages',
      doc='Bark by Suno via Hugging Face transformers (130 speaker presets in 13 languages, laughs and sighs).',
      pal=dict(d_acc='#fb923c', d_hov='#fdba74', d_sel='#6b3410', d_hl='#552a0d',
               l_acc='#ea580c', l_hov='#c2410c', l_sel='#ffe6d1', l_hl='#ffd2b0'),
      voices=BARK_VOICES,
      cfg_key='bark_model', model_label='Model',
      models=[('suno/bark','Full  -  best quality'),('suno/bark-small','Small  -  faster, lighter')],
      note='Bark is random by nature. Tags: [laughter] [sighs] [music] [gasps] [clears throat]. Short sentences work best.',
      opt='bfloat16 (half the RAM, needs a newer CPU)', chunk=180,
      backend=BARK_BACKEND, prefetch=HF_SNAPSHOT_PREFETCH,
      pip='transformers torch scipy soundfile numpy pygame',
      check='import transformers, torch, soundfile, numpy, pygame',
      pip_opt='', opt_check='', hint=''),
 dict(key='magpie', folder='Magpie', slug='magpie_pro', script='magpie_studio.py',
      app_name='Magpie Studio Pro', model_name='Magpie TTS',
      subtitle='357M  \u00b7  NVIDIA  \u00b7  CPU  \u00b7  5 voices  \u00b7  9 languages',
      doc='Magpie TTS Multilingual 357M by NVIDIA (5 voices, 9 languages). Needs the NeMo stack.',
      pal=dict(d_acc='#84cc16', d_hov='#a3e635', d_sel='#2d4a00', d_hl='#243b00',
               l_acc='#5a8f00', l_hov='#497300', l_sel='#e3f2c2', l_hl='#cfe79a'),
      voices=[('John','John'),('Sofia','Sofia'),('Aria','Aria'),('Jason','Jason'),('Leo','Leo')],
      cfg_key='magpie_lang', model_label='Language', models=MAGPIE_LANGS,
      note='Experimental on Windows: NeMo is Linux-first. If the install fails, run it inside WSL2 (see README).',
      opt=None, chunk=300,
      backend=MAGPIE_BACKEND, prefetch=MAGPIE_PREFETCH,
      pip='nemo_toolkit[tts] soundfile numpy pygame',
      check='from nemo.collections.tts.models import MagpieTTSModel; import soundfile, numpy, pygame',
      pip_opt='', opt_check='',
      hint='NeMo often fails on native Windows. Easiest fix: use WSL2 Ubuntu, same steps there. See README.md.'),
]
