#!/usr/bin/env python3
"""Oráculo semiautomático: el motor pregunta, alguien responde con evidencia.

Tres reglas ACT aprobadas (qt1vmo, c4a8a4, 0va7u6) y la propuesta b49b2e exigen juzgar el contenido
y ningún motor automático las decide. La auditoría estática las saca como
preguntas (informe['questions'], separadas de los hallazgos y fuera de la
nota). Este módulo registra las respuestas en un registro sellado
`a11y-oracle/1` y vuelve a derivar los resultados para detectar manipulación.

Reglas de honestidad:
  - passed / failed SOLO si la respuesta cita un question_id del informe y
    trae una observación no vacía y distinta del nombre accesible (o del
    título): una observación que se limita a repetir el texto no miró nada.
  - Una respuesta que trae la clave `expected` se rechaza: vendría del
    fichero de casos oficiales, y el oráculo juzga lo que alguien vio, nunca
    lo que un caso espera.
  - Sin respuesta, observación vacía o repetida, respuesta inválida o dos
    respuestas contradictorias: cantTell.

El registro es evidencia, nunca conformidad: no decide por sí solo, no
firma y no entra en la nota. Declara el alcance de su propio sello en
`binding` (sellado con el resto): cubre la huella del HTML decodificado (source_sha256)
y el contenido de las preguntas; los bytes remotos de las imágenes pueden
cambiar con independencia del DOM.
"""

import hashlib
import json
import re
from datetime import datetime, timezone

from . import a11yi18n

ORACLE_FORMAT = 'a11y-oracle/1'
MODE = 'semiAuto'
ANSWERS = ('yes', 'no')
RESULTS = ('passed', 'failed', 'cantTell')

_OR = a11yi18n.pair('oraclerec')


def _note(lang, key):
    return _OR.get(lang, _OR['en']).get(key, key)


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      default=str).encode('utf-8')


def _fold(text):
    """Texto comparable: sin espacio de sobra, sin mayúsculas y sin signos."""
    return ''.join(ch for ch in ' '.join(str(text or '').split()).casefold()
                   if ch.isalnum())


def _echo(question):
    """Lo que la observación no puede limitarse a repetir: el nombre accesible
    juzgado o, en la pregunta del título, el propio título."""
    if question.get('signal') == 'title_descriptive':
        return _fold(question.get('title'))
    return _fold(question.get('accessible_name'))


def _judge(questions, answers, answered_by):
    """Resultados por pregunta, en el orden del informe.

    Devuelve (resultados, respuestas_rechazadas, respuestas_sin_pregunta): las
    rechazadas son las que traen `expected` y las sin pregunta las que citan
    un question_id que el informe no contiene."""
    by_id, seen = {}, set()
    for question in questions:
        if not isinstance(question, dict) or not isinstance(question.get('question_id'), str) \
                or not question['question_id'] or question['question_id'] in seen:
            continue
        seen.add(question['question_id'])
        by_id[question['question_id']] = question
    given, rejected, unmatched = {}, [], []
    for item in answers:
        if not isinstance(item, dict):
            continue
        qid = item.get('question_id')
        if not isinstance(qid, str) or qid not in by_id:
            unmatched.append(qid if isinstance(qid, str) else None)
        elif 'expected' in item:
            rejected.append(qid)
        else:
            given.setdefault(qid, []).append(item)
    results = []
    for qid, question in by_id.items():
        result = {'question_id': qid, 'rule': question.get('rule'),
                  'criterion': question.get('criterion'), 'signal': question.get('signal'),
                  'selector': question.get('selector'), 'result': 'cantTell',
                  'reason': 'expected_present' if qid in rejected else 'no_answer',
                  'answer': None, 'observation': '',
                  'mode': MODE, 'answered_by': answered_by, 'question': question}
        judged = []
        for item in given.get(qid, []):
            answer = _fold(item.get('answer'))
            raw_observation = item.get('observation')
            observation = ' '.join(raw_observation.split()) if isinstance(raw_observation, str) else ''
            if answer not in ANSWERS:
                judged.append(('invalid_answer', None, ''))
            elif not _fold(observation):
                judged.append(('empty_observation', answer, ''))
            elif _fold(observation) == _echo(question):
                judged.append(('observation_repeats_name', answer, observation))
            else:
                judged.append(('answered', answer, observation))
        valid = [j for j in judged if j[0] == 'answered']
        if valid:
            reason, answer, observation = valid[0]
            # dos respuestas que dicen lo contrario no son evidencia de nada
            if len({a for _r, a, _o in valid}) > 1:
                result.update(reason='conflicting_answers', answer=answer,
                              observation=observation)
            else:
                result.update(result='passed' if answer == 'yes' else 'failed',
                              reason=reason, answer=answer, observation=observation)
        elif judged:
            result.update(reason=judged[0][0], answer=judged[0][1],
                          observation=judged[0][2])
        results.append(result)
    return results, rejected, unmatched


