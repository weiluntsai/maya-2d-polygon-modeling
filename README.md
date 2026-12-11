# Bitmpa to 2D Polygon｜Maya 2024 剪影建模

在 Windows 的 Maya 2024 裡，從透明點陣圖描出 SVG，再依剪影生成平面四邊面網格。可在同一個視窗完成兩步，或直接載入已有的 SVG。

**快速安裝**　完整解壓 [Windows 安裝包](dist/Polygon2D_Maya2024.zip)，關閉 Maya 並執行 `Install.cmd`。重開 Maya 後，點 **Bitmpa to 2D Polygon 圖示**。

![Bitmpa to 2D Polygon 描圖與四邊面建模整合視窗](docs/Polygon2D_preview.png)

**視窗操作**　Trace Bitmap to SVG 單獨描圖；Build Mesh from SVG 使用現有 SVG 建模；Build Mesh from Bitmap 會先存 SVG，再於目前場景建模。

已從 ZIP 解壓至獨立的 Maya 2024 測試設定並執行安裝器。在整合視窗用 sampleB.png 測試完整流程，自動辨識生成 114 個四邊面，一般網格生成 776 個四邊面。

## 熊身範例

將熊身的 SVG 封閉輪廓建成可編輯的平面四邊形網格。建議先開啟 [654 面整理版](sample/bear_topology_clean_2024.ma)，在 Maya 按 `2` 對照控制網格與平滑剪影，按 `3` 查看平滑效果。

![整理版線框。綠線為原內圈，金線為沿剪影的環線，橘點為轉角。](sample/bear_topology_clean_preview.png)

## 場景版本

| 場景 | 四邊面數 | 相較初版減少 | 佈線差異 |
| --- | ---: | ---: | --- |
| [初版](sample/bear_topology_2024.ma) · [線框](sample/bear_topology_preview.png) | 1,664 | — | 按輪廓弧長分配頂點，在耳根及腳掌交界等 10 處轉角加支撐邊。 |
| [減面版](sample/bear_topology_reduced_2024.ma) · [線框](sample/bear_topology_reduced_preview.png) | 612 | 63.2% | 保留外框與第一圈頂點，減少中央網格密度。 |
| [整理版](sample/bear_topology_clean_2024.ma) · [線框](sample/bear_topology_clean_preview.png) | 654 | 60.7% | 增加 42 面，把耳朵、側身與腳掌的收線往內移，形成可連續選取的第二圈。 |

## 在 Maya 裡修改

場景使用公分，熊身寬 20 cm，位於 XY 平面。一般外框邊長約 3.9–5.9 mm，尖角兩側刻意加密。第一圈向內偏移約 1.06 mm。可用 Outliner 裡的選取集選取對應元件。

| 選取集 | 用途 |
| --- | --- |
| `bear_inner_loop` | 150 條邊的第一圈，對應預覽綠線。 |
| `bear_contour_flow_loop` | 整理版的第二圈，共 150 條邊，對應預覽金線。 |
| `bear_corner_vertices` | 10 個保形角點，對應預覽橘點。 |
| `bear_support_vertices` | 各角點兩側的 20 個支撐頂點，用來調整轉角的圓銳程度。 |

## 重建範例

輸入是 [bear.svg](sample/bear.svg)。檔案同時含有點陣圖和一條封閉的熊身路徑，腳本讀取向量路徑。在 Windows 使用 Maya 2024 的 `mayapy.exe`、NumPy 和 PySide2。以下 PowerShell 指令從儲存庫根目錄執行，會在系統暫存目錄建立新的輸出資料夾。

```powershell
$mayaRoot = (Get-ItemProperty 'HKLM:/SOFTWARE/Autodesk/Maya/2024/Setup/InstallPath').MAYA_INSTALL_LOCATION
$mayapy = Join-Path $mayaRoot 'bin/mayapy.exe'
$output = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ("bear-topology-" + [guid]::NewGuid().ToString("N")))).FullName
Copy-Item -LiteralPath './sample/bear.svg' -Destination $output
foreach ($script in @('sample_mesh.py', 'reduce_sample.py', 'clean_sample.py')) {
    & $mayapy (Join-Path './scripts' $script) $output
    if ($LASTEXITCODE -ne 0) { throw "建模腳本執行失敗：$script" }
}
Get-ChildItem -LiteralPath $output
```

第一支腳本建立初版；其餘兩支各自讀取初版，產生減面版與整理版以及對應的線框 PNG。這組腳本針對此熊身輪廓：路徑解析、取樣數、角點判定及中央網格配置都依此樣本設定。替換成其他 SVG 時需重新配置和驗證。

## 驗證結果

已在 Maya 2024 獨立模式下儲存並重新開啟場景。整理版的外輪廓與第一圈各 150 個頂點，座標及 UV 均與初版逐點相同。兩條環線皆通過 Maya edge loop 選取檢查。對初版與整理版各細分兩次後，600 個邊界取樣點的最大位置差為 0 cm。

## Maya 2024 Shelf

Bitmpa to 2D Polygon 分頁只有一個圖示。視窗的Trace Bitmap to SVG會從透明 PNG 的 Alpha 描圖；對不透明圖則以黑色前景、亮色背景做亮度分割。產出保留畫布大小與孔洞的封閉折線 SVG，存於圖片旁，遇到同名檔會自動編號。描圖需 OpenCV、NumPy 和 PySide2。單像素線條等無面積細節可能省略。


其他工作站請使用下方的 Windows 安裝包。

### 從新 SVG 產生四邊面

