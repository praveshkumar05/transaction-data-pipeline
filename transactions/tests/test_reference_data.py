from django.test import SimpleTestCase

from transactions.reference_data import get_stock_code_name_map


class ReferenceDataTests(SimpleTestCase):
    def test_loads_stock_reference(self):
        stock_map = get_stock_code_name_map()

        self.assertEqual(stock_map["HDFCBANK"], "HDFC Bank Ltd")