def _summary(results):
    return {r: sum(1 for x in results if x['result'] == r) for r in RESULTS}


def _evidence_error(subject, questions):
    if not isinstance(questions, list):
        return 'no_questions'
    seen = set()
    for question in questions:
        qid = question.get('question_id') if isinstance(question, dict) else None
        if not isinstance(qid, str) or not qid.strip() or qid in seen:
            return 'bad_question_id'
        seen.add(qid)
    sha = subject.get('source_sha256') if isinstance(subject, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{64}', sha):
        return 'bad_source'
    return None


def oracle(report, answers, lang='en', answered_by='human', resource_digests=None):
    """Preguntas de un informe + respuestas → registro sellado a11y-oracle/1.

    `answers`: [{question_id, answer: yes|no, observation}]. Cada pregunta del
    informe recibe una entrada con su resultado; `answered_by` dice quién
    miró el contenido (una persona, un agente con visión, un nombre)."""
    lang = lang if lang in ('es', 'pt-BR') else 'en'
    if not isinstance(report, dict) or not isinstance(report.get('questions'), list):
        return {'error': _note(lang, 'no_questions')}
    from .a11yaudit import unmeasured_report
    if unmeasured_report(report):
        return {'error': _note(lang, 'unmeasured_report')}
    questions = report['questions']
    problem = _evidence_error(report, questions)
    if problem:
        if not questions and 'source_sha256' not in report and not answers:
            # Preserve the empty summary for callers with no evidence to seal.
            return {'summary': _summary([]), 'results': [], 'note': _note(lang, problem)}
        return {'error': _note(lang, problem)}
    digests = resource_digests if isinstance(resource_digests, dict) else None
    if digests:
        clean = {str(u): str(h) for u, h in digests.items()
                   if isinstance(u, str) and u and isinstance(h, str)
                   and len(h) == 64 and h == h.lower() and all(c in '0123456789abcdef' for c in h)}
        if len(clean) != len(digests):
            return {'error': _note(lang, 'bad_digest')}
        digests = dict(sorted(clean.items()))
    else:
        digests = None
    answers = [a for a in (answers if isinstance(answers, list) else []) if isinstance(a, dict)]
    answered_by = ' '.join(str(answered_by or 'human').split())[:120] or 'human'
    results, rejected, unmatched = _judge(questions, answers, answered_by)
    from .server import VERSION   # lazy: server imports this module
    record = {
        'format': ORACLE_FORMAT,
        'engine_version': VERSION,
        'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'lang': lang,
        'mode': MODE,
        'answered_by': answered_by,
        'subject': {'url': report.get('url'), 'mode': report.get('mode'),
                    'source_sha256': report.get('source_sha256')},
        # alcance del sello, sellado él mismo: HTML + preguntas; con huellas
        # de recursos, también los bytes que el revisor vio ese día (la
        # verificación en vivo los re-descarga y acusa la deriva)
        'binding': _note(lang, 'binding_resources' if digests else 'binding'),
        'questions': questions,
        'answers': answers,
        'results': results,
        'summary': _summary(results),
        **({'resource_digests': digests} if digests else {}),
        'rejected_answers': rejected,
        'unmatched_answers': unmatched,
        'note': _note(lang, 'note'),
    }
    for key in ('questions_truncated', 'heading_questions_truncated', 'redundant_questions_truncated'):
        omitted = report.get(key)
        if type(omitted) is int and omitted > 0:
            record[key] = omitted
    record['sha256'] = hashlib.sha256(_canonical(record)).hexdigest()
    return record


def verify_record(record, lang='en'):
    """Vuelve a derivar los resultados desde las preguntas y respuestas
    guardadas y comprueba el sello.

    Devuelve {'status': 'verified'|'tampered'|'invalid', ...}: `tampered`
    significa que el sello ya no cubre el registro o que los resultados
    guardados no se desprenden de lo guardado; `invalid`, que no es un
    registro a11y-oracle/1."""
    lang = lang if lang in ('es', 'pt-BR') else 'en'
    if not isinstance(record, dict) or record.get('format') != ORACLE_FORMAT \
            or not isinstance(record.get('sha256'), str):
        return {'status': 'invalid', 'note': _note(lang, 'bad_format')}
    body = {k: v for k, v in record.items() if k != 'sha256'}
    sha_ok = hashlib.sha256(_canonical(body)).hexdigest() == record['sha256']
    if sha_ok:
        problem = _evidence_error(record.get('subject'), record.get('questions'))
        if problem:
            return {'status': 'invalid', 'note': _note(lang, problem)}
    reproducible, recomputed = False, None
    if isinstance(record.get('questions'), list) and isinstance(record.get('answers'), list):
        results, rejected, unmatched = _judge(record['questions'], record['answers'],
                                              record.get('answered_by'))
        recomputed = _summary(results)
        reproducible = (results == record.get('results')
                        and rejected == record.get('rejected_answers')
                        and unmatched == record.get('unmatched_answers')
                        and recomputed == record.get('summary'))
    if sha_ok and reproducible:
        return {'status': 'verified', 'sha256': record['sha256'],
                'summary': record.get('summary')}
    return {'status': 'tampered', 'sha_intact': sha_ok,
            'results_reproducible': reproducible, 'recomputed': recomputed,
            'note': _note(lang, 'tampered')}


def verify_record_live(record, lang='en', timeout=10):
    """verify_record + comprobación EN VIVO de las huellas de recursos.

    Solo tiene sentido para registros sellados con `resource_digests`: re-
    descarga cada URL sellada (una petición, timeout corto, fallo blando) y
    compara el hash de los bytes actuales con el sellado. La deriva NO rompe
    el sello (lo sellado era el HTML y las preguntas; el veredicto no cambia):
    se declara en `drift` con ambas huellas y en el texto de la nota, para que
    el registro deje de leerse limpio cuando lo que hay en la URL ya no es lo
    que se revisó. Lo inalcanzable se declara en `unreachable`, jamás inventado.
    Registros sin huellas: idéntico a verify_record, sin afirmaciones nuevas."""
    lang = lang if lang in ('es', 'pt-BR') else 'en'
    base = verify_record(record, lang)
    if base.get('status') != 'verified':
        return base
    digests = record.get('resource_digests') if isinstance(record, dict) else None
    if not isinstance(digests, dict) or not digests:
        return base
    import urllib.request
    # M-15 (auditoría 24-dic): el registro puede venir de una fuente que no
    # es de confianza — allowlist http/https (file:// era un oráculo de
    # ficheros locales: devolvía el hash real de un disco ajeno), tope de
    # 20 MB por recurso y el interruptor de operador
    # A11Y_FORBID_PRIVATE_ORIGIN (el flujo local documentado sigue
    # funcionando por defecto).
    # P2-1 (auditoría 24-dic segunda): el interruptor usa la MISMA
    # semántica que el resto del motor (_forbid_private; antes solo el
    # literal '1') y la descarga pasa por _OPENER: un salto 302 a otro
    # netloc privado se corta SIEMPRE, no solo con el flag (antes urlopen
    # directo seguía el salto y traía el contenido interno).
    from os import environ as _env
    from urllib.parse import urlsplit as _urlsplit
    from .a11yaudit import _OPENER, _forbid_private, _redirect_to_private
    _forbid = _forbid_private()
    _MAX_LIVE_BYTES = 20_000_000
    drift, unreachable = [], []
    for url, sealed in sorted(digests.items()):
        if not isinstance(url, str) or _urlsplit(url).scheme not in ('http', 'https'):
            unreachable.append(url if isinstance(url, str) else str(url))
            continue
        if _forbid and _redirect_to_private(url):
            unreachable.append(url)
            continue
        try:
            with _OPENER.open(url, timeout=timeout) as resp:
                data = resp.read(_MAX_LIVE_BYTES + 1)
            if len(data) > _MAX_LIVE_BYTES:
                unreachable.append(url)
                continue
            current = hashlib.sha256(data).hexdigest()
        except Exception:  # noqa: BLE001 — red, DNS, timeout: se declara, no se adivina
            unreachable.append(url)
            continue
        if current != sealed:
            drift.append({'url': url, 'sealed_sha256': sealed,
                          'fetched_sha256': current})
    out = dict(base)
    out['drift'] = drift
    if drift:
        out['note'] = _note(lang, 'drift_detected')
    if unreachable:
        out['unreachable'] = unreachable
    return out
