import unittest
from pipeline import ai, render

class Basico(unittest.TestCase):
    def test_guion_incompleto(self):
        with self.assertRaises(ValueError):
            ai.validate({"titulo": "x"})

    def test_tiempo(self):
        self.assertEqual(render.stamp(61.5), "0:01:01.50")
