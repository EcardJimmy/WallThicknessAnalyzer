# Wall Thickness Analysis 壁厚分析軟體開發規劃

版本：V1.0 規劃版｜2026-12-07

## 1. 影片功能分析

參考 CATIA Wall Thickness Analysis 影片（約 1 分 51 秒），針對複雜曲面、肋板、凸台及薄殼零件，計算壁厚分布並以 3D 色階呈現。目標為自動辨識實體材料厚度、標示異常區域、輔助 DFM，而非僅量測兩曲面距離。適用於塑膠射出件、鑄造件、鈑金及自由曲面薄殼。

![影片關鍵畫面](images/wall_contact.jpg)

|功能|說明|
|---|---|
|3D Model / Selection|載入與選取模型|
|Analysis Settings / Compute|設定條件並計算|
|Color Mapping / Transparency|色階與半透明顯示|
|Zoom / Rotate / Local Analysis|旋轉、放大及局部檢視|

## 2. 功能規格

![Inputs 原始影片畫面](images/wall_32.png)

![Options 原始影片畫面](images/wall_48.png)

影片顯示 Inputs、Options、Colors、Sections 四個頁籤；Sphere、Tolerance 0.2 mm、Sag 0.1 mm、Step 1.818 mm 為影片中所見設定。以下包含自行規劃的擴充功能。

|頁籤|功能|說明|優先度|
|---|---|---|---|
|Inputs|Selection|Solid、Body 或 Face（Face 分析仍須參照所屬完整實體）|P0|
|Inputs|Sphere|內切球分析|P0|
|Inputs|Ray Casting|法向射線分析|P0|
|Inputs|Tolerance|收斂容差|P0|
|Inputs|Sag|曲面離散弦高誤差|P0|
|Inputs|Step|表面取樣間距|P0|
|Inputs|Thread/Tap|螺紋與攻牙|P2|
|Options|Focus|過薄、過厚篩選|P0|
|Options|On the fly|滑鼠即時查詢|P1|
|Options|Display sphere|顯示內切球|P1|
|Options|Discrete / Smooth|分段或連續色階|P0|
|Options|Transparency|透明度|P0|
|Options|No sharp edge|尖銳邊緣顯示控制|P1|
|Colors|Color Scale|自訂色階及範圍|P0|
|Colors|Histogram|壁厚統計|P1|
|Sections|Section Plane|任意剖切平面|P1|
|Sections|Section Thickness|剖面量測|P1|
|Report|Export|報告及數據匯出|P1|

P0：核心功能；P1：工程應用；P2：進階功能。

## 3. 操作介面

![操作介面原型](images/ui.png)

模型樹、3D Viewer、工具列（Open STEP、Section、Reset、Run）、分析頁籤、最小／最大壁厚、平均值、合格比例、色階圖例。Inputs 支援 Sphere、Ray Casting、Hybrid；Options 支援 Focus、Discrete/Smooth、Display sphere、不透明度；Colors 設定色階；Sections 設定剖切位置。圖示使用模擬數據，非實際 CAD 分析結果；原互動式介面在 Markdown 中改為靜態圖。

## 4. 整體軟體架構

![軟體架構](images/architecture.png)

採用 Windows 獨立桌面程式，保留 CATIA 整合介面。OCP 負責精確 B-Rep，VTK 負責網格與視覺化。

|分類|技術|用途|
|---|---|---|
|語言|Python|主程式及演算法|
|GUI|PySide6|桌面介面|
|CAD Kernel|OCCT / OCP|B-Rep 幾何拓樸|
|Viewer|VTK / PyVistaQt|色階、選取、剖切|
|Mesh|BRepMesh|曲面離散|
|Ray Casting|Open3D / Embree|大量交點運算|
|數值|NumPy / SciPy|向量與最佳化|
|加速|C++ / pybind11|後期效能優化|
|CATIA|pywin32 / COM|模型匯出與選取|
|儲存|NPZ / SQLite|結果及專案|
|報告|HTML / CSV / PDF|分析報告|
|封裝|PyInstaller|Windows EXE|

