# Wall Thickness Analyzer

壁厚分析桌面軟體。規格見 [docs/Wall_Thickness_Analysis.md](docs/Wall_Thickness_Analysis.md)，操作說明見 [使用手冊 docs/User_Manual.md](docs/User_Manual.md)。

目前版本：**V0.1 Prototype**（規格 §14）

## 執行（批次檔）

| 檔案 | 用途 |
|---|---|
| `run.bat` | 開啟桌面介面。可直接雙擊，或把 STEP 檔拖曳到上面直接開啟 |
| `tools\create_shortcut.bat` | 在桌面建立「Wall Thickness Analyzer」捷徑（使用程式圖示 `resources\icons\app.ico`）。圖示由 `resources\icons\app.svg` 以 `tools\make_icon.py` 產生 |
| `tools\build_exe.bat` | 打包成 Windows 執行檔（PyInstaller，設定在 `packaging\WallThicknessAnalyzer.spec`），輸出到 `dist\WallThicknessAnalyzer\`：`WallThicknessAnalyzer.exe`（桌面介面）、`WallThicknessAnalyzer-cli.exe analyze …`（批次分析）。整個資料夾複製到其他電腦即可執行，不需安裝 Python |
| `analyze.bat` | 批次分析（不開介面），例：`analyze.bat part.step --method sphere --no-sharp-edge 1 --csv part.csv`。不帶參數雙擊會顯示說明 |

第一次執行會自動建立 `.venv` 並安裝套件（需 Python 3.10 以上，建議 3.12；需連網，約數分鐘），之後直接啟動。
若要強制重新安裝套件，刪除 `.venv\.installed` 即可。介面若無法啟動，錯誤記錄在 `%TEMP%\WallThicknessAnalyzer.log`。

手動方式：

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py [model.step]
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
| 色階：預設 20 層均分（範圍預設 Auto：依可見有效區 2–98% 面積自動設定，取消勾選可手動輸入）或 §8 DFM 七段（自訂分界與顏色）；Discrete / Smooth、圖例 | ✅ |
| Focus 上下限篩選、透明度 | ✅ |
| On the fly 滑鼠查詢、內切球顯示 | ✅ |
| 介面多語系（OPTIONS → 語言：English / 繁體中文，即時切換並記住設定） | ✅ |
| 點選標示肉厚（Mark thickness：點擊模型釘上 t / X / Y / Z 標籤，Ctrl+Z 撤銷、Clear marks 清除） | ✅ |
| 統計（面積加權）、各色階面積比例 | ✅ |
| CSV 匯出、結果 NPZ 存取、CLI | ✅ |
| Hybrid、DFM、HTML/PDF 報告 | V0.5 |
| No sharp edge（凸尖銳邊附近區域不顯示、不計入統計） | ✅ |
| 剖面（Sections）：XY / YZ / XZ / 任意平面、滑桿或 3D 拖曳剖切位置、模型裁切、剖面壁厚（2D 內切圓）與局部壁厚標註、2D 剖面圖、DXF 匯出 | ✅ |
| CATIA 整合、EXE | V1.0 |
| STL 輸入 | 未排程（無 B-Rep，需走純網格路徑） |

## 演算法摘要

- **取樣**：每個 BRepMesh 三角形細分為 n² 個子三角形（n = ⌈最長邊 / Step⌉），每個子三角形中心一個樣本；子三角形即顯示網格（一格一樣本），其面積即統計權重。非平面面以 (u,v) 求精確曲面點與法向量。
- **Ray Casting**：沿內法向在 Open3D BVH 上找第一個「離開材料」的交點（射線方向與交點三角形外法向同向），再以 `IntCurvesFace_Intersector`（曲面）或解析平面求精確距離。
- **Sphere**：上限為射線長度的一半；在網格上對半徑做向量化二分搜尋（可行條件：球心至網格距離 ≥ r − sag）；再以精確接觸點 q 求切於 P 且過 q 的球半徑 r = |P−q|² / (2 n·(P−q))，並將球心投影回接觸面迭代收斂。投影落在面修剪範圍外時改用網格接觸點（凹邊接觸）。
- **Smooth 顯示**（預設）：厚度在每個 B-Rep 面內內插到頂點（面積加權平均），色彩連續、無取樣格鋸齒；不跨面內插，尖銳邊兩側不會互相暈染；無效樣本以 N/A 灰色顯示。Discrete 則每個樣本一個顏色，呈現原始取樣。
- **剖面**：以 `BRepAlgoAPI_Section` 由精確 B-Rep 切出輪廓（不受顯示網格影響），串接為封閉輪廓並以偶奇規則判定材料側。剖面壁厚 = 剖面平面內、切於輪廓點且完全在材料內的最大圓直徑（Sphere 法的 2D 版本）：沿各點內法向對半徑二分搜尋（同一切點的切圓互相包含，可行性單調）。法向量在曲線頂點間內插、邊與邊交接處用精確切線，避免折線弦角造成低估。凸角附近圓依定義縮小到 0，這些「受角限制」的點以灰色顯示、不計入統計與標註。標註取各道壁的最薄處（均勻壁同一輪廓只標一次，壁兩側合併）。剖面計算在背景執行，拖曳時模型以 GPU 裁切平面即時更新。DXF 為 R12 ASCII，圖層 SECTION / THICKNESS / MIN_CIRCLE / INFO，座標為剖面平面座標（mm）。
- **No sharp edge**：由網格面界線配對還原 B-Rep 邊，以精確曲面法向量計算兩面夾角（> 20° 為尖銳邊，切線連續的圓角邊不算），並區分凸／凹邊。每個樣本記錄到「所屬面上最近凸尖銳邊」的距離；開啟選項後距離小於設定值的區域顯示為灰色並排除於統計。凸邊附近內切球依定義會縮小到 0，這是要排除的假性過薄；凹邊（如肋板根部）預設不排除，因為材料聚集（WT004）是真實的 DFM 訊號；勾選「Include concave edges」（CLI：`--include-concave`）可一併排除凹邊附近區域。距離一律量到樣本所屬面的邊，因此肋板正下方底面的材料聚集即使排除凹邊也仍會顯示。
