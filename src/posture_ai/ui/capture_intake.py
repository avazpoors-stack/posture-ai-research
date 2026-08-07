"""Tkinter P1 capture-intake app; no diagnostic or model functionality."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from posture_ai.ui.capture_import import APP_DATA_ROOT, import_capture


class CaptureIntakeApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Posture AI — P1 Capture Intake")
        self.geometry("780x610")
        self.selected: list[Path] = []
        self._build()

    def _build(self) -> None:
        root = ttk.Frame(self, padding=16)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="ثبت محلی عکس‌های Pilot پژوهشی", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(root, text="این ابزار فقط عکس و metadata را در پوشهٔ محلی ذخیره می‌کند؛ هیچ AI یا نتیجهٔ پزشکی تولید نمی‌کند.", wraplength=720).pack(anchor="w", pady=(4, 14))

        form = ttk.LabelFrame(root, text="اطلاعات Session", padding=10)
        form.pack(fill="x")
        self.subject = self._field(form, 0, "شناسهٔ ناشناس فرد", "subject_001")
        self.session = self._field(form, 1, "شناسهٔ Session", "pilot_001_session_001")
        self.operator = self._field(form, 2, "شناسهٔ Operator", "operator_01")
        self.camera = self._field(form, 3, "مدل دوربین/موبایل", "")
        self.distance = self._field(form, 4, "فاصلهٔ دوربین (متر)", "3.0")
        self.height = self._field(form, 5, "ارتفاع لنز (متر)", "1.1")

        capture = ttk.LabelFrame(root, text="عکس انتخاب‌شده", padding=10)
        capture.pack(fill="x", pady=12)
        self.view = tk.StringVar(value="front")
        for label, value in (("روبرو", "front"), ("پشت", "back"), ("چپ", "side_left"), ("راست", "side_right")):
            ttk.Radiobutton(capture, text=label, value=value, variable=self.view).pack(side="left", padx=8)
        ttk.Button(capture, text="انتخاب عکس‌ها", command=self._choose).pack(side="left", padx=18)
        self.selection_label = ttk.Label(capture, text="عکسی انتخاب نشده")
        self.selection_label.pack(side="left")

        opts = ttk.Frame(root)
        opts.pack(fill="x")
        self.clothing_fit = tk.StringVar(value="not_recorded")
        self.ear_visibility = tk.StringVar(value="not_recorded")
        ttk.Label(opts, text="پوشش:").pack(side="left")
        ttk.Combobox(opts, textvariable=self.clothing_fit, state="readonly", width=17, values=("not_recorded", "fitted", "regular", "loose_or_layered")).pack(side="left", padx=5)
        ttk.Label(opts, text="نمایانی گوش:").pack(side="left", padx=(15, 0))
        ttk.Combobox(opts, textvariable=self.ear_visibility, state="readonly", width=17, values=("not_recorded", "both", "left_only", "right_only", "neither")).pack(side="left", padx=5)

        ttk.Button(root, text="ذخیرهٔ محلی عکس و metadata", command=self._save).pack(fill="x", pady=14)
        self.log = tk.Text(root, height=10, wrap="word")
        self.log.pack(fill="both", expand=True)
        self.log.insert("end", f"محل ذخیرهٔ محلی برنامه:\n{APP_DATA_ROOT}\n\n")
        self.log.config(state="disabled")

    def _field(self, parent: ttk.Widget, row: int, label: str, default: str) -> tk.StringVar:
        value = tk.StringVar(value=default)
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(parent, textvariable=value, width=42).grid(row=row, column=1, sticky="ew", padx=8, pady=3)
        return value

    def _choose(self) -> None:
        paths = filedialog.askopenfilenames(filetypes=[("Image files", "*.jpg *.jpeg *.png")])
        self.selected = [Path(path) for path in paths]
        self.selection_label.config(text=f"{len(self.selected)} عکس انتخاب شد")

    def _write_log(self, message: str) -> None:
        self.log.config(state="normal")
        self.log.insert("end", message + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _save(self) -> None:
        if not self.selected:
            messagebox.showwarning("عکس لازم است", "ابتدا یک یا چند عکس انتخاب کن.")
            return
        try:
            base = {
                "subject_id": self.subject.get().strip(),
                "capture_session_id": self.session.get().strip(),
                "view": self.view.get(),
                "protocol_version": "0.1",
                "camera_make_model": self.camera.get().strip(),
                "lens_mode": "native_standard",
                "camera_distance_m": float(self.distance.get()),
                "lens_height_m": float(self.height.get()),
                "operator_id": self.operator.get().strip(),
                "retake_index": 0,
                "tripod_used": True,
                "camera_level_checked": True,
                "image_width": 3024,
                "image_height": 4032,
                "clothing_fit": self.clothing_fit.get(),
                "ear_visibility": self.ear_visibility.get(),
                "retake_required": False,
                "retake_reasons": [],
            }
            for source in self.selected:
                metadata_path = import_capture(source, base)
                self._write_log(f"ذخیره شد: {metadata_path.name}")
            messagebox.showinfo("ذخیره شد", f"{len(self.selected)} عکس در فضای محلی برنامه ثبت شد.")
            self.selected = []
            self.selection_label.config(text="عکسی انتخاب نشده")
        except Exception as exc:
            messagebox.showerror("خطا", str(exc))


def main() -> None:
    CaptureIntakeApp().mainloop()


if __name__ == "__main__":
    main()
