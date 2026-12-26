"""Loads the optional local OCR engine and keeps its memory use bounded."""
import importlib.util
import sys

MISSING = 'local OCR is not installed (pip install ".[ocr]")'


class OcrNotInstalled(RuntimeError):
    def __init__(self):
        super().__init__(MISSING)


def installed():
    try:
        return importlib.util.find_spec('rapidocr') is not None
    except ValueError:  # a stand-in module already loaded, without a spec
        return True


_gpu = {'asked': False, 'params': None}
_remote = None  # in a worker process: builds a stand-in for the first process's engine


def use_remote(connect):
    """Have load_engine and medium_engine return `connect('small')` or `connect('medium')` (see parallel)."""
    global _remote
    _remote = connect


def remote():
    return _remote is not None


def add_gpu_option(parser):
    parser.add_argument('--gpu', action='store_true',
                        help='run OCR on the graphics card (Windows with onnxruntime-directml), else on the processor')


def use_gpu(wanted=True):
    """Turn graphics card OCR on or off for this process, and choose the card afresh at the next engine."""
    _gpu.update(asked=wanted, params=None)


def graphics_cards():
    """(number, name, dedicated memory) of each hardware card, numbered as DirectML numbers them (Windows)."""
    import ctypes
    from ctypes import wintypes
    import uuid

    class Description(ctypes.Structure):  # DXGI_ADAPTER_DESC1
        _fields_ = [('name', ctypes.c_wchar * 128), ('ids', wintypes.UINT * 4), ('memory', ctypes.c_size_t),
                    ('system', ctypes.c_size_t), ('shared', ctypes.c_size_t), ('luid', wintypes.DWORD * 2),
                    ('flags', wintypes.UINT)]

    def method(pointer, index, *types):
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[index])

    iid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID('770aae78-f26f-4dba-a829-253c83d1b387').bytes_le)
    factory = ctypes.c_void_p()
    if ctypes.WinDLL('dxgi').CreateDXGIFactory1(iid, ctypes.byref(factory)) != 0:
        raise OSError('the graphics cards could not be listed')
    cards = []
    try:
        for number in range(16):
            adapter = ctypes.c_void_p()
            if method(factory, 12, wintypes.UINT, ctypes.c_void_p)(factory, number, ctypes.byref(adapter)) != 0:
                break  # no more adapters
            description = Description()
            failed = method(adapter, 10, ctypes.c_void_p)(adapter, ctypes.byref(description))
            method(adapter, 2)(adapter)  # Release
            if not failed and not description.flags & 2:  # 2: a software renderer, not a card
                cards.append((number, description.name, description.memory))
    finally:
        method(factory, 2)(factory)
    return cards


def choose_card():
    """(number, name) of the card to use: MARKDOWN_OCR_GPU_CARD, else the one with the most memory of its own,
    which on a laptop with two is the separate card rather than the one built into the processor."""
    import os
    asked = os.environ.get('MARKDOWN_OCR_GPU_CARD', '').strip()
    try:
        cards = graphics_cards()
    except (OSError, AttributeError, ValueError):
        cards = None
    if asked:
        if not asked.isdigit() or (cards is not None and int(asked) not in [card[0] for card in cards]):
            listed = ', '.join(f'{number} = {name}' for number, name, _ in cards or []) or 'none listed'
            raise ValueError(f'MARKDOWN_OCR_GPU_CARD={asked} is not one of the cards ({listed})')
        return int(asked), next((name for number, name, _ in cards or [] if number == int(asked)), f'card {asked}')
    if cards is None:
        return 0, 'card 0'
    if not cards:
        raise ValueError('no graphics card was found')
    number, name, _ = max(cards, key=lambda card: card[2])
    return number, name


def plain_card_settings():
    """RapidOCR hands its own settings object for the card to onnxruntime, which takes only a plain dict and
    otherwise reads on the processor. Make the library hand over a dict."""
    try:
        from rapidocr.inference_engine.onnxruntime.provider_config import ProviderConfig
    except ImportError:
        return
    original = ProviderConfig.dml_ep_cfg
    if not getattr(original, 'plain', False):
        def settings(self):
            return dict(original(self))
        settings.plain = True
        ProviderConfig.dml_ep_cfg = settings


