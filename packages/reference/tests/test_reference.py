import unittest
from stratum_reference import Event, enumerate_paths, exhaustive, highs, verify


class OracleTests(unittest.TestCase):
    def test_known_optimum(self):
        cap = dict(s=10, a=6, b=7, c=5)
        paths = {("s", "a"): 9000, ("s", "b"): 7000, ("s", "c"): 2000}
        for solver in (highs, exhaustive):
            result = solver(cap, paths)
            self.assertEqual((result.status, result.objective, result.witness),
                             ("optimal", 82000, (6, 4, 0)))
        self.assertEqual(exhaustive(cap, paths, 1).status, "size_limit")
        self.assertEqual(highs(cap, paths, 0).status, "timeout")
        with self.assertRaises(ValueError):
            verify(cap, paths, [6, 7, 0])

    def test_ties_and_horizon(self):
        rows = [Event("s", "A", "B", 3, 0, sequence=1),
                Event("u", "B", "C", 1, 0),
                Event("k", "B", "C", 2, 0, sequence=2),
                Event("x", "C", "D", 1, 2),
                Event("fx", "B", "D", 1, 1, "USD")]
        cap, paths = enumerate_paths(rows, ["s"], 3, 3, 1)
        self.assertEqual(paths, {("s", "k"): 10000})
        self.assertEqual(highs(cap, paths).objective, 20000)
        with self.assertRaises(ValueError):
            enumerate_paths(rows, ["s", "fx"], 3, 3, 1)

    def test_no_path_is_feasible(self):
        for solver in (highs, exhaustive):
            self.assertEqual(solver({"s": 1}, {}).objective, 0)
