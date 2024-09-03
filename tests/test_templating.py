import unittest

from notifications import templating


class MoneyFilterTest(unittest.TestCase):
    def test_formats_cents(self):
        self.assertEqual(templating.money(25900), "259.00")
        self.assertEqual(templating.money(5), "0.05")
        self.assertEqual(templating.money(-1250), "-12.50")

    def test_none_is_empty(self):
        self.assertEqual(templating.money(None), "")


class RenderTest(unittest.TestCase):
    def test_renders_subject_and_body(self):
        template = {
            "subject": "Order {{ data.order_number }} confirmed",
            "body": "Total: {{ data.total_cents | money }} {{ data.currency }}",
        }
        subject, body = templating.render(template, {"data": {
            "order_number": "PO-000042", "total_cents": 25900, "currency": "EUR",
        }})
        self.assertEqual(subject, "Order PO-000042 confirmed")
        self.assertEqual(body, "Total: 259.00 EUR")

    def test_syntax_error_is_a_render_error(self):
        with self.assertRaises(templating.RenderError):
            templating.render({"subject": "{{ oops", "body": "b"}, {})


if __name__ == "__main__":
    unittest.main()
