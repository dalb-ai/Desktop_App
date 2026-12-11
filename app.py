import bisect
import json
import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk


GRAVITY = 9.81
CANVAS_WIDTH = 960
CANVAS_HEIGHT = 460
GROUND_Y = 370
PIXELS_PER_METER = 2.7
METERS_PER_TRACK_UNIT = 1 / 7
MIN_POINT_X_GAP = 35
DEFAULT_HEIGHT = 60
TRAIN_SPACING = 4
PROJECT_FORMAT = "loop-lab-project"
PROJECT_VERSION = 1

INITIAL_POINTS = [
    (80.0, 0.0),
    (220.0, 218.0),
    (365.0, 227.0),
    (515.0, 235.0),
    (665.0, 213.0),
    (805.0, 224.0),
    (900.0, 230.0),
]

COLORS = {
    "ink": "#24304b",
    "muted": "#68738a",
    "paper": "#fffdf8",
    "line": "#e8e5db",
    "purple": "#7057e8",
    "pink": "#f05d8b",
    "mint": "#36b894",
    "yellow": "#ffc94a",
    "sky": "#dff5ff",
    "ground": "#92dfb1",
    "warning": "#ffad32",
    "failure": "#ff573d",
}


def calculate_speed(start_height, height):
    return math.sqrt(2 * GRAVITY * max(0.0, start_height - height))


def calculate_normal_g(angle, speed, curvature):
    """Positive curvature bends upward; positive load points toward the track."""
    return math.cos(angle) + speed * speed * curvature / GRAVITY


def validate_project(project):
    if not isinstance(project, dict) or project.get("format") != PROJECT_FORMAT:
        raise ValueError("This is not a supported Loop Lab project file.")
    if project.get("version") != PROJECT_VERSION:
        raise ValueError("This project version is not supported.")
    height = project.get("startingHeight")
    if isinstance(height, bool) or not isinstance(height, int) or not 0 <= height <= 100:
        raise ValueError("Starting height must be a whole number from 0 to 100 m.")

    raw_points = project.get("points")
    expected_count = len(INITIAL_POINTS) - 2
    if not isinstance(raw_points, list) or len(raw_points) != expected_count:
        raise ValueError(f"Project must contain exactly {expected_count} editable track points.")

    points = [INITIAL_POINTS[0]]
    for index, point in enumerate(raw_points, start=1):
        if not isinstance(point, dict):
            raise ValueError(f"Track point {index} has invalid coordinates.")
        x, y = point.get("x"), point.get("y")
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
               for value in (x, y)):
            raise ValueError(f"Track point {index} has invalid coordinates.")
        if not 112 <= y <= 380:
            raise ValueError(f"Track point {index} is outside the editor's vertical range.")
        points.append((float(x), float(y)))
    points.append(INITIAL_POINTS[-1])

    if any(right[0] - left[0] < MIN_POINT_X_GAP for left, right in zip(points, points[1:])):
        raise ValueError("Track points must stay in order with at least 35 units between them.")
    return height, points


def create_project(height, points):
    return {
        "format": PROJECT_FORMAT,
        "version": PROJECT_VERSION,
        "startingHeight": height,
        "points": [{"x": round(x, 3), "y": round(y, 3)} for x, y in points[1:-1]],
    }


def _catmull_rom(p0, p1, p2, p3, t):
    t2 = t * t
    t3 = t2 * t
    return tuple(
        0.5 * (
            2 * p1[axis]
            + (-p0[axis] + p2[axis]) * t
            + (2 * p0[axis] - 5 * p1[axis] + 4 * p2[axis] - p3[axis]) * t2
            + (-p0[axis] + 3 * p1[axis] - 3 * p2[axis] + p3[axis]) * t3
        )
        for axis in (0, 1)
    )