## 5. 核心演算法

### 5.1 Ray Casting（法向射線法）

![法向射線](images/ray.png)

$$\mathbf R(s)=\mathbf P_1-s\mathbf n,\quad s>0$$

$$t=\|\mathbf P_2-\mathbf P_1\|$$

1. 曲面離散化並取得表面取樣點與外向法向量。
2. 向材料內部發射射線，排除自交與無效交點。
3. 找到第一次有效離開實體的交點，計算距離。
4. 將壁厚映射至 3D 表面。

速度快且容易平行化；斜面、圓角及肋板交會可能產生方向性差異。

### 5.2 Sphere（內切球法）

![內切球](images/sphere.png)

$$r(\mathbf c)=\min_{\mathbf q\in\partial\Omega}\|\mathbf c-\mathbf q\|$$

$$\mathbf C(r)=\mathbf P-r\mathbf n,\qquad t(\mathbf P)=2r_{\max}$$

沿表面內法向搜尋最大半徑，要求球心在材料內部、球體不穿出表面、與取樣面相切，並符合收斂容差。使用二分搜尋、BVH、Signed Distance Field 加速。初版為固定表面點法向內切球；後續可擴充 Medial Axis 局部厚度，兩種定義不一定相同。

### 5.3 Hybrid（混合法）

![混合分析流程](images/hybrid.png)

Surface Sampling → Ray Casting → Geometry Classification → Sphere Refinement → B-Rep Verification → Thickness Mapping。

每個取樣點須保存分析方法，避免將不同厚度定義視為等價。

|比較|Ray Casting|Sphere|Hybrid|
|---|---|---|---|
|速度|快|較慢|中至快|
|平板|良好|良好|良好|
|複雜曲面|中等|良好|良好|
|肋板交會|方向性誤差|材料聚集分析|良好|
|開發難度|低|高|高|
|用途|快速預覽|正式分析|效能最佳化|

## 6. 幾何核心 API

|OCP API|用途|
|---|---|
|`STEPControl_Reader` / `IGESControl_Reader`|CAD 讀取|
|`TopExp_Explorer`|Solid、Face、Edge|
|`BRepCheck_Analyzer` / `ShapeFix_Shape`|檢查及修復|
|`BRepAdaptor_Surface` / `BRepLProp_SLProps`|曲面、法向與曲率|
|`BRepMesh_IncrementalMesh` / `BRep_Tool`|網格與曲面|
|`IntCurvesFace_ShapeIntersector`|精確射線交點|
|`BRepExtrema_DistShapeShape`|最小距離|
|`BRepClass3d_SolidClassifier`|實體內外判定|
|`BRepAlgoAPI_Section`|剖面交線|

|Open3D RaycastingScene API|用途|
|---|---|
|`add_triangles()`|加入網格|
|`cast_rays()` / `list_intersections()`|射線交點|
|`compute_distance()` / `compute_signed_distance()`|距離與有號距離|
|`compute_occupancy()`|內外判定|
|`compute_closest_points()`|最近表面點|

內外判定需有效封閉網格。

|VTK API|用途|
|---|---|
|`vtkPolyData` / `vtkFloatArray`|網格與厚度|
|`vtkLookupTable` / `vtkScalarBarActor`|色階與圖例|
|`vtkThreshold`|異常篩選|
|`vtkPlane` / `vtkCutter` / `vtkClipPolyData`|剖面及裁切|
|`vtkSphereSource`|內切球|
|`vtkCellPicker`|滑鼠選取|
|`vtkConnectivityFilter`|異常分群|
|`vtkStaticCellLocator`|空間查詢|

## 7. 分析精度與網格控制

![Sag 與 Step](images/sag.png)

|模式|Tolerance (mm)|Sag (mm)|Step (mm)|相對取樣密度|
|---|---:|---:|---:|---:|
|快速|0.5|0.3|5|0.13|
|標準|0.2|0.1|1.8|1|
|精細|0.05|0.02|0.5|12.96|
|高精度|0.01|0.005|0.2|81|

