"""Real scheduler + queue + storage transactions, isolated temp profiles only."""
import json
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import scheduler as sch
import reviews
import storage
from study_queue import StudyQueue


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / 'progress.json')
        self.p = {'states': {}, 'study_records': {'book': {}}, 'review_log': [], 'memory_schema': 3}
        self.words = [{'w': c, 's': c} for c in 'abcdefg']
        self.q = StudyQueue(self.words, self.p['states'], self.p['study_records']['book'])

    def save(self):
        storage.atomic_save(self.path, self.p)

    def request(self, item, feedback='known', mode='brush', chosen=None, correct=None, clock=1000):
        return dict(review_id=item['presentation_id'], presentation_id=item['presentation_id'],
                    expected_state_revision=item['expected_state_revision'], word_key=item['w']['w'],
                    book_id='book', mode=mode, ui_feedback=feedback, content_revision='test-meaning',
                    observed_correctness=('not_observed' if mode == 'brush' or chosen is None else
                                          'correct' if chosen == correct else 'incorrect'),
                    response_source=('self_report' if mode == 'brush' else 'explicit_unknown' if chosen is None
                                     else 'choice_answer'), chosen_index=chosen, correct_index=correct,
                    hint_exposure_before_answer=False, answered_at=clock)

    def submit(self, feedback='known', mode='brush', chosen=None, correct=None, clock=1000):
        item = self.q.next(clock)
        request = self.request(item, feedback, mode, chosen, correct, clock)
        return reviews.submit_review(self.p, self.q, item, request, self.save)

    def test_simple_intervals_and_switch_back(self):
        self.q.memory_mode = 'simple'
        clock = 1000
        for level, delay in enumerate([600, 86400, 259200, 604800, 1296000, 2592000,
                                       5184000, 10368000, 10368000], start=1):
            event = self.submit(clock=clock)
            self.assertEqual(event['word_key'], 'a')
            self.assertEqual(event['state_after']['simple_level'], min(level, 8))
            self.assertEqual(event['state_after']['due'], clock + delay)
            clock += delay
        fuzzy = self.submit('fuzzy', clock=clock)['state_after']
        self.assertEqual(fuzzy['simple_level'], 8)
        self.assertEqual(fuzzy['due'], clock + 10368000)
        missed = self.submit('unknown', clock=fuzzy['due'])['state_after']
        self.assertEqual(missed['simple_level'], 6)
        self.assertEqual(missed['due'], fuzzy['due'] + 60)
        self.q.memory_mode = 'fsrs'
        next_event = self.submit(clock=missed['due'])
        self.assertEqual(next_event['state_before'], missed)
        self.assertEqual(next_event['scheduler_version'], sch.SCHEDULER_VERSION)
        sch.validate_state(next_event['state_after'])

    def test_last_word_legacy_retries_and_correction_after_switch(self):
        self.p['states']['a'] = sch.on_forget(None, 800)
        record = self.p['study_records']['book']
        record.update(pending={'a': 5}, new_count=1)
        self.q = StudyQueue(self.words[:1], self.p['states'], record, memory_mode='simple')
        event = self.submit('fuzzy')
        self.assertEqual(event['state_after']['due'], 1300)
        self.q.memory_mode = 'fsrs'
        corrected = reviews.correct_review(self.p, self.q, event['review_id'], self.save)
        self.assertEqual(corrected['memory_mode'], 'simple')
        self.assertEqual(corrected['state_after']['seen'], 2)
        self.assertEqual(corrected['state_after']['due'], 1060)
        self.assertIsNone(self.q.next(1059))
        self.assertEqual(self.q.next(1060)['kind'], 'review')
        self.assertEqual(self.submit(clock=1060)['memory_mode'], 'fsrs')

    def test_both_switch_directions_match_replay_at_actual_answer_times(self):
        for first, second in [('simple', 'fsrs'), ('fsrs', 'simple')]:
            with self.subTest(first=first):
                actual = reference = None
                now = 1800000000
                grades = [sch.Rating.Again, sch.Rating.Hard, sch.Rating.Good,
                          sch.Rating.Good, sch.Rating.Good, sch.Rating.Good]
                for index, grade in enumerate(grades):
                    mode = first if index < len(grades) - 1 else second
                    actual, _ = sch.apply_rating(actual, grade, now, memory_mode=mode)
                    reference, _ = sch.apply_rating(reference, grade, now, memory_mode=second)
                    actual = sch.validate_state(json.loads(json.dumps(actual)))
                    self.assertEqual(actual['simple_level'], reference['simple_level'])
                    for field in ('stability', 'difficulty', 'state', 'step', 'last_review'):
                        self.assertEqual(actual['fsrs_card'][field], reference['fsrs_card'][field])
                    now = actual['due']
                self.assertEqual(actual['due'], reference['due'])
                self.assertEqual(actual['simple_level'], 4)
                self.assertEqual(actual['seen'], len(grades))

    def test_fsrs_misses_change_later_intervals(self):
        def simulate(seq):
            st, now = None, 1000
            for grade in seq:
                rating = sch.Rating.Good if grade == 'G' else sch.Rating.Again
                st, _ = sch.apply_rating(st, rating, now, memory_mode='fsrs')
                delay = st['due'] - now
                now = st['due']
            return delay
        self.assertEqual(simulate('A'), 60)
        self.assertLess(simulate('AAAGGG'), simulate('GGG'))

    def test_six_actions_real_mapping(self):
        scenarios = [('known', 'brush', None, None, 'Good'), ('fuzzy', 'brush', None, None, 'Hard'),
                     ('unknown', 'brush', None, None, None), ('known', 'choice', 2, 2, 'Good'),
                     ('unknown', 'choice', 1, 2, None), ('unknown', 'choice', None, 2, None)]
        for feedback, mode, chosen, correct, rating in scenarios:
            event = self.submit(feedback, mode, chosen, correct)
            self.assertEqual(event['scheduler_rating'], rating)
            self.assertEqual(storage.load_json(self.path, {}), self.p)
            self.assertEqual(event['scheduler_applied'], rating is not None)
            self.assertEqual(event['state_after']['due'] is not None, rating is not None)

    def test_duplicate_conflict_and_old_presentation(self):
        item = self.q.next(1000)
        request = self.request(item)
        first = reviews.submit_review(self.p, self.q, item, request, self.save)
        self.assertIs(reviews.submit_review(self.p, self.q, item, request, self.save), first)
        self.assertEqual(len(self.p['review_log']), 1)
        with self.assertRaises(ValueError):
            reviews.submit_review(self.p, self.q, item, dict(request, ui_feedback='fuzzy'), self.save)
        old = deepcopy(item)
        self.q.record['current'] = None
        next_item = self.q.next(1000)
        with self.assertRaises(ValueError):
            reviews.submit_review(self.p, self.q, old, dict(request, review_id='other'), self.save)
        self.assertEqual(self.q.record['current']['key'], next_item['w']['w'])

    def test_failure_new_retry_counts_and_book_end(self):
        event = self.submit('unknown')
        self.assertEqual(self.q.record['pending']['a'], 5)
        for c in 'bcde':
            self.assertEqual(self.q.next(1000)['w']['w'], c)
            self.submit('known')
        self.assertEqual(self.q.next(1000)['w']['w'], 'a')
        self.submit('fuzzy')
        self.assertNotIn('a', self.q.record['pending'])
        self.assertEqual(self.q.record['new_count'], 5)
        q = StudyQueue([{'w': 'x'}], {}, {})
        q.answer(q.next(0), 'unknown', 0)
        self.assertIsNone(q.next(0))

    def test_new_correction_and_undo_good_and_hard(self):
        for feedback in ('known', 'fuzzy'):
            event = self.submit(feedback)
            key = event['word_key']
            revised = reviews.correct_review(self.p, self.q, event['review_id'], self.save)
            self.assertFalse(revised['scheduler_applied'])
            self.assertIsNone(self.p['states'][key]['fsrs_card'])
            self.assertIn(key, self.q.record['pending'])
            self.assertEqual(revised['answered_at'], event['answered_at'])
            reviews.undo_review(self.p, self.q, event['review_id'], self.save)
            self.assertNotIn(key, self.p['states'])
            expected_queue = deepcopy(event['queue_before'])
            expected_queue['current']['presentation_id'] = self.q.record['current']['presentation_id']
            self.assertEqual(self.q.record, expected_queue)
            self.assertNotEqual(self.q.record['current']['presentation_id'], event['presentation_id'])
            self.assertFalse(any(e['effective'] for e in self.p['review_log']))
            self.q.answer(self.q.next(1000), 'known', 1000)

    def test_old_word_correction_one_effective_again(self):
        event = self.submit('known')
        due = self.p['states']['a']['due']
        event = self.submit('known', clock=due)
        state_before = deepcopy(event['state_before'])
        revised = reviews.correct_review(self.p, self.q, event['review_id'], self.save)
        expected = sch.on_forget(state_before, event['answered_at'])
        self.assertEqual(revised['state_after'], expected)
        self.assertEqual(sum(e['effective'] and e['review_id'] == event['review_id'] for e in self.p['review_log']), 1)
        reviews.undo_review(self.p, self.q, event['review_id'], self.save)
        self.assertEqual(self.p['states']['a'], state_before)

    def test_save_failures_and_time_rollback_keep_current(self):
        item = self.q.next(1000)
        before = deepcopy(self.p)
        with self.assertRaises(storage.StorageError):
            reviews.submit_review(self.p, self.q, item, self.request(item),
                                  lambda: (_ for _ in ()).throw(storage.StorageError('disk full')))
        self.assertEqual(self.p, before)
        event = self.submit('fuzzy')
        before = deepcopy(self.p)
        with self.assertRaises(storage.StorageError):
            reviews.correct_review(self.p, self.q, event['review_id'],
                                   lambda: (_ for _ in ()).throw(storage.StorageError('disk full')))
        self.assertEqual(self.p, before)
        self.q.record['current'] = None
        item = self.q.next(event['state_after']['due'])
        before = deepcopy(self.p)
        with self.assertRaises(ValueError):
            reviews.submit_review(self.p, self.q, item, self.request(item, clock=0), self.save)
        self.assertEqual(self.p, before)

    def test_illegal_choice_fuzzy_and_hints(self):
        item = self.q.next(1000)
        before = deepcopy(self.p)
        for request in (self.request(item, 'fuzzy', 'choice', 0, 0),
                        dict(self.request(item), hint_exposure_before_answer=True)):
            with self.assertRaises(ValueError):
                reviews.submit_review(self.p, self.q, item, request, self.save)
        self.assertEqual(self.p, before)

    def test_cross_book_and_restart_preserve_card_current(self):
        event = self.submit('known')
        self.save()
        p = storage.load_json(self.path, {})
        q = StudyQueue(self.words, p['states'], p['study_records']['book'])
        item = q.next(1000)
        another = StudyQueue(self.words, p['states'], {})
        self.assertIs(another.states['a'], q.states['a'])
        self.assertNotEqual(item['w']['w'], 'a')
        q = StudyQueue(self.words, p['states'], json.loads(json.dumps(q.record)))
        self.assertEqual(q.next(1000)['presentation_id'], item['presentation_id'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
