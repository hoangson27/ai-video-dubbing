"""Bounded local language evidence selected from installed language support."""
import unicodedata
from functools import lru_cache


def _unavailable(error):
    from .providers import LanguageValidationUnavailable
    raise LanguageValidationUnavailable('Chưa kiểm tra được ngôn ngữ. Hãy chạy Thiết lập tự động hoặc rà soát lời đọc.') from error


@lru_cache(maxsize=1)
def language_catalog():
    try:
        from lingua import Language
        return {language.iso_code_639_1.name.lower(): language for language in Language.all()}
    except (ImportError, RuntimeError, ValueError) as error:
        _unavailable(error)


@lru_cache(maxsize=1)
def latin_detector():
    try:
        from lingua import LanguageDetectorBuilder
        return LanguageDetectorBuilder.from_all_languages_with_latin_script().with_low_accuracy_mode().build()
    except (ImportError, RuntimeError, ValueError) as error:
        _unavailable(error)


@lru_cache(maxsize=8)
def _target_pair(language):
    from lingua import LanguageDetectorBuilder
    catalog = language_catalog()
    return LanguageDetectorBuilder.from_languages(catalog['vi'], catalog[language]).build()


def language_code(language):
    iso = getattr(language, 'iso_code_639_1', None)
    if iso is not None:
        return iso.name.lower()
    name = getattr(language, 'name', '')
    return next((code for code, item in language_catalog().items() if item.name == name), '')


def discovery_scores(text, detector=None):
    detector = detector or latin_detector()
    return tuple((language_code(row.language), row.value)
                 for row in detector.compute_language_confidence_values(text))


@lru_cache(maxsize=4096)
def language_evidence(text, source_language='auto', discovery=None):
    """Compare Vietnamese with a known source or a discovered foreign candidate.

    Discovery covers the installed Latin-script language catalog. Other scripts
    are checked separately as unsupported Vietnamese speech characters. Short
    and unsupported source cases remain uncertain rather than assumed valid.
    """
    text = unicodedata.normalize('NFC', text).strip()[:2000]
    catalog = language_catalog()
    scores = discovery if discovery is not None else discovery_scores(text)
    best, best_score = max(scores, key=lambda item: item[1], default=('', 0))
    source_language = source_language.lower().split('-')[0] if isinstance(source_language, str) else 'auto'

    def compare(code):
        if code == 'vi':
            return 0.0, 1.0
        values = {language_code(item.language): item.value
                  for item in _target_pair(code).compute_language_confidence_values(text)}
        return values.get(code, 0), values.get('vi', 0)

    candidate = best
    confidence, vietnamese = (0.0, 0.0)
    if source_language in catalog and source_language != 'vi':
        confidence, vietnamese = compare(source_language)
        if confidence >= .90 and vietnamese <= .10:
            candidate = source_language
    if candidate == best and candidate in catalog:
        confidence, vietnamese = compare(candidate)
    return {'language': candidate, 'confidence': confidence, 'vietnamese': vietnamese,
            'discovery_confidence': best_score, 'discovered_language': best,
            'source_supported': source_language in catalog}