相對密度依 $(1.8/Step)^2$ 估算，非效能實測。自適應取樣：平面降低密度，小圓角、高曲率、肋板交會及壁厚變化處提高密度。

## 8. 分析結果與 DFM

![色階與厚度分布](images/statistics.png)

|範圍 (mm)|定義|
|---|---|
|0–1|極薄|
|1–2|嚴重過薄|
|2–2.5|過薄|
|2.5–3.5|正常|
|3.5–4|偏厚|
|4–5|過厚|
|5 以上|嚴重過厚|
|N/A|無有效結果|

示例：最小 0.85 mm、最大 5.20 mm、平均 2.93 mm；過薄 11%、正常 73%、過厚 16%。均為模擬數據，正式統計須依表面積加權。

|ID|異常|判斷|可能製造問題|
|---|---|---|---|
|WT001|Thin Wall|低於下限|破裂、充填不足|
|WT002|Thick Wall|超過上限|縮水、冷卻過長|
|WT003|Thickness Transition|梯度過大|翹曲、應力集中|
|WT004|Rib Junction|肋板材料聚集|縮痕|
|WT005|Boss Junction|凸台根部過厚|縮痕、冷卻不均|
|WT006|Invalid Region|無有效結果|幾何缺陷或分析失敗|
|WT007|Sharp Edge|尖角厚度異常|應力集中|

DFM 僅為風險篩選，不取代流動或結構分析。

![剖面分析](images/section.png)

支援 XY、YZ、XZ、任意平面、拖曳剖切位置、剖面 DXF 匯出及局部壁厚標註。

![影片分析畫面](images/wall_68.png)

![影片後段畫面](images/wall_99.png)

## 9. 程式模組與目錄

```text
WallThicknessAnalyzer/
├── main.py
├── requirements.txt
├── pyproject.toml
├── app/
│   ├── main_window.py
│   ├── model_tree.py
│   ├── analysis_panel.py
│   ├── color_panel.py
│   ├── section_panel.py
│   └── statistics_panel.py
├── core/
│   ├── cad_reader.py
│   ├── geometry_validator.py
│   ├── topology_manager.py
│   ├── mesh_generator.py
│   ├── surface_sampler.py
│   ├── spatial_index.py
│   └── geometry_utils.py
├── analysis/
│   ├── base_engine.py
│   ├── raycast_engine.py
│   ├── sphere_engine.py
│   ├── hybrid_engine.py
│   ├── adaptive_sampling.py
│   ├── exact_verification.py
│   ├── feature_recognition.py
│   └── dfm_checker.py
├── viewer/
│   ├── vtk_viewer.py
│   ├── model_actor.py
│   ├── thickness_mapper.py
│   ├── color_scale.py
│   ├── picking_manager.py
│   ├── sphere_display.py
│   └── section_manager.py
├── integration/
│   ├── catia_bridge.py
│   └── step_exporter.py
├── data/
│   ├── analysis_config.py
│   ├── thickness_result.py
│   ├── project_manager.py
│   └── result_cache.py
├── reports/
│   ├── csv_exporter.py
│   ├── html_report.py
│   └── pdf_report.py
├── resources/
│   ├── icons/
│   └── styles/
└── tests/
    ├── test_raycast.py
    ├── test_sphere.py
    ├── test_geometry.py
    ├── test_accuracy.py
    └── models/
```

### 9.1 資料結構

```python
from dataclasses import dataclass
from typing import Optional

@dataclass
class ThicknessResult:
    """單一表面取樣點的壁厚分析結果。"""
    sample_id: int
    solid_id: int
    face_id: int
    triangle_id: int
    # CAD 曲面參數座標
    uv: Optional[tuple[float, float]]
    # 原始取樣點與外向法向量
    position: tuple[float, float, float]
    normal: tuple[float, float, float]
    # 單位 mm
    thickness: Optional[float]
    opposite_point: Optional[tuple[float, float, float]]
    opposite_face_id: Optional[int]
    sphere_center: Optional[tuple[float, float, float]]
    sphere_radius: Optional[float]
    # RAYCAST / SPHERE / HYBRID
    method: str
    # VALID / INVALID / UNCERTAIN
    status: str
    estimated_error: Optional[float]
```

