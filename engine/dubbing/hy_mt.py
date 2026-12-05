"""Bounded direct translation prompts for local Hy-MT models."""
from .consistency import translation_profile
from .text_profile import term_in_source

DEFAULT_MODEL = 'hy-mt3:1.8b-q8_0'
PROMPT_VERSION = 'hy-mt-direct-1'


def uses_direct_translation(name):
    leaf = name.rsplit('/', 1)[-1].lower()
    return leaf.startswith(('hy-mt3:', 'hy-mt3-', 'hy-mt3_', 'hy-mt3.'))


def payload(model, mode, cue, options, repeat_penalty, *, repair_issue=None, context=(), spoken_budget=None,
            tight_dubbing=False):
    profile = translation_profile(options)
    text_profile = profile.pop('text_profile', None)
    instructions = [
        'Preserve meaning, names, quantities, negation and speaker roles. Do not add actions or omit fragments.',
        'Use natural Vietnamese with a neutral explanatory tone. Use tôi/bạn consistently for the speaker/listener unless an addressing preference is provided.',
    ]
    if options.get('style'):
        instructions.append('Style preference: ' + options['style'])
    if options.get('glossary'):
        instructions.append('Glossary:\n' + options['glossary'])
    if profile.get('character_names'):
        instructions.append('Character names:\n' + profile['character_names'])
    if profile.get('addressing'):
        instructions.append('Addressing preference:\n' + profile['addressing'])
    if text_profile:
        if text_profile['topic']:
            instructions.append('Topic: ' + text_profile['topic'])
        terms, used = [], 0
        for term in text_profile['terms']:
            if not term['translation'] or not term_in_source(term['source'], cue['text']):
                continue
            length = len(term['source']) + len(term['translation'])
            if used + length <= 1200:
                terms.append(f"{term['source']} translates to {term['translation']}")
                used += length
            if len(terms) == 12:
                break
        if terms:
            instructions.append('Reference the following translations:\n' + '\n'.join(terms))
    if repair_issue:
        instructions.append('Required correction: ' + repair_issue[:240])
    if spoken_budget is not None:
        instructions.append(
            f'For timed dubbing, aim for no more than {spoken_budget} Vietnamese space-separated words. '
            'Use brief spoken phrasing. Remove hesitation and redundant wording while keeping every distinct meaning. '
            'If the budget would change the meaning, preserve the meaning.')
    if context:
        # Context is opt-in for an explicit single-cue retranslation. Fresh
        # translation keeps each cue independent, as in the verified recipe.
        excerpts = [row.get('translation') or row['text'] for row in context]
        instructions.append('[Background Information]\n' + '\n'.join(excerpts))
    # Hy-MT treats everything after the translation directive as source. Keep
    # all preferences/background before that final directive, as in its
    # verified plain translation recipe, or it translates the instructions too.
    directive = ('Translate the following text into Vietnamese. Note that you should only output '
                 'the translated result without any additional explanation:\n\n')
    if spoken_budget is not None and tight_dubbing:
        directive = (f'Translate the following text into Vietnamese in at most {spoken_budget} words, '
                     'using brief spoken phrasing and keeping all facts. Only output the Vietnamese translation:\n\n')
    if context:
        directive = ('Please translate the following text into Vietnamese, taking the provided background information '
                     'into consideration. Only translate [Source Text], without repeating the background or explaining.\n\n[Source Text]\n')
    prompt = '\n\n'.join(instructions) + '\n\n' + directive + cue['text']
    output_tokens = max(512, min(2048, len(cue['text'].encode('utf-8'))))
    # UTF-8 bytes bound byte-fallback tokenization conservatively. Reserve room
    # for the chat template and output; never silently truncate source/profile.
    required = len(prompt.encode('utf-8')) + output_tokens + 128
    context_length = next((size for size in (2048, 4096, 8192) if size >= required), None)
    if context_length is None:
        raise ValueError(f"Đoạn {cue['id']} hoặc hồ sơ quá dài cho giới hạn model Hy-MT. Hãy chia đoạn hoặc rút gọn hồ sơ.")
    runtime = {'temperature': 0 if spoken_budget is not None else .7, 'top_p': .6, 'top_k': 20, 'repeat_penalty': repeat_penalty,
               'num_ctx': context_length, 'num_predict': output_tokens, 'seed': 20261204}
    if mode == 'cpu':
        runtime['num_gpu'] = 0
    return {'model': model, 'stream': False, 'keep_alive': '45s', 'options': runtime,
            'messages': [{'role': 'user', 'content': prompt}]}
