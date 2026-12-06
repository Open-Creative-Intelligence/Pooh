import unittest

from spatial_harness.models.runtime_cost import estimate


class RuntimeCostTests(unittest.TestCase):
    def test_cached_reads_and_writes_are_not_charged_as_normal_input(self):
        usage = {'input_tokens': 1127757, 'cached_input_tokens': 1043324,
                 'cache_write_input_tokens': 84373, 'output_tokens': 13832}
        price = estimate('gpt-6-astra', usage)
        self.assertAlmostEqual(price['estimated_cost_usd'], 2.7901865, places=5)
        self.assertGreater(price['estimated_cost_upper_usd'], price['estimated_cost_usd'])

    def test_unknown_model_does_not_invent_price(self):
        self.assertIsNone(estimate('unknown', {'input_tokens': 100})['estimated_cost_usd'])
