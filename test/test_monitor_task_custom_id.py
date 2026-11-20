# coding: utf-8

import json
import os
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in ('class/core', 'class/plugin'):
    sys.path.insert(0, os.path.join(ROOT, path))

from monitor_task_api import app, monitor_task_api


class CustomTaskIdTest(unittest.TestCase):
    def setUp(self):
        self.api = monitor_task_api()
        self.api.ensureMonitorTaskSchema = Mock(return_value=True)
        self.api._buildTaskId = Mock(return_value='MT_20261120120000_abc123')
        self.api.getTaskById = Mock(side_effect=[{}, {'task_id': 'saved'}])
        self.db = Mock()
        self.db.insert.return_value = 1
        self.model_patch = patch('monitor_task_api.jh.M', return_value=self.db)
        self.model_patch.start()
        self.addCleanup(self.model_patch.stop)

    def add_task(self, **payload):
        data = {'task_name': 'NAS sync', 'interval_value': '6', 'interval_unit': 'hour'}
        data.update(payload)
        with app.test_request_context('/monitor_task/add', method='POST', data=data):
            return json.loads(self.api.addApi())

    def test_custom_id_is_used_for_storage_and_commands(self):
        response = self.add_task(task_id='nas_sync-01')
        self.assertTrue(response['status'])
        self.api._buildTaskId.assert_not_called()
        row = self.db.insert.call_args[0][0]
        self.assertEqual(row['task_id'], 'nas_sync-01')
        self.assertEqual(row['log_path'], '/var/log/jh-monitor/tasks/nas_sync-01/task.json.log')
        self.assertEqual(row['check_interval'], 6 * 3600)
        self.assertIn('--task-id nas_sync-01', self.api.buildInstallCommand(row, 'http://monitor.example'))
        self.assertIn('--task-id nas_sync-01', self.api.buildLogCommand(row))

    def test_custom_id_is_trimmed(self):
        self.assertTrue(self.add_task(task_id='  nas_sync  ')['status'])
        self.assertEqual(self.db.insert.call_args[0][0]['task_id'], 'nas_sync')

    def test_missing_or_blank_id_is_generated(self):
        for payload in ({}, {'task_id': ''}, {'task_id': '   '}):
            with self.subTest(payload=payload):
                self.api.getTaskById.side_effect = [{}, {'task_id': 'saved'}]
                self.assertTrue(self.add_task(**payload)['status'])
                self.assertEqual(self.db.insert.call_args[0][0]['task_id'],
                                 'MT_20261120120000_abc123')
        self.assertEqual(self.api._buildTaskId.call_count, 3)

    def test_duplicate_id_is_rejected_without_writing(self):
        self.api.getTaskById.side_effect = None
        self.api.getTaskById.return_value = {'task_id': 'nas_sync'}
        response = self.add_task(task_id='nas_sync')
        self.assertFalse(response['status'])
        self.assertIn('已存在', response['msg'])
        self.db.insert.assert_not_called()
        self.db.update.assert_not_called()

    def test_unsafe_or_oversized_id_is_rejected(self):
        for task_id in ('../task', '/tmp/task', 'task/name', 'task name',
                        "task'", 'task;echo', 'task\nname', 'task\x00name',
                        '任务', 'a' * 65):
            with self.subTest(task_id=task_id):
                response = self.add_task(task_id=task_id)
                self.assertFalse(response['status'])
        self.db.insert.assert_not_called()
        self.api.getTaskById.assert_not_called()

    def test_maximum_length_id_is_accepted(self):
        self.assertTrue(self.add_task(task_id='a' * 64)['status'])

    def test_task_name_validation_is_preserved(self):
        response = self.add_task(task_id='nas_sync', task_name='')
        self.assertFalse(response['status'])
        self.db.insert.assert_not_called()


if __name__ == '__main__':
    unittest.main()