def gpu_params():
    """RapidOCR settings that run it on a graphics card through DirectML; {} to stay on the processor.
    The card is chosen once, and what was chosen (or why none) is said once."""
    import os
    if not (_gpu['asked'] or os.environ.get('MARKDOWN_OCR_GPU') == '1'):
        return {}
    if _gpu['params'] is None:
        _gpu['params'] = {}
        try:
            if sys.platform != 'win32':
                raise ValueError('it needs Windows')
            import onnxruntime
            if 'DmlExecutionProvider' not in onnxruntime.get_available_providers():
                raise ValueError('onnxruntime-directml is not installed (see "Graphics card OCR" in docs/guide.md)')
            number, name = choose_card()
        except (ImportError, ValueError) as exc:
            print(f'Graphics card OCR is not available: {exc}. Using the processor.', file=sys.stderr)
        else:
            plain_card_settings()
            _gpu['params'] = {'EngineConfig.onnxruntime.use_dml': True,
                              'EngineConfig.onnxruntime.dml_ep_cfg': {'device_id': number},
                              # A card reads 16 lines at once faster than the library's 6, and as well.
                              'Rec.rec_batch_num': 16, 'Cls.cls_batch_num': 16}
            print(f'Graphics card OCR: using {name}.', file=sys.stderr)
    return _gpu['params']


def drop_gpu(reason):
    _gpu['params'] = {}
    print(f'Graphics card OCR failed ({reason}). Using the processor.', file=sys.stderr)


def build(rapidocr_class, params=None):
    """A wrapped engine, on the graphics card when that was asked for and can be done."""
    params = params or {}
    card = gpu_params()
    if not card:
        return Engine(rapidocr_class(params=params) if params else rapidocr_class())

    def on_processor():
        return rapidocr_class(params=params) if params else rapidocr_class()

    try:
        engine = rapidocr_class(params={**params, **card})
    except Exception as exc:  # noqa: BLE001 - whatever the driver raises, the processor still reads
        drop_gpu(type(exc).__name__)
        return Engine(on_processor())
    return Engine(engine, on_processor)


def load_engine():
    """A new OCR engine; OcrNotInstalled when the optional package is absent.

    Calling it returns `(lines, None)` with lines as `[box, text, score]` (None when nothing was read),
    and `flipped` is the share of lines the angle classifier turned upside-up in the last call.
    """
    if _remote:
        return _remote('small')
    try:
        from rapidocr import RapidOCR
    except ImportError:
        if installed():
            raise  # installed but broken: keep the real error
        raise OcrNotInstalled() from None
    # a stand-in without the library's classifier step (the tests' fake engines) is used as it is
    if not hasattr(RapidOCR, 'cls_and_rotate'):
        return RapidOCR()
    engine = build(RapidOCR)
    from rapidocr.utils.log import logger
    logger.setLevel('ERROR')  # the library reports every model it loads
    return engine


MEDIUM_FILES = ('PP-OCRv6_det_medium.onnx', 'PP-OCRv6_rec_medium.onnx')
_medium = []
_medium_failed = []  # set once the medium engine could not be built (for example no network)


def medium_ready():
    """True when the larger PP-OCRv6 medium model may be used: its files are already in the library's model
    folder (put there by a first run with MARKDOWN_OCR_MEDIUM=1, which downloads them, about 140 MB);
    MARKDOWN_OCR_MEDIUM=0 turns it off."""
    import os
    if os.environ.get('MARKDOWN_OCR_MEDIUM') == '0':  # switched off (the tests use fake engines)
        return False
    if os.environ.get('MARKDOWN_OCR_MEDIUM') == '1':
        return installed()
    if not installed():
        return False
    import rapidocr
    from pathlib import Path
    folder = Path(rapidocr.__file__).parent / 'models'
    return all((folder / name).exists() for name in MEDIUM_FILES)


def medium_engine():
    """The OCR engine with the medium models, built once and kept (about 1.3 GB at its peak on a large page)."""
    if _remote:
        return _remote('medium')
    if _medium_failed:
        raise _medium_failed[0]  # do not retry the download on every scanned page
    if not _medium:
        from rapidocr import ModelType, OCRVersion, RapidOCR
        try:
            engine = build(RapidOCR, {'Det.model_type': ModelType.MEDIUM, 'Det.ocr_version': OCRVersion.PPOCRV6,
                                      'Rec.model_type': ModelType.MEDIUM, 'Rec.ocr_version': OCRVersion.PPOCRV6})
        except Exception as error:  # noqa: BLE001 - remember the failure for the life of the process
            _medium_failed.append(error)
            raise
        from rapidocr.utils.log import logger
        logger.setLevel('ERROR')
        _medium.append(engine)
    return _medium[0]


