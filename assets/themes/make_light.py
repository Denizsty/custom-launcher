"""dark.qss'ten light.qss üretir (renk eşlemesi). Temayı değiştirdikten sonra çalıştırın:
    python3 assets/themes/make_light.py
"""
import pathlib
import re

HERE = pathlib.Path(__file__).parent
M = {
    "#0b0d12": "#f4f5f9", "#e5e7ef": "#1f2937", "#171b26": "#ffffff", "#2d3446": "#d4d8e2", "#11131c": "#ffffff",
    "#121526": "#f8f8fc", "#171331": "#f1effd", "#1e2333": "#e3e6ee", "#ffffff": "#111827", "#7b8299": "#6b7280",
    "#131722": "#ffffff", "#252b3b": "#d4d8e2", "#323a50": "#b9c0cf", "#151a27": "#ffffff", "#161a25": "#ffffff",
    "#262c3d": "#d4d8e2", "#d6d9e4": "#1f2937", "#1d2230": "#eef0f6", "#39415a": "#b9c0cf", "#121620": "#e5e8f0",
    "#4e5468": "#9aa1b2", "#12151d": "#f0f1f5", "#1b1f2b": "#e6e8ef", "#0e1118": "#eceef4", "#1a1e2a": "#e3e6ee",
    "#5e657c": "#6b7280", "#b9bdcc": "#374151", "#151925": "#e3e6ee", "#c8ccda": "#374151", "#6b7289": "#6b7280",
    "#232939": "#d4d8e2", "#161a24": "#ffffff", "#12151e": "#fbfbfd", "#202533": "#e1e4ec", "#1a1f2b": "#ffffff",
    "#141822": "#f7f8fb", "#949bb0": "#4b5563", "#646b82": "#6b7280", "#3a4054": "#c4c9d4", "#171b25": "#eef0f5",
    "#242a39": "#d9dce4", "#08090d": "#ffffff", "#4c3f91": "#a5a8f5", "#10131a": "#f7f8fb", "#3b3170": "#c7c9fb",
    "#f9a8d4": "#be185d", "#7dd3fc": "#0369a1", "#c4b5fd": "#6d28d9", "#6ee7b7": "#047857", "#fcd34d": "#b45309",
    "#93c5fd": "#1d4ed8", "#34d399": "#059669", "#60a5fa": "#2563eb", "#fb923c": "#c2410c", "#fb7185": "#e11d48",
    "#fda4af": "#be123c", "#fecdd3": "#9f1239", "#b4b8ff": "#4f46e5", "#191d29": "#eef0f5", "#1a1f2c": "#eef0f6",
    "#22273a": "#d9dce4", "#2a3043": "#d4d8e2", "#8d94ab": "#6b7280",
}
# Renkli zemin üzerindeki beyaz yazılar beyaz kalmalı
KEEP_WHITE = ("QPushButton#Primary {", "QToolButton#UpdateAvailable {", "QToolButton#AddButton {")

dark = (HERE / "dark.qss").read_text(encoding="utf-8")
light = re.sub(r"#[0-9a-fA-F]{6}\b", lambda m: M.get(m.group(0).lower(), m.group(0)), dark)
for sel in KEEP_WHITE:
    light = re.sub(re.escape(sel) + r"([^}]*?color: )#111827", sel + r"\g<1>#ffffff", light)
light = light.replace('"Gece Yarısı" karanlık teması', "açık tema (make_light.py ile dark.qss'ten üretildi)")
(HERE / "light.qss").write_text(light, encoding="utf-8")
print("light.qss güncellendi")