def build_ride_samples(points, start_height, steps_per_segment=24):
    raw = []
    for segment in range(len(points) - 1):
        p0 = points[max(0, segment - 1)]
        p1 = points[segment]
        p2 = points[segment + 1]
        p3 = points[min(len(points) - 1, segment + 2)]
        for step in range(steps_per_segment):
            raw.append(_catmull_rom(p0, p1, p2, p3, step / steps_per_segment))
    raw.append(points[-1])

    samples = []
    distance = 0.0
    for px, py in raw:
        x = px * METERS_PER_TRACK_UNIT
        height = (GROUND_Y - py) / PIXELS_PER_METER
        if samples:
            previous = samples[-1]
            distance += math.hypot(x - previous["x"], height - previous["height"])
        samples.append({
            "px": px,
            "py": py,
            "x": x,
            "height": height,
            "s": distance,
        })

    barrier = None
    for index, sample in enumerate(samples):
        a = samples[max(0, index - 1)]
        c = samples[min(len(samples) - 1, index + 1)]
        ab = math.hypot(sample["x"] - a["x"], sample["height"] - a["height"])
        bc = math.hypot(c["x"] - sample["x"], c["height"] - sample["height"])
        ac = math.hypot(c["x"] - a["x"], c["height"] - a["height"])
        cross = ((sample["x"] - a["x"]) * (c["height"] - sample["height"])
                 - (sample["height"] - a["height"]) * (c["x"] - sample["x"]))
        curvature = 2 * cross / (ab * bc * ac) if ab and bc and ac else 0.0
        angle = math.atan2(c["height"] - a["height"], c["x"] - a["x"])
        sample["speed"] = calculate_speed(start_height, sample["height"])
        sample["normal_g"] = calculate_normal_g(angle, sample["speed"], curvature)
        sample["angle"] = math.atan2(-(c["py"] - a["py"]), c["px"] - a["px"])
        if barrier is None and sample["height"] > start_height + 0.02:
            barrier = sample
    return samples, barrier


def sample_at(samples, distance):
    if not samples:
        return None
    target = max(0.0, min(distance, samples[-1]["s"]))
    distances = [sample["s"] for sample in samples]
    high = bisect.bisect_left(distances, target)
    if high <= 0:
        return samples[0].copy()
    if high >= len(samples):
        return samples[-1].copy()
    a, b = samples[high - 1], samples[high]
    span = b["s"] - a["s"]
    ratio = (target - a["s"]) / span if span > 0 else 0.0
    result = {"s": target}
    for key in ("px", "py", "x", "height", "speed", "normal_g", "angle"):
        result[key] = a[key] + (b[key] - a[key]) * ratio
    return result


class CoasterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Loop Lab — Coaster Studio")
        self.root.geometry("1380x1040")
        self.root.minsize(900, 760)
        self.root.configure(bg="#fff8e8")

        self.points = list(INITIAL_POINTS)
        self.points[0] = (INITIAL_POINTS[0][0], GROUND_Y - DEFAULT_HEIGHT * PIXELS_PER_METER)
        self.start_height = DEFAULT_HEIGHT
        self.height_var = tk.IntVar(value=DEFAULT_HEIGHT)
        self.state = "idle"
        self.samples = []
        self.barrier = None
        self.failures = []
        self.ride_distance = 0.0
        self.ride_end_distance = 0.0
        self.last_warning_distance = -math.inf
        self.last_negative_distance = -math.inf
        self.last_frame = 0.0
        self.after_id = None
        self.selected_point = -1
        self.dragging_point = -1

        self._configure_styles()
        self._build_ui()
        self.height_var.trace_add("write", self._height_changed)
        self._bind_shortcuts()
        self.refresh_track()

    def _configure_styles(self):
        style = ttk.Style(self.root)
        style.configure("TFrame", background="#fff8e8")
        style.configure("Card.TFrame", background=COLORS["paper"])
        style.configure("TLabel", background="#fff8e8", foreground=COLORS["ink"], font=("Avenir Next", 11))
        style.configure("Card.TLabel", background=COLORS["paper"], foreground=COLORS["ink"], font=("Avenir Next", 11))
        style.configure("Heading.TLabel", background="#fff8e8", foreground=COLORS["ink"], font=("Avenir Next", 19, "bold"))
        style.configure("Subheading.TLabel", background=COLORS["paper"], foreground=COLORS["ink"], font=("Avenir Next", 13, "bold"))
        style.configure("Muted.TLabel", background=COLORS["paper"], foreground=COLORS["muted"], font=("Avenir Next", 9))
        style.configure("Metric.TLabel", background="#f0edff", foreground="#503bc4", font=("Avenir Next", 24, "bold"))
        style.configure("MetricGreen.TLabel", background="#e6f8ef", foreground="#158263", font=("Avenir Next", 24, "bold"))
        style.configure("TButton", font=("Avenir Next", 10, "bold"), padding=(10, 7))
        style.configure("Primary.TButton", background=COLORS["pink"], foreground="white")

    def _build_ui(self):
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(1, weight=1)
        header = ttk.Frame(self.root, padding=(18, 12, 18, 4))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="↗  Loop Lab", style="Heading.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, text="Your tiny coaster design studio", style="TLabel").grid(row=1, column=0, sticky="w")
        ttk.Label(header, text="🎢 TRACK EDITOR", foreground="#5e49ca").grid(row=0, column=1, rowspan=2, sticky="e")

        content = ttk.Frame(self.root, padding=(18, 8, 18, 0))
        content.grid(row=1, column=0, sticky="nsew")
        content.grid_columnconfigure(0, weight=1)
        content.grid_rowconfigure(0, weight=1)

        editor = ttk.Frame(content, style="Card.TFrame", padding=12)
        editor.grid(row=0, column=0, sticky="nsew")
        editor.grid_columnconfigure(0, weight=1)
        editor.grid_rowconfigure(1, weight=1)
        ttk.Label(editor, text="Shape your track", style="Subheading.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.track_canvas = tk.Canvas(
            editor, width=CANVAS_WIDTH, height=CANVAS_HEIGHT, bg=COLORS["sky"],
            highlightthickness=0, takefocus=True,
        )
        self.track_canvas.grid(row=1, column=0, sticky="nsew")
        self.track_canvas.bind("<ButtonPress-1>", self._track_press)
        self.track_canvas.bind("<B1-Motion>", self._track_drag)
        self.track_canvas.bind("<ButtonRelease-1>", self._track_release)
        self.track_canvas.bind("<Configure>", lambda _event: self.draw_track())
        self.track_canvas.bind("<Left>", lambda _event: self.nudge_selected(-8, 0))
        self.track_canvas.bind("<Right>", lambda _event: self.nudge_selected(8, 0))
        self.track_canvas.bind("<Up>", lambda _event: self.nudge_selected(0, -8))
        self.track_canvas.bind("<Down>", lambda _event: self.nudge_selected(0, 8))
        ttk.Label(
            editor, text="Drag a pink handle · Select a handle and use arrow keys to nudge it",
            style="Muted.TLabel",
        ).grid(row=2, column=0, sticky="w", pady=(7, 0))

        side = ttk.Frame(content, style="Card.TFrame", padding=16)
        side.grid(row=0, column=1, sticky="ns", padx=(12, 0))
        side.configure(width=275)
        side.grid_propagate(False)
        ttk.Label(side, text="Track settings", style="Subheading.TLabel").pack(anchor="w")
        ttk.Label(side, text="Start with a big first drop, then bend and swoop your way to the finish.", style="Card.TLabel", wraplength=238).pack(anchor="w", pady=(6, 14))
        ttk.Label(side, text="Starting crest", style="Card.TLabel").pack(anchor="w")
        self.height_output = ttk.Label(side, text="60 m", style="Subheading.TLabel")
        self.height_output.pack(anchor="e")
        self.height_scale = tk.Scale(
            side, from_=0, to=100, resolution=1, orient="horizontal",
            variable=self.height_var, showvalue=False, length=235,
            bg=COLORS["paper"], highlightthickness=0, troughcolor="#f5e6b9",
            activebackground="#f2a900",
        )
        self.height_scale.pack(fill="x")
        ttk.Label(side, text="0 m                                                   100 m", style="Muted.TLabel").pack(anchor="w")
        ttk.Label(side, text="Project files", style="Subheading.TLabel").pack(anchor="w", pady=(20, 7))
        file_buttons = ttk.Frame(side, style="Card.TFrame")
        file_buttons.pack(fill="x")
        ttk.Button(file_buttons, text="Save project", command=self.save_project).pack(side="left", expand=True, fill="x", padx=(0, 4))
        self.open_button = ttk.Button(file_buttons, text="Open project", command=self.open_project)
        self.open_button.pack(side="left", expand=True, fill="x", padx=(4, 0))
        self.project_status = ttk.Label(side, text="", style="Muted.TLabel", wraplength=238)
        self.project_status.pack(anchor="w", pady=(5, 0))
        ttk.Label(side, text="Shortcuts", style="Subheading.TLabel").pack(anchor="w", pady=(18, 5))
        ttk.Label(
            side, text="⌘/Ctrl+S  Save\n⌘/Ctrl+O  Open\nSpace  Start / pause\nR  Reset ride",
            style="Card.TLabel", justify="left",
        ).pack(anchor="w")
        self.reset_track_button = ttk.Button(side, text="↺  Reset track", command=self.reset_track)
        self.reset_track_button.pack(fill="x", side="bottom", pady=(12, 0))

        lower = ttk.Frame(self.root, padding=(18, 12, 18, 14))
        lower.grid(row=2, column=0, sticky="ew")
        lower.grid_columnconfigure(0, weight=1)
        lower.grid_columnconfigure(1, weight=1)
        lower.grid_columnconfigure(2, weight=1)
        ttk.Label(lower, text="Ride preview", style="Subheading.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 7))
        self.speed_card = tk.Frame(lower, bg="#f0edff", padx=12, pady=8)
        self.speed_card.grid(row=1, column=0, sticky="ew", padx=(0, 5))
        tk.Label(self.speed_card, text="Top speed preview", bg="#f0edff", fg="#5b5590", font=("Avenir Next", 9, "bold")).pack(anchor="w")
        self.speed_value = tk.Label(self.speed_card, text="0.00 m/s", bg="#f0edff", fg="#503bc4", font=("Avenir Next", 19, "bold"))
        self.speed_value.pack(anchor="w")
        self.g_card = tk.Frame(lower, bg="#e6f8ef", padx=12, pady=8)
        self.g_card.grid(row=1, column=1, sticky="ew", padx=5)
        tk.Label(self.g_card, text="Peak normal g-force", bg="#e6f8ef", fg="#357563", font=("Avenir Next", 9, "bold")).pack(anchor="w")
        self.g_value = tk.Label(self.g_card, text="1.00 g", bg="#e6f8ef", fg="#158263", font=("Avenir Next", 19, "bold"))
        self.g_value.pack(anchor="w")
        controls = ttk.Frame(lower)
        controls.grid(row=1, column=2, sticky="e", padx=(8, 0))
        self.start_button = ttk.Button(controls, text="▶  Start ride", command=self.start_ride)
        self.start_button.pack(side="left")
        self.pause_button = ttk.Button(controls, text="Ⅱ  Pause", command=self.pause_ride, state="disabled")
        self.pause_button.pack(side="left", padx=5)
        self.reset_button = ttk.Button(controls, text="↺  Reset ride", command=self.reset_ride, state="disabled")
        self.reset_button.pack(side="left")
        self.ride_status = ttk.Label(lower, text="Ready when you are. Shape the track, then start your ride.", wraplength=950)
        self.ride_status.grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 5))

        charts = ttk.Frame(lower)
        charts.grid(row=3, column=0, columnspan=3, sticky="ew")
        charts.grid_columnconfigure(0, weight=1)
        charts.grid_columnconfigure(1, weight=1)
        self.speed_chart = tk.Canvas(charts, height=190, bg=COLORS["paper"], highlightthickness=1, highlightbackground=COLORS["line"])
        self.speed_chart.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        self.g_chart = tk.Canvas(charts, height=190, bg=COLORS["paper"], highlightthickness=1, highlightbackground=COLORS["line"])
        self.g_chart.grid(row=0, column=1, sticky="ew", padx=(5, 0))
        self.speed_chart.bind("<Configure>", lambda _event: self.draw_charts())
        self.g_chart.bind("<Configure>", lambda _event: self.draw_charts())

    def _bind_shortcuts(self):
        for modifier in ("Command", "Control"):
            self.root.bind_all(f"<{modifier}-s>", self._shortcut_save)
            self.root.bind_all(f"<{modifier}-o>", self._shortcut_open)
        self.root.bind_all("<space>", self._shortcut_space)
        self.root.bind_all("<KeyPress-r>", self._shortcut_reset)
        self.root.bind_all("<KeyPress-R>", self._shortcut_reset)

    def _shortcut_save(self, _event):
        self.save_project()
        return "break"

    def _shortcut_open(self, _event):
        if self.state not in ("running", "paused"):
            self.open_project()
        return "break"

    def _shortcut_space(self, event):
        if event.widget.winfo_class() in ("Button", "TButton", "Scale", "TScale", "Entry", "TEntry", "Text", "TCombobox"):
            return None
        if self.state == "running":
            self.pause_ride()
        elif self.state in ("idle", "paused"):
            self.start_ride()
        return "break"

    def _shortcut_reset(self, event):
        if event.widget.winfo_class() in ("Button", "TButton", "Scale", "TScale", "Entry", "TEntry", "Text", "TCombobox"):
            return None
        self.reset_ride()
        return "break"

    def _height_changed(self, *_args):
        if self.state in ("running", "paused"):
            return
        if self.state in ("finished", "failed"):
            self.reset_ride()
        self.start_height = max(0, min(100, int(round(self.height_var.get()))))
        self.height_output.configure(text=f"{self.start_height} m")
        self.points[0] = (INITIAL_POINTS[0][0], GROUND_Y - self.start_height * PIXELS_PER_METER)
        self.refresh_track()

    def _canvas_transform(self):
        width = max(1, self.track_canvas.winfo_width())
        height = max(1, self.track_canvas.winfo_height())
        scale = min(width / CANVAS_WIDTH, height / CANVAS_HEIGHT)
        offset_x = (width - CANVAS_WIDTH * scale) / 2
        offset_y = (height - CANVAS_HEIGHT * scale) / 2
        return scale, offset_x, offset_y

    def _to_canvas(self, x, y):
        scale, ox, oy = self._canvas_transform()
        return ox + x * scale, oy + y * scale

    def _from_canvas(self, x, y):
        scale, ox, oy = self._canvas_transform()
        return (x - ox) / scale, (y - oy) / scale

    def draw_track(self):
        if not hasattr(self, "track_canvas"):
            return
        canvas = self.track_canvas
        canvas.delete("static")
        scale, ox, oy = self._canvas_transform()
        def coords(x, y):
            return ox + x * scale, oy + y * scale

        canvas.create_rectangle(*coords(0, 0), *coords(CANVAS_WIDTH, CANVAS_HEIGHT), fill=COLORS["sky"], outline="", tags="static")
        for x in range(0, CANVAS_WIDTH + 1, 48):
            x1, y1 = coords(x, 0)
            x2, y2 = coords(x, CANVAS_HEIGHT)
            canvas.create_line(x1, y1, x2, y2, fill="#ffffff", stipple="gray50", tags="static")
        for y in range(0, CANVAS_HEIGHT + 1, 48):
            x1, y1 = coords(0, y)
            x2, y2 = coords(CANVAS_WIDTH, y)
            canvas.create_line(x1, y1, x2, y2, fill="#ffffff", stipple="gray50", tags="static")
        sun_x, sun_y = coords(852, 69)
        canvas.create_oval(sun_x - 28 * scale, sun_y - 28 * scale, sun_x + 28 * scale, sun_y + 28 * scale, fill="#ffd166", outline="", tags="static")

        ground = [coords(0, 395), coords(160, 355), coords(310, 394), coords(620, 382), coords(960, 375), coords(960, 460), coords(0, 460)]
        canvas.create_polygon(*[v for pair in ground for v in pair], fill=COLORS["ground"], outline="", smooth=True, tags="static")

        for sample in self.samples[::max(1, len(self.samples) // 20)]:
            px, py = sample["px"], sample["py"]
            ground_y = 397 - px / CANVAS_WIDTH * 18
            if ground_y - py < 28:
                continue
            x1, y1 = coords(px, py + 8)
            x2, y2 = coords(px, ground_y)
            base_x, base_y = coords(px + 13, ground_y)
            canvas.create_line(x1, y1, x2, y2, fill="white", width=max(5, 9 * scale), tags="static")
            canvas.create_line(x1, y1, x2, y2, fill="#65748e", width=max(2, 5 * scale), tags="static")
            canvas.create_line(x2, y2, base_x, base_y, fill="#8390a5", width=max(1, 3 * scale), tags="static")

        track_coords = [coords(sample["px"], sample["py"]) for sample in self.samples]
        flattened = [value for pair in track_coords for value in pair]
        canvas.create_line(*flattened, fill="#37345f", width=max(12, 19 * scale), capstyle="round", joinstyle="round", tags="static")
        canvas.create_line(*flattened, fill=COLORS["purple"], width=max(8, 13 * scale), capstyle="round", joinstyle="round", tags="static")
        canvas.create_line(*flattened, fill="#b6aaff", width=max(2, 3 * scale), dash=(2, 14), capstyle="round", tags="static")

        for index, (x, y) in enumerate(self.points):
            cx, cy = coords(x, y)
            if index == 0 or index == len(self.points) - 1:
                fill = COLORS["mint"] if index == 0 else COLORS["yellow"]
                label = "Start" if index == 0 else "Finish"
                radius = max(7, 13 * scale)
                canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=fill, outline="white", width=3, tags="static")
                canvas.create_text(cx, cy - 22 * scale, text=label, fill=COLORS["ink"], font=("Avenir Next", max(8, int(12 * scale)), "bold"), tags="static")
            else:
                radius = max(7, 13 * scale)
                outline = COLORS["ink"] if index == self.selected_point else "white"
                canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=COLORS["pink"], outline=outline, width=4, tags=("static", f"point-{index}"))
                canvas.create_oval(cx - 4 * scale, cy - 4 * scale, cx + 4 * scale, cy + 4 * scale, fill="white", outline="", tags="static")
        self.draw_failure_markers()
        canvas.create_text(*coords(46, 437), text="HEIGHT ↑", anchor="w", fill="#65728a", font=("Avenir Next", 9, "bold"), tags="static")
        canvas.create_text(*coords(910, 437), text="TRACK →", anchor="e", fill="#65728a", font=("Avenir Next", 9, "bold"), tags="static")

    def draw_failure_markers(self):
        scale, ox, oy = self._canvas_transform()
        for marker in self.failures:
            x, y = ox + marker["px"] * scale, oy + marker["py"] * scale
            color = COLORS["failure"] if marker["kind"] == "loss" else COLORS["warning"]
            radius = max(7, 11 * scale)
            self.track_canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=color, outline="white", width=2, tags="static")
            label = "!" if marker["kind"] == "loss" else "3"
            self.track_canvas.create_text(x, y, text=label, fill="white", font=("Avenir Next", max(8, int(11 * scale)), "bold"), tags="static")

    def draw_charts(self, current_distance=None):
        if not hasattr(self, "speed_chart"):
            return
        current_distance = self.ride_distance if current_distance is None else current_distance
        self._draw_chart(self.speed_chart, "speed", "#7057e8", current_distance)
        self._draw_chart(self.g_chart, "normal_g", "#19a681", current_distance)

    def _draw_chart(self, canvas, key, color, current_distance):
        canvas.delete("all")
        width = max(200, canvas.winfo_width())
        height = max(150, canvas.winfo_height())
        left, right, top, bottom = 44, width - 14, 20, height - 38
        values = [sample[key] for sample in self.samples]
        if not values:
            return
        if key == "speed":
            minimum = 0.0
            maximum = max(5.0, math.ceil((max(values) + 1) / 5) * 5)
        else:
            minimum = min(-0.5, math.floor(min(0.0, min(values)) * 2) / 2)
            maximum = max(3.5, math.ceil(max(3.0, max(values)) * 2) / 2)
        total = max(self.samples[-1]["s"], 1.0)
        def x_at(distance):
            return left + max(0.0, min(1.0, distance / total)) * (right - left)
        def y_at(value):
            return bottom - (value - minimum) / (maximum - minimum) * (bottom - top)

        for tick in range(5):
            value = minimum + (maximum - minimum) * tick / 4
            y = y_at(value)
            canvas.create_line(left, y, right, y, fill="#e8e7ef")
            canvas.create_text(left - 5, y, text=f"{value:.1f}", anchor="e", fill="#858399", font=("Avenir Next", 8))
        canvas.create_line(left, top, left, bottom, fill="#a6a4b3")
        canvas.create_line(left, bottom, right, bottom, fill="#a6a4b3")
        if key == "normal_g":
            limit_y = y_at(3)
            canvas.create_line(left, limit_y, right, limit_y, fill="#f2a900", dash=(5, 4))
        stride = max(1, len(self.samples) // max(50, width))
        selected = self.samples[::stride]
        if selected[-1] is not self.samples[-1]:
            selected.append(self.samples[-1])
        curve = [coordinate for sample in selected for coordinate in (x_at(sample["s"]), y_at(sample[key]))]
        if len(curve) >= 4:
            canvas.create_line(*curve, fill=color, width=2, smooth=True)
        canvas.create_line(x_at(current_distance), top, x_at(current_distance), bottom, fill=COLORS["pink"], dash=(4, 4))
        for marker in self.failures:
            marker_value = marker.get(key, 0.0)
            canvas.create_oval(x_at(marker["s"]) - 4, y_at(marker_value) - 4, x_at(marker["s"]) + 4, y_at(marker_value) + 4,
                               fill=COLORS["failure"] if marker["kind"] == "loss" else COLORS["warning"], outline="white")
        canvas.create_text(left, bottom + 16, text="0", anchor="w", fill="#858399", font=("Avenir Next", 8))
        canvas.create_text(right, bottom + 16, text=f"{total:.0f} m", anchor="e", fill="#858399", font=("Avenir Next", 8))
        canvas.create_text((left + right) / 2, height - 8, text="Track position", fill="#858399", font=("Avenir Next", 8))
        canvas.create_text(width / 2, 9, text="Speed (m/s)" if key == "speed" else "Normal g-force (g)",
                           fill=COLORS["ink"], font=("Avenir Next", 9, "bold"))

    def refresh_track(self):
        self.samples, self.barrier = build_ride_samples(self.points, self.start_height)
        if self.state == "idle" and self.failures:
            self.failures.clear()
            self.ride_status.configure(text="Track changed. Check it again before the ride.")
        self.draw_track()
        self.update_preview()
        self.draw_charts()

    def update_preview(self):
        if not self.samples:
            return
        top_speed = max(sample["speed"] for sample in self.samples)
        peak_g = max(self.samples, key=lambda sample: sample["normal_g"])
        self.speed_value.configure(text=f"{top_speed:.2f} m/s")
        self.g_value.configure(text=f"{peak_g['normal_g']:.2f} g")

    def _track_press(self, event):
        if self.state in ("running", "paused"):
            return
        x, y = self._from_canvas(event.x, event.y)
        candidates = [
            (math.hypot(x - self.points[index][0], y - self.points[index][1]), index)
            for index in range(1, len(self.points) - 1)
        ]
        distance, index = min(candidates)
        if distance > 25:
            self.selected_point = -1
            self.draw_track()
            return
        if self.state in ("finished", "failed"):
            self.reset_ride()
        self.selected_point = index
        self.dragging_point = index
        self.track_canvas.focus_set()
        self.draw_track()

    def _track_drag(self, event):
        index = self.dragging_point
        if index < 1:
            return
        x, y = self._from_canvas(event.x, event.y)
        low_x = self.points[index - 1][0] + MIN_POINT_X_GAP
        high_x = self.points[index + 1][0] - MIN_POINT_X_GAP
        self.points[index] = (
            max(low_x, min(high_x, x)),
            max(112.0, min(380.0, y)),
        )
        self.refresh_track()

    def _track_release(self, _event):
        self.dragging_point = -1

    def nudge_selected(self, dx, dy):
        index = self.selected_point
        if index < 1 or self.state in ("running", "paused"):
            return "break"
        if self.state in ("finished", "failed"):
            self.reset_ride()
        x, y = self.points[index]
        low_x = self.points[index - 1][0] + MIN_POINT_X_GAP
        high_x = self.points[index + 1][0] - MIN_POINT_X_GAP
        self.points[index] = (
            max(low_x, min(high_x, x + dx)),
            max(112.0, min(380.0, y + dy)),
        )
        self.refresh_track()
        return "break"

    def set_state(self, state, message):
        self.state = state
        self.ride_status.configure(text=message)
        active = state in ("running", "paused")
        self.height_scale.configure(state="disabled" if active else "normal")
        self.reset_track_button.configure(state="disabled" if active else "normal")
        self.open_button.configure(state="disabled" if active else "normal")
        self.start_button.configure(
            state="disabled" if state in ("running", "finished", "failed") else "normal",
            text="▶  Resume ride" if state == "paused" else "▶  Start ride",
        )
        self.pause_button.configure(state="normal" if state == "running" else "disabled")
        self.reset_button.configure(state="normal" if state != "idle" else "disabled")

    def start_ride(self):
        if self.state == "paused":
            self.set_state("running", "Ride resumed. Your track is locked until reset.")
            self.last_frame = 0
            self.after_id = self.root.after(16, self._tick)
            return
        if self.state != "idle":
            return
        self.failures.clear()
        self.last_warning_distance = -math.inf
        self.last_negative_distance = -math.inf
        self.ride_distance = 0.0
        self.refresh_track()
        if self.barrier is not None:
            marker = {**self.barrier, "kind": "loss", "label": "Track rises above the starting height.", "normal_g": 0.0}
            self.failures.append(marker)
            self.draw_track()
            self.draw_charts()
            self.ride_status.configure(
                text=f"This hill is higher than the {self.start_height} m starting crest. Lower the hill or raise the starting height, then try again."
            )
            return
        if len(self.samples) < 3 or self.samples[-1]["s"] <= 0:
            self.set_state("finished", "There is no reachable track to ride. Reset to edit the track.")
            return
        self.ride_end_distance = max(0.0, self.samples[-1]["s"] - TRAIN_SPACING * 2)
        self.draw_car(sample_at(self.samples, 0))
        self.set_state("running", "Away we go! Track editing is locked during the ride.")
        self.last_frame = 0
        self.after_id = self.root.after(16, self._tick)

    def _tick(self):
        if self.state != "running":
            return
        now = time.perf_counter()
        dt = min((now - self.last_frame) if self.last_frame else 0.016, 0.05)
        self.last_frame = now
        current = sample_at(self.samples, self.ride_distance)
        acceleration = -GRAVITY * math.sin(current["angle"])
        advance = max(0.0, current["speed"] * dt + 0.5 * max(0.0, acceleration) * dt * dt)
        self.ride_distance = min(self.ride_end_distance, self.ride_distance + advance)
        sample = sample_at(self.samples, self.ride_distance)
        self.draw_car(sample)
        self.speed_value.configure(text=f"{sample['speed']:.2f} m/s")
        self.g_value.configure(text=f"{sample['normal_g']:.2f} g")

        if sample["normal_g"] < 0 and self.ride_distance - self.last_negative_distance >= 2.5:
            self.failures.append({
                **sample, "kind": "loss",
                "label": f"Negative normal g-force ({sample['normal_g']:.2f} g). Cart kept on track.",
            })
            self.last_negative_distance = self.ride_distance
            self.ride_status.configure(text="Bump warning: normal g-force is below 0 g. The cart stays on the track in this simulation.")
            self.draw_track()
        if sample["normal_g"] > 3 and self.ride_distance - self.last_warning_distance >= 2.5:
            self.failures.append({**sample, "kind": "high", "label": "Above 3 g: high normal g-force."})
            self.last_warning_distance = self.ride_distance
            self.draw_track()
        self.draw_charts(self.ride_distance)

        if self.ride_distance >= self.ride_end_distance - 0.01:
            self.set_state("finished", "Ride complete! Reset to edit the track or try another run.")
            return
        self.after_id = self.root.after(30, self._tick)

    def draw_car(self, sample):
        canvas = self.track_canvas
        canvas.delete("car")
        if not sample:
            return
        for index in range(2, -1, -1):
            distance = sample["s"] + index * TRAIN_SPACING
            if distance > self.samples[-1]["s"]:
                continue
            car = sample_at(self.samples, distance)
            center_x, center_y = self._to_canvas(car["px"], car["py"] - 13)
            scale, _, _ = self._canvas_transform()
            angle = car["angle"]
            dx, dy = math.cos(angle), math.sin(angle)
            nx, ny = -dy, dx
            length, width = 17 * scale, 9 * scale
            corners = [
                (center_x + dx * along * length + nx * across * width,
                 center_y + dy * along * length + ny * across * width)
                for along, across in ((-1, -1), (1, -1), (1, 1), (-1, 1))
            ]
            self.track_canvas.create_polygon(
                *[coordinate for pair in corners for coordinate in pair],
                fill=COLORS["pink"], outline="white", width=2, tags="car",
            )
            self.track_canvas.create_oval(center_x - 3 * scale, center_y - 3 * scale, center_x + 3 * scale, center_y + 3 * scale,
                                          fill="#fff3a8", outline="", tags="car")

    def pause_ride(self):
        if self.state != "running":
            return
        if self.after_id is not None:
            self.root.after_cancel(self.after_id)
            self.after_id = None
        self.set_state("paused", "Ride paused. Track editing stays locked until reset.")

    def reset_ride(self):
        if self.after_id is not None:
            self.root.after_cancel(self.after_id)
            self.after_id = None
        self.ride_distance = 0.0
        self.failures.clear()
        self.last_warning_distance = -math.inf
        self.last_negative_distance = -math.inf
        self.track_canvas.delete("car")
        self.set_state("idle", "Ready when you are. Shape the track, then start your ride.")
        self.refresh_track()

    def reset_track(self):
        self.reset_ride()
        self.points = list(INITIAL_POINTS)
        self.height_var.set(DEFAULT_HEIGHT)
        self.start_height = DEFAULT_HEIGHT
        self.points[0] = (INITIAL_POINTS[0][0], GROUND_Y - DEFAULT_HEIGHT * PIXELS_PER_METER)
        self.project_status.configure(text="")
        self.refresh_track()

    def save_project(self):
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save Loop Lab project",
            defaultextension=".json",
            initialfile="loop-lab-coaster.json",
            filetypes=[("Loop Lab project", "*.json"), ("All files", "*")],
        )
        if not path:
            self.project_status.configure(text="Save cancelled.")
            return
        try:
            project = create_project(self.start_height, self.points)
            Path(path).write_text(json.dumps(project, indent=2), encoding="utf-8")
        except (OSError, TypeError, ValueError) as error:
            self.project_status.configure(text=f"Could not save project: {error}")
            messagebox.showerror("Could not save project", str(error), parent=self.root)
            return
        self.project_status.configure(text=f"Saved {Path(path).name}.")

    def open_project(self):
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Open Loop Lab project",
            filetypes=[("Loop Lab project", "*.json"), ("All files", "*")],
        )
        if not path:
            self.project_status.configure(text="Open cancelled.")
            return
        try:
            project = json.loads(Path(path).read_text(encoding="utf-8"))
            height, points = validate_project(project)
        except (OSError, json.JSONDecodeError, ValueError) as error:
            self.project_status.configure(text=f"Could not open project: {error}")
            messagebox.showerror("Could not open project", str(error), parent=self.root)
            return
        self.reset_ride()
        self.points = points
        self.height_var.set(height)
        self.start_height = height
        self.points[0] = (INITIAL_POINTS[0][0], GROUND_Y - height * PIXELS_PER_METER)
        self.refresh_track()
        self.project_status.configure(text=f"Opened {Path(path).name}.")


def main():
    root = tk.Tk()
    CoasterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
