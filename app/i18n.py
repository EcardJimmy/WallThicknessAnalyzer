"""User-interface languages: English (source strings) and Traditional Chinese.

* ``tr(text)`` translates a source string (English; the DFM band names of the
  spec are Chinese and get English names instead). Strings with ``{fields}``
  are templates: ``tr("Saved {path}", path=p)``.
* ``tr_message(text)`` translates a finished message (status bar, progress)
  by matching it against the templates.
* ``retranslate(widget)`` switches every static text of a widget tree (labels,
  buttons, actions, group boxes, tabs, combo items, headers, docks) to the
  current language. It recognises texts in either language, so it can be
  run any number of times; dynamic texts are rebuilt by their owners.

The choice is kept in QSettings.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

LANGUAGES = {"en": "English", "zh_TW": "繁體中文"}
DEFAULT = "en"

ZH: dict[str, str] = {
    # Ribbon
    "THICKNESS": "肉厚", "workspace": "工作區",
    "ANALYSIS": "分析", "VIEW": "檢視", "OPTIONS": "選項",
    "FILE": "檔案", "ANALYZE": "分析", "INSPECT": "檢查", "DISPLAY": "顯示", "EXPORT": "匯出",
    "ORIENT": "方位", "CAMERA": "相機", "LANGUAGE": "語言",
    # Actions
    "Open STEP / IGES": "開啟 STEP / IGES",
    "Load result": "載入結果",
    "Save result": "儲存結果",
    "Run wall thickness": "執行肉厚分析",
    "Cancel": "取消",
    "Section": "剖面",
    "Section plane and section thickness": "剖切平面與剖面肉厚",
    "2D section view": "2D 剖面視圖",
    "Export CSV": "匯出 CSV",
    "Export section DXF": "匯出剖面 DXF",
    "Fit": "全部顯示",
    "Home (isometric)": "首頁（等角）",
    "Front": "前視", "Top": "上視", "Right": "右視",
    "Perspective": "透視",
    "Perspective / parallel (isometric) projection": "透視 / 平行（等角）投影",
    "Face edges": "面邊線",
    "Smooth colours": "平滑色彩",
    "Smooth / discrete thickness colours": "平滑 / 分段肉厚色彩",
    "Display sphere": "顯示內切球",
    "Transparency": "透明",
    "On the fly": "即時查詢",
    "Query thickness under the cursor": "查詢游標下的肉厚",
    "Mark thickness": "標示肉厚",
    "Click the model to pin a thickness label at the clicked point": "點擊模型，在點擊處標示肉厚",
    "Clear marks": "清除標示",
    "Remove all thickness marks": "移除所有肉厚標示",
    "Undo last mark": "復原上一個標示",
    "Display language": "介面語言",
    "Thickness (mm)": "肉厚 (mm)",
    # Docks
    "BROWSER": "模型樹", "WALL THICKNESS": "肉厚分析", "STATISTICS": "統計", "SECTION VIEW": "剖面視圖",
    # Analysis panel
    "Inputs": "輸入", "Options": "選項", "Colors": "色階", "Sections": "剖面",
    "Selection": "選取",
    "No selection": "未選取",
    "Check solids or select faces in the model tree": "在模型樹勾選實體或選取面",
    "Method": "方法",
    "Sphere": "內切球法",
    "Ray Casting": "射線法",
    "Hybrid (V0.5)": "混合法 (V0.5)",
    "Precision": "精度",
    "Mode": "模式",
    "Quick": "快速", "Standard": "標準", "Fine": "精細", "High": "高精度",
    "Custom": "自訂",
    "Tolerance": "公差",
    "Sag": "弦高",
    "Step": "取樣間距",
    "Exact B-Rep verification": "精確 B-Rep 驗證",
    "Thread/Tap": "螺紋/攻牙",
    "Include Thread/Tap analysis (P2)": "包含螺紋/攻牙分析 (P2)",
    "Run": "執行",
    "Focus": "焦點篩選",
    "Thickness display": "肉厚顯示",
    "Query thickness under the cursor; when off, click to query": "查詢游標下的肉厚；關閉時改為點擊查詢",
    "Discrete": "分段",
    "Smooth": "平滑",
    "Continuous colours, interpolated per face (no sawtooth at sample borders)":
        "連續色彩，逐面內插（取樣邊界無鋸齒）",
    "One flat colour per sample and per level": "每個取樣點、每個色階一種顏色",
    "Graphics": "圖形",
    "Show face edges": "顯示面邊線",
    "No sharp edge": "排除銳邊",
    "Hide areas closer than this distance to a convex sharp edge of their face.\n"
    "Near such edges the inscribed sphere shrinks to zero by definition.\n"
    "Hidden areas are excluded from the statistics.":
        "隱藏距離面的凸銳邊小於此距離的區域。\n依定義，內切球在這類邊附近會縮小到零。\n隱藏區域不列入統計。",
    "Include concave edges": "包含凹邊",
    "Also hide areas near concave sharp edges (e.g. rib roots).\n"
    "Off by default: material accumulation there is a real sink-mark risk (WT004).":
        "同時隱藏凹銳邊附近的區域（例如肋根部）。\n預設關閉：該處肉厚堆積是真實的縮痕風險 (WT004)。",
    "Reset visual properties": "重設顯示屬性",
    # Colors
    "Uniform levels": "均分色階",
    "DFM bands (§8)": "DFM 分級 (§8)",
    "Scale": "色階",
    "Levels": "階數",
    "Range": "範圍",
    "Auto": "自動",
    "Fit the range to the 2–98 % (area) thickness of the visible result;\nuncheck to set the range by hand":
        "依可見結果 2–98 %（面積）的肉厚自動設定範圍；\n取消勾選可手動設定",
    "Band": "等級", "Upper (mm)": "上限 (mm)", "Color": "顏色", "Area %": "面積 %",
    "Reset colors": "重設色彩",
    "Area % is weighted by surface area of valid samples.": "面積 % 以有效取樣點的表面積加權。",
    # Sections
    "Cut the model with a plane and measure the wall thickness in the section": "以平面剖切模型並量測剖面肉厚",
    "Sections need the CAD model: open the STEP file": "剖面需要 CAD 模型：請開啟 STEP 檔",
    "Plane": "平面",
    "Normal": "法向",
    "Display": "顯示",
    "Clip model": "裁切模型",
    "Hide the part on one side of the plane": "隱藏平面一側的模型",
    "Flip side": "反轉側",
    "Drag plane in 3D": "在 3D 中拖曳平面",
    "Move (arrow / plane) and rotate (normal) the plane in the 3D view": "在 3D 視圖中移動與旋轉平面",
    "Thickness labels": "肉厚標籤",
    "Section thickness": "剖面肉厚",
    "Min": "最小", "Mean": "平均", "Max": "最大",
    "Look at": "正視",
    "View the section face straight on": "正對剖面觀看",
    "2D View": "2D 視圖",
    "Export DXF": "匯出 DXF",
    "Section thickness: largest circle in the section plane tangent at each contour point (2D Sphere). "
    "Points limited by a convex corner are greyed and excluded.":
        "剖面肉厚：在剖面內與各輪廓點相切的最大圓（2D 內切球）。受凸角限制的點以灰色顯示並排除。",
    "Computing": "計算中",
    "The plane does not cut the model.": "平面未切到模型。",
    "{n} contour(s), {length} mm long; {excluded}% corner-limited; {seconds} s":
        "{n} 條輪廓，總長 {length} mm；{excluded}% 受角落限制；{seconds} 秒",
    "No section.\nEnable Section in the Sections tab.": "沒有剖面。\n請在「剖面」頁啟用剖面。",
    " (corner)": "（角落）",
    # Statistics
    "OK": "合格", "Thin": "過薄", "Thick": "過厚", "Valid": "有效", "Hidden": "隱藏", "Samples": "取樣數",
    "Hover the model to query thickness": "將游標移到模型上查詢肉厚",
    "(near sharp edge, hidden)": "（靠近銳邊，已隱藏）",
    # Model tree
    "{n} solid(s)": "{n} 個實體",
    "{n} faces, {volume} mm³": "{n} 個面，{volume} mm³",
    "{n} face(s)": "{n} 個面",
    "All solids": "所有實體",
    # Status bar, dialogs, progress
    "Open a STEP or IGES file to start": "請開啟 STEP 或 IGES 檔案",
    "Open CAD model": "開啟 CAD 模型",
    "Loading {path}": "載入中 {path}",
    "Reading {name}": "讀取 {name}",
    "Tessellating for display": "產生顯示網格",
    "Loaded {solids} solid(s), {faces} faces.": "已載入 {solids} 個實體、{faces} 個面。",
    "No solid": "沒有實體",
    "The file contains no closed solid to analyse.": "檔案中沒有可分析的封閉實體。",
    "Check at least one solid or select faces.": "請至少勾選一個實體或選取面。",
    "Analysing": "分析中",
    "Analysis done: {samples} samples in {seconds} s": "分析完成：{samples} 個取樣點，{seconds} 秒",
    "Analysis cancelled": "分析已取消",
    "Analysis complete": "分析完成",
    "Tessellating": "網格化",
    "Sampling surface": "表面取樣",
    "{n} samples; building BVH": "{n} 個取樣點；建立 BVH",
    "Detecting sharp edges": "偵測銳邊",
    "Ray casting": "射線法",
    "Ray casting done": "射線法完成",
    "Sphere: upper bound": "內切球：上界",
    "Sphere: bisection {k}": "內切球：二分法 {k}",
    "Sphere: exact B-Rep verification": "內切球：精確 B-Rep 驗證",
    "Sphere done": "內切球完成",
    "Mark thickness: click the model to pin a label (drag still rotates; Ctrl+Z removes the last mark)":
        "標示肉厚：點擊模型即可標示（拖曳仍為旋轉；Ctrl+Z 移除上一個標示）",
    "Section failed: {error}": "剖面計算失敗：{error}",
    "No section to export: enable Section first.": "沒有可匯出的剖面：請先啟用剖面。",
    "Exported {path}": "已匯出 {path}",
    "Saved {path}": "已儲存 {path}",
    "Loaded result {path} ({samples} samples)": "已載入結果 {path}（{samples} 個取樣點）",
    "Language: {name}": "介面語言：{name}",
}

# Surface types in the model tree ("Sphere" is also a method name above).
SURFACES_ZH = {"Plane": "平面", "Cylinder": "圓柱面", "Cone": "圓錐面", "Sphere": "球面", "Torus": "環面",
               "Bezier": "Bezier 曲面", "BSpline": "BSpline 曲面", "Revolution": "旋轉面",
               "Extrusion": "擠出面", "Offset": "偏移面", "Other": "其他"}

# DFM band names (spec §8, Chinese) in English.
EN: dict[str, str] = {"極薄": "Critically thin", "嚴重過薄": "Very thin", "過薄": "Thin", "正常": "Normal",
                      "偏厚": "Slightly thick", "過厚": "Thick", "嚴重過厚": "Very thick"}

SUFFIXES = (" ▾", "…", ":", " ")

_lang = DEFAULT
_listeners: list[Callable[[str], None]] = []


def language() -> str:
    return _lang


def set_language(code: str, save: bool = True) -> None:
    global _lang
    _lang = code if code in LANGUAGES else DEFAULT
    if save:
        try:
            from PySide6.QtCore import QSettings
            QSettings("WallThicknessAnalyzer", "WallThicknessAnalyzer").setValue("language", _lang)
        except Exception:  # noqa: BLE001 - settings are a convenience
            pass


def load_language() -> str:
    """Language saved by the last session (English if none)."""
    try:
        from PySide6.QtCore import QSettings
        code = QSettings("WallThicknessAnalyzer", "WallThicknessAnalyzer").value("language", DEFAULT)
    except Exception:  # noqa: BLE001
        code = DEFAULT
    set_language(str(code), save=False)
    return _lang


# ---------------------------------------------------------------- lookups
_REV_ZH = {v: k for k, v in ZH.items()}
_REV_EN = {v: k for k, v in EN.items()}


def _lookup(text: str, table: dict[str, str]) -> Optional[str]:
    """Exact match, else with a trailing ' ▾' / '…' / ':' / shortcut '  (X)' kept."""
    if text in table:
        return table[text]
    if "  (" in text:  # action tool tip with its shortcut
        head, tail = text.split("  (", 1)
        got = _lookup(head, table)
        return None if got is None else f"{got}  ({tail}"
    for suf in SUFFIXES:
        if text.endswith(suf) and len(text) > len(suf):
            got = _lookup(text[: -len(suf)], table)
            if got is not None:
                return got + suf
    return None


def source(text: str) -> str:
    """The source string of a text shown in either language."""
    if _lookup(text, ZH) is not None:  # already a source string (e.g. "Normal" vs the band 正常)
        return text
    for table in (_REV_ZH, _REV_EN):
        got = _lookup(text, table)
        if got is not None:
            return got
    return text


def tr(text: str, **fields) -> str:
    if _lang == "zh_TW":
        out = _lookup(text, ZH)
    else:
        out = _lookup(text, EN)
    out = text if out is None else out
    return out.format(**fields) if fields else out


def tr_surface(name: str) -> str:
    return SURFACES_ZH.get(name, name) if _lang == "zh_TW" else name


# Templates as regular expressions, to translate finished messages.
_TEMPLATES = []
for _k in ZH:
    if "{" in _k:
        _pat = re.escape(_k)
        _pat = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>.+?)", _pat)
        _TEMPLATES.append((re.compile(f"^{_pat}$", re.S), _k))
for _k, _v in ZH.items():
    if "{" in _v:
        _pat = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>.+?)", re.escape(_v))
        _TEMPLATES.append((re.compile(f"^{_pat}$", re.S), _k))


def tr_message(text: str) -> str:
    """Translate a finished message: exact, template or 'prefix: message'."""
    src = source(text)
    if src != text or text in ZH:
        return tr(src)
    for rx, key in _TEMPLATES:
        m = rx.match(text)
        if m:
            return tr(key, **m.groupdict())
    if ": " in text:  # "<solid name>: <engine message>"
        head, tail = text.split(": ", 1)
        return f"{head}: {tr_message(tail)}"
    if ". " in text:  # "Loaded ... faces. <notes>"
        head, tail = text.split(". ", 1)
        first = tr_message(head + ".")
        if first != head + ".":
            return f"{first} {tail}"
    return text


def tr_any(text: str) -> str:
    """A static text in either language, in the current language."""
    return tr(source(text))


# ---------------------------------------------------------------- widgets
def retranslate(root) -> None:
    """Switch the static texts of ``root`` and its children to the current language."""
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import (QAbstractButton, QComboBox, QDockWidget, QGroupBox, QLabel, QLineEdit,
                                   QTableWidget, QTabWidget, QToolButton, QWidget)

    def tip(o):
        t = o.toolTip()
        if t:
            o.setToolTip(tr_any(t))

    objs = [root] + root.findChildren(QWidget) + root.findChildren(QAction)
    for o in objs:
        if o.property("i18n_skip"):
            continue
        if isinstance(o, QAction):
            o.setText(tr_any(o.text()))
            tip(o)
            continue
        if isinstance(o, QToolButton) and o.defaultAction() is not None:
            continue  # follows its action
        if isinstance(o, QAbstractButton):
            o.setText(tr_any(o.text()))
        elif isinstance(o, QLabel):
            if "<" not in o.text():  # rich texts are rebuilt by their owners
                o.setText(tr_any(o.text()))
        elif isinstance(o, QGroupBox):
            o.setTitle(tr_any(o.title()))
        elif isinstance(o, QTabWidget):
            for i in range(o.count()):
                o.setTabText(i, tr_any(o.tabText(i)))
        elif isinstance(o, QDockWidget):
            o.setWindowTitle(tr_any(o.windowTitle()))
        elif isinstance(o, QComboBox):
            for i in range(o.count()):
                o.setItemText(i, tr_any(o.itemText(i)))
        elif isinstance(o, QLineEdit) and o.isReadOnly():
            o.setText(tr_any(o.text()))
        elif isinstance(o, QTableWidget):
            for i in range(o.columnCount()):
                it = o.horizontalHeaderItem(i)
                if it is not None:
                    it.setText(tr_any(it.text()))
        if isinstance(o, QWidget) and o is not root:
            tip(o)
