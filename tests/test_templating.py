import unittest

from notifications import templating


class MoneyFilterTest(unittest.TestCase):
    def test_formats_cents(self):
        self.assertEqual(templating.money(25900), "259.00")
        self.assertEqual(templating.money(5), "0.05")
        self.assertEqual(templating.money(-1250), "-12.50")

    def test_none_is_empty(self):
        self.assertEqual(templating.money(None), "")

    def test_garbage_is_passed_through(self):
        self.assertEqual(templating.money("n/a"), "n/a")


class RenderTest(unittest.TestCase):
    def test_renders_subject_and_body(self):
        template = {
            "subject": "Order {{ data.order_number }} confirmed",
            "body": "{% for l in data.lines %}{{ l.quantity }} x {{ l.sku }}\n{% endfor %}"
                    "Total: {{ data.total_cents | money }} {{ data.currency }}",
        }
        subject, body = templating.render(template, {"data": {
            "order_number": "PO-000042",
            "lines": [{"sku": "TENT-2P", "quantity": 2}, {"sku": "STOVE", "quantity": 1}],
            "total_cents": 25900, "currency": "EUR",
        }})
        self.assertEqual(subject, "Order PO-000042 confirmed")
        self.assertEqual(body, "2 x TENT-2P\n1 x STOVE\nTotal: 259.00 EUR")

    def test_missing_values_render_empty(self):
        subject, body = templating.render(
            {"subject": "Hi {{ customer.name }}", "body": "x{{ data.nope }}y"},
            {"customer": {}, "data": {}},
        )
        self.assertEqual(subject, "Hi")
        self.assertEqual(body, "xy")

    def test_subject_is_single_line(self):
        subject, _ = templating.render(
            {"subject": "Order\n{{ n }}\r\nBcc: someone@else.example", "body": "b"}, {"n": "1"})
        self.assertNotIn("\n", subject)
        self.assertNotIn("\r", subject)

    def test_sandbox_blocks_attribute_tricks(self):
        template = {"subject": "s", "body": "{{ ''.__class__.__mro__[1].__subclasses__() }}"}
        with self.assertRaises(templating.RenderError):
            templating.render(template, {})

    def test_syntax_error_is_a_render_error(self):
        with self.assertRaises(templating.RenderError):
            templating.render({"subject": "{{ oops", "body": "b"}, {})

    def test_validate(self):
        templating.validate("{% if a %}x{% endif %}")
        with self.assertRaises(templating.RenderError):
            templating.validate("{% if a %}x")

    def test_order_fallback_in_default_style_subject(self):
        source = "Order {{ order.order_number if order else data.order_id }}"
        self.assertEqual(
            templating.render_string(source, {"order": None, "data": {"order_id": "abc"}}),
            "Order abc")
        self.assertEqual(
            templating.render_string(source, {"order": {"order_number": "PO-1"}, "data": {}}),
            "Order PO-1")


if __name__ == "__main__":
    unittest.main()
