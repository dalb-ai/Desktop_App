# Roller Coaster Track Simulator

## Purpose

Let a user draw a 2D roller coaster track, run a car along it, and observe the car's speed and vertical g-force in real time.

## Desktop application

- Implement the interface with Python's built-in Tkinter library.
- Launch the application from the repository root with `python app.py` (or `python3 app.py` if `python` is not available).

## Core experience

1. Before the run, the user edits a track on a 2D canvas by dragging its control points. The track is locked while the car is running.
2. The user sets the car's starting height and starts the simulation.
3. The car moves along the track while live speed and g-force readings update.
4. The user can pause, resume, or reset the run and inspect any failure markers.

## Desktop workflow

- Save and open coaster designs as local JSON project files using native file dialogs.
- Support `⌘/Ctrl+S` to save, `⌘/Ctrl+O` to open, `Space` to start or pause/resume, and `R` to reset the ride.
- Let users move a focused track control point with the arrow keys.

## Track editor

- Show a large track canvas with visible start and end markers and draggable track control points.
- Draw vertical support columns from the track to the ground, updating them when the track changes.
- Use a smooth curve through the edited points. Updating a point updates the curve and ride calculations.
- Show the track and car in a consistent 2D coordinate system, with height increasing upward.
- Provide a starting crest height in the range 0–100 m and simulation controls (start, pause/resume, reset). Reject values outside this range.
- Keep the interface usable at narrower window sizes; charts and readings may stack below the canvas.

## Simulation and physics

- Treat the car as a point mass constrained to the track.
- Assume the car starts from rest at the selected starting height. Ignore friction and air resistance.
- Calculate speed from conservation of energy:

  `v = sqrt(2 * g * (h0 - h))`

  where `h0` is the starting height, `h` is the car's current height, and `g` is gravitational acceleration. The simulation must handle points above the starting height without producing an invalid square root; the initial implementation can stop the car at the highest reachable point.
- Calculate normal force from the local track slope, signed curvature, and speed. Display normal g-force as the normal force divided by the car's weight, in multiples of standard gravity (g). The implementation must document its sign convention and verify the result on a straight section, a crest, and a valley.
- Advance the car along the curve using the calculated speed, so its position and displayed readings stay synchronized.

## Outputs

- Animated three-car train following the track.
- Live speed reading, displayed in m/s.
- Live normal g-force reading, displayed as a multiple of g.
- Charts below the track canvas showing speed and normal g-force over track position for the current run.
- Failure markers placed on the track and corresponding chart locations.

## Failure behavior

- Before starting, check the full track for hills above the starting height. Mark the location and explain how to lower the hill or raise the starting height; do not start the ride.
- If normal g-force drops below 0 g, mark the spot and continue the simulation with the car constrained to the track. This is a simplified track-following mode; a real car could lose contact there.
- If normal g-force rises above 3 g, mark the spot and continue the simulation.
- Explain markers with a short label or tooltip.

## Look and feel

- Use a bright, playful amusement-park style with bold colors, friendly shapes, and lively details.
- Keep the large 2D track canvas as the visual focus, with live readings in colorful, easy-to-scan cards and charts below.
- Give the track, car, draggable points, start/end markers, and failure markers distinct colors and shapes.
- Add small animations and visual feedback when the car moves or the user edits the track.
- Keep text, controls, and chart labels clear and readable. The playful style should not make the physics harder to understand.

## Validation

Use `g = 9.81 m/s²`. Let `h0` be the starting height, `h` the car's current height, `α` the track tangent angle measured from horizontal, and `κ` the signed curvature (positive when the track curves upward, negative when it curves downward).

### Speed

Check the energy equation:

`v = sqrt(2 * g * (h0 - h))`

For example, from rest at `h0 = 10 m`, the speed at `h = 5 m` should be `sqrt(2 * 9.81 * 5) ≈ 9.90 m/s`.

### Normal g-force

Check the signed normal load:

`normal_g = N / (m * g) = cos(α) + (v² * κ / g)`

where `N` is the track's normal force and `m` is the car's mass. Mass cancels, so the displayed value does not depend on the chosen car mass.

- Straight, horizontal track: `κ = 0`, `α = 0`, so `normal_g = 1`.
- Bottom of a valley with radius `R`: `κ = 1/R`, `α = 0`, so `normal_g = 1 + v²/(gR)`.
- Top of a crest with radius `R`: `κ = -1/R`, `α = 0`, so `normal_g = 1 - v²/(gR)`.

Confirm that `normal_g < 0` marks the track and allows the car to continue along it, while `normal_g > 3` also marks the track and allows the run to continue.

### Validation results

Expected values below were worked by hand from the equations and examples in this Validation section. The actual values come from the app's physics helpers; the crest/valley symmetry row is also checked as a property in `test_app.py`.

| Case | Expected value and basis | Actual value from the app check | Result |
|---|---|---|---|
| Speed at `h0 = 10 m`, `h = 5 m` | `sqrt(2 × 9.81 × 5) = 9.9045 m/s` (worked example above) | `9.9045 m/s` | Pass |
| Horizontal straight, `α = 0`, `κ = 0` | `cos(0) = 1.0000 g` (normal-load equation above) | `1.0000 g` | Pass |
| Crest, `v = 10 m/s`, `R = 20 m` | `1 − 100 / (9.81 × 20) = 0.4903 g` (hand calculation) | `0.4903 g` | Pass |
| Valley, `v = 10 m/s`, `R = 20 m` | `1 + 100 / (9.81 × 20) = 1.5097 g` (hand calculation) | `1.5097 g` | Pass |
| Crest/valley symmetry, same `v` and `|κ|` | `crest + valley = 2.0000 g` | `2.0000 g` | Pass |

`python3 -m unittest -v` passes all seven checks, including the speed reference, straight/crest/valley loads, and the crest/valley symmetry property. I also confirmed the speed case in the Tkinter app: with the start set to `10 m` and the lowest sampled track height at `5.0008 m`, the visible speed preview read `9.90 m/s`, as expected to two decimal places.

## Out of scope

- Friction and air resistance.
- Motorized lift hills or powered sections.
- Full 360-degree loops.
- Gamified scoring for thrill or excitement.

## Open decisions

- Should the user be able to add and delete control points, or only move a fixed set?
- Track editing is limited to before a run; the track is locked during simulation.
- Should the g-force limit be adjustable, or is a fixed 3 g limit enough for the first version?
- Should charts use track position, elapsed time, or allow switching between both?
