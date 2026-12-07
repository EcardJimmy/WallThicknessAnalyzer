# Wall Thickness Analyzer

壁厚分析桌面軟體。規格見 [docs/Wall_Thickness_Analysis.md](docs/Wall_Thickness_Analysis.md)。

目前版本：**V0.1 Prototype**（規格 §14）

## 安裝

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## 使用

```powershell
# 桌面介面
.venv\Scripts\python main.py [model.step]

# 批次分析（不需 GUI）
.venv\Scripts\python main.py analyze model.step --method sphere --preset standard --csv out.csv --npz out.npz
```

程式內呼叫（與 GUI 無關的 `ThicknessEngine`）：

```python
from analysis import ThicknessEngine
from data import AnalysisConfig, Method

engine = ThicknessEngine(AnalysisConfig.preset("standard", method=Method.SPHERE))
model = engine.load("part.step")
result = engine.analyze(model)          # ThicknessResultSet（NumPy 陣列）
print(result.statistics())              # 依表面積加權
print(result.record(0))                 # 規格 §9.1 ThicknessResult
```

## 測試

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python tests\model_factory.py   # 輸出驗證模型 STEP 至 tests/models/
```

## V0.1 範圍

| 功能 | 狀態 |
|---|---|
| STEP / IGES 讀取、檢查修復、Solid/Face 拓樸 | ✅ |
| 模型樹（Solid 勾選、Face 選取） | ✅ |
| 網格與 Face ID、依 Step 取樣、精確曲面點與法向量 | ✅ |
| Ray Casting + B-Rep 精確複驗 | ✅ |
| Sphere 內切球 + B-Rep 精確複驗 | ✅ |
| 色階（Discrete / Smooth、自訂分界與顏色）、圖例 | ✅ |
| Focus 上下限篩選、透明度 | ✅ |
| On the fly 滑鼠查詢、內切球顯示 | ✅ |
| 統計（面積加權）、各色階面積比例 | ✅ |
| CSV 匯出、結果 NPZ 存取、CLI | ✅ |
| Hybrid、DFM、HTML/PDF 報告 | V0.5 |
| 剖面、No sharp edge | V0.4 |
| CATIA 整合、EXE | V1.0 |
| STL 輸入 | 未排程（無 B-Rep，需走純網格路徑） |

## 演算法摘要

- **取樣**：每個 BRepMesh 三角形細分為 n² 個子三角形（n = ⌈最長邊 / Step⌉），每個子三角形中心一個樣本；子三角形即顯示網格（一格一樣本），其面積即統計權重。非平面面以 (u,v) 求精確曲面點與法向量。
- **Ray Casting**：沿內法向在 Open3D BVH 上找第一個「離開材料」的交點（射線方向與交點三角形外法向同向），再以 `IntCurvesFace_Intersector`（曲面）或解析平面求精確距離。
- **Sphere**：上限為射線長度的一半；在網格上對半徑做向量化二分搜尋（可行條件：球心至網格距離 ≥ r − sag）；再以精確接觸點 q 求切於 P 且過 q 的球半徑 r = |P−q|² / (2 n·(P−q))，並將球心投影回接觸面迭代收斂。投影落在面修剪範圍外時改用網格接觸點（凹邊接觸）。
- 尖銳凸邊附近的內切球會依定義縮小（球同時受側面限制），因此最小值常出現在邊緣；V0.4 的 No sharp edge 選項將處理顯示與統計。
