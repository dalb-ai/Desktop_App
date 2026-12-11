import math
import unittest

from app import (
    DEFAULT_HEIGHT,
    INITIAL_POINTS,
    build_ride_samples,
    calculate_normal_g,
    calculate_speed,
    create_project,
    validate_project,
)


class PhysicsTests(unittest.TestCase):
    def test_energy_speed_matches_reference_example(self):
        self.assertAlmostEqual(calculate_speed(10, 5), math.sqrt(2 * 9.81 * 5), places=10)

    def test_speed_is_zero_above_starting_height(self):
        self.assertEqual(calculate_speed(10, 11), 0)

    def test_normal_g_sign_convention_on_straight_crest_and_valley(self):
        self.assertAlmostEqual(calculate_normal_g(0, 0, 0), 1)
        self.assertAlmostEqual(calculate_normal_g(0, 10, -1 / 20), 1 - 100 / (9.81 * 20))
        self.assertAlmostEqual(calculate_normal_g(0, 10, 1 / 20), 1 + 100 / (9.81 * 20))

    def test_crest_and_valley_are_symmetric_about_one_g(self):
        crest = calculate_normal_g(0, 10, -1 / 20)
        valley = calculate_normal_g(0, 10, 1 / 20)
        self.assertAlmostEqual(crest + valley, 2)


class ProjectTests(unittest.TestCase):
    def test_project_round_trip_preserves_height_and_editable_points(self):
        project = create_project(DEFAULT_HEIGHT, INITIAL_POINTS)
        height, points = validate_project(project)
        self.assertEqual(height, DEFAULT_HEIGHT)
        self.assertEqual(points, list(INITIAL_POINTS))

    def test_invalid_project_does_not_pass_validation(self):
        project = create_project(DEFAULT_HEIGHT, INITIAL_POINTS)
        project["points"][0]["x"] = 100
        with self.assertRaisesRegex(ValueError, "at least 35 units"):
            validate_project(project)

    def test_track_samples_flag_hills_above_the_starting_height(self):
        points = list(INITIAL_POINTS)
        points[1] = (220, 100)
        _samples, barrier = build_ride_samples(points, DEFAULT_HEIGHT)
        self.assertIsNotNone(barrier)
        self.assertGreater(barrier["height"], DEFAULT_HEIGHT)


if __name__ == "__main__":
    unittest.main()