大量資料改以 NumPy Array 批次儲存，保留分析方法、對向接觸點、球心及 Face ID，以支援即時查詢與結果追蹤。

## 10. CATIA V5 整合

![整合模式](images/integration.png)

Standalone：STEP / IGES / STL → Analyzer → 3D 分析與報告。

CATIA Integration：CATPart → COM / STEP Export → Analyzer。

自動連接 `CATIA.Application`、取得目前 CATPart、匯出暫存 STEP、啟動分析、異常座標回傳、建立 Geometrical Set。若要在 CATIA 原生 Face 內顯示連續色階，另評估 CAA，COM/VBA 控制能力有限。

## 11. 驗證模型與測試

![驗證模型](images/tests.png)

|模型|驗證內容|
|---|---|
|等厚平板|3 mm|
|階梯平板|1 / 2 / 3 / 5 mm|
|圓管|外半徑減內半徑 = 2 mm|
|楔形零件|連續厚度變化|
|肋板|交會區|
|自由曲面薄殼|曲率及取樣|
|凸台與孔洞|複雜拓樸|
|球殼|徑向 2 mm|
|尖角與圓角|邊界穩定性|

|項目|V1.0 建議驗收目標|
|---|---|
|平板及圓管誤差|≤ 0.05 mm|
|複雜曲面誤差|同定義參考解，目標 ≤ 0.2 mm|
|有效表面覆蓋率|≥ 99%，有效封閉實體|
|異常辨識率|≥ 95%，標註測試集|
|3D 檢視|≥ 30 FPS，指定硬體|
|取樣數量|100 萬點|
|精確複驗|指定點與異常區域|

上述為開發目標，尚未實測。

## 12. 開發時程與技術路線

![16 週路線圖](images/roadmap.png)

|階段|版本|成果|
|---|---|---|
|1|V0.1|STEP 匯入、模型樹、Viewer|
|2|V0.2|Ray Casting 與色階|
|3|V0.3|Sphere Engine、內切球|
|4|V0.4|Focus、即時量測、剖面|
|5|V0.5|Hybrid、DFM、報告|
|6|V1.0|CATIA 整合、測試、EXE|

16 週以一名具 CAD/Python 經驗工程師初估，依演算法精度與效能調整。

## 13. 參考技術資源

- [OCCT Reference Manual](https://dev.opencascade.org/doc/overview/html/)
- [CadQuery / OCP](https://github.com/CadQuery/OCP)
- [Open3D RaycastingScene](https://www.open3d.org/docs/latest/python_api/open3d.t.geometry.RaycastingScene.html)
- [VTK Documentation](https://docs.vtk.org/)
- [PyVista Documentation](https://docs.pyvista.org/)
- [Qt for Python](https://doc.qt.io/qtforpython-6/)
- [參考影片](https://www.youtube.com/watch?v=K1rjFHUBWhM)

## 14. 建議優先開發版本

V0.1 Prototype：STEP 讀取與拓樸辨識、模型旋轉縮放平移選取、網格與 Face ID、Ray Casting、Sphere 演算法驗證、壁厚色階、上下限篩選、滑鼠查詢及內切球顯示。先建立獨立於 GUI 的 `ThicknessEngine`，輸入 STEP 並輸出完整分析結果，再整合桌面介面。

**限制與決策：** 原影片未揭露 CATIA 原廠內部演算法；Sphere、Hybrid、技術選型、資料架構、時程與驗收指標均為自行開發建議。本文將原互動圖表重製為靜態示意圖，並保留影片截圖；未執行實際 CAD 計算或效能驗證。
