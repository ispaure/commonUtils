"""Retiring asyncio workers through repeated caller cancellation."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from commonUtils.testing.stages import TestStage

TEST_STAGE = TestStage.REGRESSION
import unittest


class DrainWorkerTests(unittest.TestCase):
    def test_waits_through_repeated_cancellation_and_retrieves_worker_errors(self):
        import asyncio
        from commonUtils.runtime.operations import drain_worker

        async def scenario():
            release = asyncio.Event()

            async def worker():
                await release.wait()
                raise RuntimeError('cleanup failed')
            task = asyncio.create_task(worker())

            async def retire():
                try:
                    await asyncio.sleep(3600)
                except asyncio.CancelledError:
                    await drain_worker(task)
                    raise
            retiring = asyncio.create_task(retire())
            await asyncio.sleep(0)
            retiring.cancel()
            await asyncio.sleep(0)
            retiring.cancel()  # A second cancellation must not abandon the worker.
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await retiring
            self.assertTrue(task.done())
            self.assertIsInstance(task.exception(), RuntimeError)
        asyncio.run(scenario())


if __name__ == '__main__':
    unittest.main()