在 Bitmpa to 2D Polygon 視窗選擇 SVG，按 Build Mesh from SVG。工具依填色剪影取樣、保留轉折、生成兩圈可連選的輪廓環線，再用四邊形網格填入中央。輸出位於目前場景的 svgQuads 群組。可處理分離的實心部件；帶孔部件與無法穩定鋪網的狹窄交界需先拆分。網格密度隨形狀改變。安裝到其他電腦時也需複製 scripts/maya2d_quads.py 至 Maya 使用者 scripts 資料夾。

## 輪廓範例與 Maya 2024 實測

| 參考素材 | 結果 | 佈線特徵 | 場景與線框 |
| --- | --- | --- | --- |
| 城牆 parta · [PNG](sample/parta.png) · [SVG](sample/parta.svg) | 248 個四邊面，288 個頂點 | 4 個城垛各留一條中央直線，3 個凹槽的邊線往下接至牆底。 | [Maya 場景](sample/parta_wall_quads_2024.ma) · [線框](sample/parta_wall_wireframe.png) |
| 拱形 sampleB · [PNG](sample/sampleB.png) · [SVG](sample/sampleB.svg) | 原通用配置 776 面；拱形配置 114 個四邊面，128 個頂點，減少 85.3% | 中央 9 欄 × 4 排，外沿保留支撐環線，拱頂保留短平段。 | [Maya 場景](sample/sampleB_arch_quads_2024.ma) · [線框](sample/sampleB_arch_wireframe.png) |

上表為隨附場景重新開檔後的數據。Quads 可從直立城牆輪廓辨識平頂、凹槽與平底，自動計算城垛位置。已測試 2、3、4、5 個城垛，並驗證熊形仍使用一般剪影流程。平底、近似凸形的單拱頂可使用較疏的網格；輪廓偏差超過容許值時，工具會回到一般配置。安裝到另一台電腦時，請一併複製 scripts/maya2d_wall.py。

## Bitmpa to 2D Polygon 整合視窗

點 Bitmpa to 2D Polygon 圖示可從點陣圖直接產生 SVG 和四邊面，也能分步執行或選取既有 SVG。預設描圖容許誤差 0.8 px、Alpha 門檻 128；建模預設自動辨識、環線間距 1 倍、畫布寬 20 cm。安裝至其他工作站時，請一併複製 scripts/maya2d_ui.py。

## Windows 安裝包

解壓 [Polygon2D_Maya2024.zip](dist/Polygon2D_Maya2024.zip)，關閉 Maya，雙擊 Install.cmd，再從 Bitmpa to 2D Polygon Shelf 的Bitmpa to 2D Polygon 圖示開啟工具。安裝器會備份更新時被替換的檔案。目標 Maya 的 Python 環境需要 OpenCV、NumPy 和 PySide2。[查看整合視窗](docs/Polygon2D_preview.png)

## 保形減面

Quad Mesh 的 Target face reduction 指定每個部件希望減少的面數百分比，0% 保留原配置。使用同一個 SVG、相同畫布寬度與環線間距重新建模，即可保留原始剪影頂點和支撐線。一般與拱形配置優先均勻減少中央網格的行列，在內側銜接至保留的環線；其餘情況在內部合併四邊面。實際比例受保護區域與四邊面品質限制，建模後會顯示實際面數。Layer 2.svg 實測目標 60%，五個部件由 4,045 面降至 1,821 面（55.0%）。[查看同一部件減面前後](docs/layer2_reduction.png)

### Even quad spacing

Enable **Even quad spacing** in **Quad Mesh** to redistribute interior vertices when building from SVG or bitmap. The silhouette and its support loops stay fixed. Face reduction controls the number of quads independently. With aggressive reduction, the transition into the protected loops can still contain narrow faces.

![Layer 2 flower with spacing disabled (left) and enabled (right), 863 quads in each mesh](docs/layer2_even_quads.png)

### Low-density contour

For planar props, use **Low-density contour** with **Even quad spacing** and start with **Target face reduction** at 60%. Check corners and curved edges at the intended viewing size. This option resamples general-grid outlines and rebuilds their support loops. It tests the distance from each raster contour point to the simplified boundary against 1% of the larger part dimension, increasing density or reverting to the standard layout as needed. Dedicated arch and wall layouts use their existing sampling. On the Layer 2 flower the standard and low-density builds at 60% produced 371 and 222 quads respectively.

### Target quad count per part

Enter **150** in **Target quads per part** to try a 150-quad reduction budget independently on each filled part. Set it to **Off** (0) to use the percentage control. Meshes already below budget keep their count. The status line lists the actual count for each part. Contour and support loop positions stay fixed relative to the same contour settings. With Low-density contour and Even quad spacing enabled, the Layer 2 flower produced 209 quads for a request of 150; another part reached 150 exactly.

### Curve to Ribbon

In Maya Front view (XY), draw a NURBS centerline and select its transform or shape. In **Curve to Ribbon**, enter **Line width** in centimeters and **Segments** for the entire curve, then click **Build Ribbon from Selected Curve**. For a two-turn mushroom spring, start with 48 segments. Each segment creates one quad. Open ends are flat; closed curves wrap around the seam. Draw a slight difference in Z at crossings if the strands need to overlap visibly. Each build creates a separate static mesh and keeps the source curve selected. Undo the build before trying another width to preview one result at a time.

**Fit tight bends** is enabled by default. It keeps the sampled centerline and quad count, locally narrowing the ribbon at tight turns to avoid folded faces in Front view. The result message reports the narrowest width. Turn it off to require the exact line width everywhere.
