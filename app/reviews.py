"""Structured learning events and atomic state/queue/log transactions; no Qt."""
from copy import deepcopy
from uuid import uuid4
try:
    from . import scheduler as sch
except ImportError:
    import scheduler as sch

CONTRACT_VERSION = 2


def validate_input(value):
    result = deepcopy(value)
    for field in ('review_id', 'presentation_id', 'word_key', 'book_id', 'content_revision'):
        if not isinstance(result.get(field), str) or not result[field]:
            raise ValueError('缺少有效作答字段：' + field)
    mode, feedback = result.get('mode'), result.get('ui_feedback')
    if mode not in ('brush', 'choice') or feedback not in ('known', 'fuzzy', 'unknown'):
        raise ValueError('学习模式或反馈无效')
    if mode == 'choice' and feedback == 'fuzzy':
        raise ValueError('四选一不支持模糊反馈')
    if result.get('hint_exposure_before_answer') is not False:
        raise ValueError('作答前已展示答案，不能作为正式复习')
    if type(result.get('expected_state_revision')) is not int:
        raise ValueError('缺少词状态版本')
    correctness, source = result.get('observed_correctness'), result.get('response_source')
    if mode == 'brush':
        if correctness != 'not_observed' or source not in ('self_report', 'correction'):
            raise ValueError('刷词应记录真实自评来源')
        if result.get('chosen_index') is not None or result.get('correct_index') is not None:
            raise ValueError('刷词不能伪造选项')
    else:
        chosen, correct = result.get('chosen_index'), result.get('correct_index')
        if type(correct) is not int or correct not in range(4):
            raise ValueError('正确选项无效')
        if source == 'explicit_unknown':
            if chosen is not None or correctness != 'not_observed' or feedback != 'unknown':
                raise ValueError('主动不认识不得伪造选项')
        elif source in ('choice_answer', 'correction'):
            if type(chosen) is not int or chosen not in range(4):
                raise ValueError('所选选项无效')
            expected = 'correct' if chosen == correct else 'incorrect'
            if correctness != expected:
                raise ValueError('正误与选项不一致')
            if source != 'correction' and feedback != ('known' if expected == 'correct' else 'unknown'):
                raise ValueError('反馈与选项不一致')
        else:
            raise ValueError('四选一来源无效')
    if source == 'correction' and feedback != 'unknown':
        raise ValueError('本版只支持改判不认识')
    result['answered_at'] = sch.utc(result['answered_at']).isoformat()
    result['task_type'] = 'core_meaning'
    return result


def rating_for(value):
    return {'known': sch.Rating.Good, 'fuzzy': sch.Rating.Hard,
            'unknown': sch.Rating.Again}[value['ui_feedback']]


def _transaction(progress, engine, action, save):
    states, record = dict(engine.states), deepcopy(engine.record)
    log = progress.setdefault('review_log', [])
    before_log = list(log)
    try:
        result = action(log)
        save()
        return result
    except Exception:
        engine.states.clear()
        engine.states.update(states)
        engine.record.clear()
        engine.record.update(record)
        log[:] = before_log
        raise


def _find(log, review_id):
    return next((event for event in reversed(log)
                 if event['review_id'] == review_id and event['effective']), None)