# A picture whose longer side is more than this many times its shorter side is padded with white (at the
# right or bottom, so every position stays unchanged). The text finder enlarges the shorter side to 736 px,
# so a hair-thin picture (2 x 634 px) became a multi-gigabyte array and exhausted memory.
MAX_ASPECT = 8
# Pictures with a side under this are padded to it: the models fail on slivers of a few pixels.
MIN_SIDE = 32


def bounded_picture(picture):
    """The picture, padded with white so neither its shape nor its aspect ratio can blow up memory."""
    import numpy
    height, width = picture.shape[:2]
    new_height = max(height, MIN_SIDE, -(-width // MAX_ASPECT))
    new_width = max(width, MIN_SIDE, -(-height // MAX_ASPECT))
    if (new_height, new_width) == (height, width):
        return picture
    blank = numpy.full((new_height, new_width, *picture.shape[2:]), 255, dtype=picture.dtype)
    blank[:height, :width] = picture
    return blank


class Engine:
    """The RapidOCR engine with bounded memory use and the older call and result format."""
    def __init__(self, engine, on_processor=None):
        """`on_processor` builds the same engine for the processor, for an `engine` that is on a graphics card."""
        self.flipped, self.on_processor = None, on_processor
        self.wrap(engine)

    def wrap(self, engine):
        self.engine = engine
        classify = getattr(engine, 'cls_and_rotate', None)
        if classify is not None:
            def counted(crops):
                turned, result = classify(crops)
                labels = result.cls_res or []
                threshold = getattr(getattr(engine, 'text_cls', None), 'cls_thresh', .9)
                self.flipped = (sum(1 for label, score in labels if '180' in str(label) and score > threshold) / len(labels)
                                if labels else None)
                return turned, result
            engine.cls_and_rotate = counted

    def run(self, picture, **options):
        """One call of the library; a graphics card that fails is left for the processor."""
        try:
            result = self.engine(picture, **options)
        except Exception as exc:  # noqa: BLE001 - driver crashes and out of memory come in many types
            if self.on_processor is None:
                raise
            failed, on_processor, self.on_processor = self.engine, self.on_processor, None
            try:
                self.wrap(on_processor())
                result = self.engine(picture, **options)
            except Exception:  # the picture fails on the processor too: the card was not the trouble
                self.engine, self.on_processor = failed, on_processor
                raise
            drop_gpu(type(exc).__name__)
        if self.on_processor is not None and self.left_the_card():
            self.on_processor = None
            drop_gpu('the runtime could not start it')
        return result

    def left_the_card(self):
        """True when onnxruntime itself moved a model to the processor, which it does without raising."""
        for part in ('text_det', 'text_rec'):
            session = getattr(getattr(getattr(self.engine, part, None), 'session', None), 'session', None)
            if session is not None and session.get_providers()[0] != 'DmlExecutionProvider':
                return True
        return False

    def __call__(self, picture):
        import numpy
        self.flipped = None
        if isinstance(picture, (str, bytes)) or hasattr(picture, 'read') or hasattr(picture, '__fspath__'):
            picture = self.load(picture)
        elif not isinstance(picture, numpy.ndarray):
            picture = numpy.asarray(picture)
        if picture.ndim < 2 or min(picture.shape[:2]) < 1:
            return None, None
        # The library keeps these switches from one call to the next, so line() would leave text finding off.
        result = self.run(bounded_picture(picture), use_det=True, use_cls=True, use_rec=True)
        if getattr(result, 'txts', None) is None or getattr(result, 'boxes', None) is None or len(result.txts) == 0:
            return None, None
        return [[box.tolist(), text, float(score)] for box, text, score in zip(result.boxes, result.txts, result.scores)], None

    def line(self, picture):
        """(text, score) of a picture of one line of text, read without looking for text in it first."""
        result = self.run(bounded_picture(picture), use_det=False, use_cls=False)
        texts = getattr(result, 'txts', None)
        return (texts[0], float(result.scores[0])) if texts else ('', 0.0)

    def upright(self, picture):
        """(text, score) of one line already cut out, read as it stands: not turned over first."""
        result = self.run(picture, use_det=False, use_cls=False, use_rec=True)
        texts = getattr(result, 'txts', None)
        return (texts[0], float(result.scores[0])) if texts else ('', 0.0)

    def load(self, source):
        from rapidocr.utils.load_image import LoadImage
        return LoadImage()(source)
