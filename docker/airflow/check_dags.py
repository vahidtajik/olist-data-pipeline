"""Run inside the pinned Airflow image, independently of the REST API."""

import unittest

from airflow.dag_processing.dagbag import DagBag


class TestDags(unittest.TestCase):
    def test_imports_and_dependencies(self):
        bag = DagBag(dag_folder="/opt/airflow/dags", include_examples=False)
        self.assertFalse(bag.import_errors, bag.import_errors)
        self.assertEqual(set(bag.dags), {"olist_hello", "olist_batch"})
        self.assertEqual(set(bag.dags["olist_hello"].task_ids), {"hello"})
        batch = bag.dags["olist_batch"]
        steps = ["bronze", "silver", "stage", "dbt_run", "snapshot", "dbt_test", "reconcile", "backfill"]
        self.assertEqual(set(batch.task_ids), set(steps))
        self.assertEqual(batch.max_active_runs, 1)
        for index, name in enumerate(steps):
            task = batch.get_task(name)
            self.assertEqual(task.downstream_task_ids, set(steps[index + 1:index + 2]))
            self.assertEqual(task.retries, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