def _apply(engine, item, request, log, original_plan=None):
    key = request['word_key']
    if key != item['w']['w'] or request['presentation_id'] != item.get('presentation_id'):
        raise ValueError('回答不属于当前题目')
    revision = (engine.states.get(key) or {}).get('revision', 0)
    if request['expected_state_revision'] != revision:
        raise ValueError('单词状态已更新，请重新取题')
    before = deepcopy(engine.states.get(key))
    queue_before = deepcopy(engine.record)
    mode = request.get('memory_mode', engine.memory_mode)
    # A correction must replay the original plan even after a preference change.
    model = engine.scheduler or sch.MODEL
    if original_plan:
        model = sch.configured_model(original_plan['retention'], original_plan.get('parameters'))
    after = engine.answer(item, request['ui_feedback'], sch.utc(request['answered_at']),
                          memory_mode=mode, scheduler=model)
    applied = bool(after.get('fsrs_card'))
    event = dict(request, request=deepcopy(request), effective=True, supersedes=None,
                 feedback_contract_version=CONTRACT_VERSION,
                 scheduler_rating=rating_for(request).name if applied else None,
                 scheduler_applied=applied,
                 scheduler_version='simple-v1' if mode == 'simple' else sch.SCHEDULER_VERSION,
                 parameter_version='ladder-v1' if mode == 'simple' else sch.parameter_version(model),
                 state_before=before, state_after=deepcopy(after),
                 queue_before=queue_before, queue_after=deepcopy(engine.record))
    if mode is not None:
        event['memory_mode'] = mode
        plan = {'retention': round(model.desired_retention * 100)}
        if model.parameters != sch.MODEL.parameters:
            plan['parameters'] = list(model.parameters)
        event['fsrs_plan'] = plan
    log.append(event)
    return event


def submit_review(progress, engine, item, review_input, save):
    request = validate_input(review_input)
    if (progress.get('states') is not engine.states
            or progress.get('study_records', {}).get(request['book_id']) is not engine.record):
        raise ValueError('词书与当前学习队列不一致')
    if request['response_source'] == 'correction':
        raise ValueError('改判必须走 correct_review')
    log = progress.setdefault('review_log', [])
    matching = [event for event in log if event['review_id'] == request['review_id']]
    if matching:
        last = matching[-1]
        if last['effective'] and last['request'] == request:
            return last
        raise ValueError('作答 ID 已使用，不能覆盖或重新激活')
    return _transaction(progress, engine, lambda log: _apply(engine, item, request, log), save)


def correct_review(progress, engine, review_id, save):
    log = progress.setdefault('review_log', [])
    original = _find(log, review_id)
    if not original or original['ui_feedback'] not in ('known', 'fuzzy'):
        raise ValueError('当前回答不能改判')
    if progress.get('study_records', {}).get(original['book_id']) is not engine.record:
        raise ValueError('改判不属于当前词书')
    if original is not next((e for e in reversed(log) if e['effective']), None):
        raise ValueError('只能改判最近一次回答')
    key = original['word_key']
    if engine.states.get(key) != original['state_after']:
        raise ValueError('该词已有后续复习，不能改判旧回答')
    def apply(log):
        if original['state_before'] is None:
            engine.states.pop(key, None)
        else:
            engine.states[key] = deepcopy(original['state_before'])
        engine.record.clear()
        engine.record.update(deepcopy(original['queue_before']))
        item = engine._item(key, engine.record['current']['kind'])
        request = dict(original['request'], ui_feedback='unknown', response_source='correction')
        if 'memory_mode' in original:
            request['memory_mode'] = original['memory_mode']
        request = validate_input(request)
        position = log.index(original)
        log[position] = dict(original, effective=False)
        revised = _apply(engine, item, request, log, original.get('fsrs_plan'))
        revised['supersedes'] = position
        revised['corrected_at'] = sch.utc().isoformat()
        return revised
    return _transaction(progress, engine, apply, save)


def undo_review(progress, engine, review_id, save):
    original = _find(progress.setdefault('review_log', []), review_id)
    if not original:
        raise ValueError('没有可撤销回答')
    if progress.get('study_records', {}).get(original['book_id']) is not engine.record:
        raise ValueError('撤销不属于当前词书')
    if original is not next((e for e in reversed(progress['review_log']) if e['effective']), None):
        raise ValueError('只能撤销最近一次回答')
    if engine.states.get(original['word_key']) != original['state_after']:
        raise ValueError('该词已有后续复习，不能撤销')
    def apply(log):
        key = original['word_key']
        if original['state_before'] is None:
            engine.states.pop(key, None)
        else:
            engine.states[key] = deepcopy(original['state_before'])
        engine.record.clear()
        engine.record.update(deepcopy(original['queue_before']))
        engine.record['current']['presentation_id'] = uuid4().hex
        log[log.index(original)] = dict(original, effective=False, undone_at=sch.utc().isoformat())
        return original
    return _transaction(progress, engine, apply, save)
